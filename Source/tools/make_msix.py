"""Packs a layout folder into an MSIX package (unsigned; the Microsoft Store signs it).

Pure Python (standard library only), so it runs on Windows, Linux or macOS. It writes the
same structure makeappx.exe produces: the payload files, AppxManifest.xml, AppxBlockMap.xml
(SHA-256 of every 64 KB block) and [Content_Types].xml in an OPC/ZIP container (ZIP64 when
needed). Each 64 KB block is deflated independently (full flush), as the block map expects;
--no-compress stores files instead (like makeappx /nc).

On Windows you can use makeappx.exe instead (BUILD_GUIDE.md); both produce valid packages.

Usage:
  python tools/make_msix.py <layout-dir> <output.msix> [--no-compress]
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import struct
import sys
import time
import zlib
from pathlib import Path
from xml.sax.saxutils import quoteattr

BLOCK = 65536
EXCLUDE = {"build-info.json"}         # build metadata stays outside the package
NO_COMPRESS_EXT = {".png", ".jpg", ".jpeg", ".zip", ".gz", ".7z", ".msix", ".appx", ".mp3", ".mp4"}

CONTENT_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "ico": "image/vnd.microsoft.icon", "svg": "image/svg+xml",
    "dll": "application/x-msdownload", "exe": "application/x-msdownload", "pyd": "application/x-msdownload",
    "txt": "text/plain", "md": "text/plain", "json": "application/json", "xml": "application/xml",
    "py": "text/plain", "pyc": "application/octet-stream", "ttf": "application/x-font-ttf",
    "onnx": "application/octet-stream", "wav": "audio/wav", "qm": "application/octet-stream",
}
SAFE = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")


def opc_name(rel: str) -> str:
    """Percent-encode a relative path for use as a ZIP entry / OPC part name."""
    out = []
    for seg in rel.split("/"):
        out.append("".join(chr(b) if b in SAFE else f"%{b:02X}" for b in seg.encode("utf-8")))
    return "/".join(out)


def dos_time(t: float) -> tuple[int, int]:
    lt = time.localtime(t)
    year = max(1980, lt.tm_year)
    return (lt.tm_hour << 11) | (lt.tm_min << 5) | (lt.tm_sec // 2), ((year - 1980) << 9) | (lt.tm_mon << 5) | lt.tm_mday


class Writer:
    def __init__(self, path: Path):
        self.fh = open(path, "wb")
        self.central: list[bytes] = []
        self.count = 0
        self.dtime, self.ddate = dos_time(time.time())

    def tell(self) -> int:
        return self.fh.tell()

    def add(self, name: str, data_chunks: list[bytes], raw_size: int, crc: int, compressed: bool) -> int:
        """Write one entry. Returns the local-file-header size (LfhSize for the block map)."""
        offset = self.tell()
        fname = name.encode("utf-8")
        comp_size = sum(len(c) for c in data_chunks)
        zip64 = raw_size >= 0xFFFFFFFF or comp_size >= 0xFFFFFFFF or offset >= 0xFFFFFFFF
        method = 8 if compressed else 0
        version = 45 if zip64 else 20
        extra = b""
        if zip64:
            extra = struct.pack("<HHQQ", 1, 16, raw_size, comp_size)
        lfh = struct.pack("<IHHHHHIIIHH", 0x04034B50, version, 0, method, self.dtime, self.ddate, crc,
                          0xFFFFFFFF if zip64 else comp_size, 0xFFFFFFFF if zip64 else raw_size,
                          len(fname), len(extra)) + fname + extra
        self.fh.write(lfh)
        for c in data_chunks:
            self.fh.write(c)
        # central directory record
        cextra = b""
        fields = []
        if zip64:
            fields = [raw_size, comp_size]
        if offset >= 0xFFFFFFFF:
            fields.append(offset)
        if fields:
            cextra = struct.pack("<HH", 1, 8 * len(fields)) + b"".join(struct.pack("<Q", f) for f in fields)
        cd = struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, version, version, 0, method, self.dtime, self.ddate, crc,
                         0xFFFFFFFF if zip64 else comp_size, 0xFFFFFFFF if zip64 else raw_size, len(fname),
                         len(cextra), 0, 0, 0, 0, 0xFFFFFFFF if offset >= 0xFFFFFFFF else offset) + fname + cextra
        self.central.append(cd)
        self.count += 1
        return len(lfh)

    def close(self) -> None:
        cd_offset = self.tell()
        for c in self.central:
            self.fh.write(c)
        cd_size = self.tell() - cd_offset
        need64 = self.count >= 0xFFFF or cd_offset >= 0xFFFFFFFF or cd_size >= 0xFFFFFFFF
        if need64:
            z64_offset = self.tell()
            self.fh.write(struct.pack("<IQHHIIQQQQ", 0x06064B50, 44, 45, 45, 0, 0, self.count, self.count, cd_size, cd_offset))
            self.fh.write(struct.pack("<IIQI", 0x07064B50, 0, z64_offset, 1))
        self.fh.write(struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, min(self.count, 0xFFFF), min(self.count, 0xFFFF),
                                  min(cd_size, 0xFFFFFFFF), min(cd_offset, 0xFFFFFFFF), 0))
        self.fh.close()


def encode_file(path: Path, compress: bool) -> tuple[list[bytes], list[tuple[str, int | None]], int, int]:
    """Returns (compressed chunks, [(block hash, compressed size or None)], size, crc32)."""
    size = path.stat().st_size
    chunks, blocks = [], []
    crc = 0
    comp = zlib.compressobj(9, zlib.DEFLATED, -15) if compress else None
    with open(path, "rb") as fh:
        remaining = size
        while remaining > 0:
            block = fh.read(min(BLOCK, remaining))
            remaining -= len(block)
            crc = zlib.crc32(block, crc)
            digest = base64.b64encode(hashlib.sha256(block).digest()).decode("ascii")
            if comp is not None:
                data = comp.compress(block) + comp.flush(zlib.Z_FINISH if remaining == 0 else zlib.Z_FULL_FLUSH)
                chunks.append(data)
                blocks.append((digest, len(data)))
            else:
                chunks.append(block)
                blocks.append((digest, None))
    if comp is not None and size == 0:
        chunks.append(comp.flush(zlib.Z_FINISH))
    return chunks, blocks, size, crc & 0xFFFFFFFF


def pack(layout: Path, out: Path, compress: bool = True) -> dict:
    layout = Path(layout)
    manifest = layout / "AppxManifest.xml"
    if not manifest.exists():
        raise SystemExit("AppxManifest.xml missing in layout")
    files = sorted(p for p in layout.rglob("*") if p.is_file() and p.name not in EXCLUDE
                   and p.relative_to(layout).as_posix() not in ("AppxManifest.xml", "AppxBlockMap.xml", "[Content_Types].xml"))
    files.append(manifest)          # manifest goes last among payload files, as makeappx does
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    w = Writer(tmp)
    bm = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<BlockMap xmlns="http://schemas.microsoft.com/appx/2010/blockmap" '
          'HashMethod="http://www.w3.org/2001/04/xmlenc#sha256">']
    exts: dict[str, str] = {}
    overrides: dict[str, str] = {}
    raw_total = 0
    for p in files:
        rel = p.relative_to(layout).as_posix()
        zip_name = opc_name(rel)
        do_compress = compress and p.suffix.lower() not in NO_COMPRESS_EXT and p.stat().st_size > 0
        chunks, blocks, size, crc = encode_file(p, do_compress)
        lfh = w.add(zip_name, chunks, size, crc, do_compress)
        raw_total += size
        win_name = rel.replace("/", "\\")
        bm.append(f'<File Name={quoteattr(win_name)} Size="{size}" LfhSize="{lfh}">')
        for digest, csize in blocks:
            bm.append(f'<Block Hash="{digest}"' + (f' Size="{csize}"' if csize is not None else "") + "/>")
        bm.append("</File>")
        if rel == "AppxManifest.xml":
            continue
        ext = p.suffix.lower().lstrip(".")
        if ext:
            exts.setdefault(ext, CONTENT_TYPES.get(ext, "application/octet-stream"))
        else:
            overrides["/" + zip_name] = "application/octet-stream"
    bm.append("</BlockMap>")
    blockmap = "\n".join(bm).encode("utf-8")
    _add_bytes(w, "AppxBlockMap.xml", blockmap, compress)
    ct = ['<?xml version="1.0" encoding="UTF-8"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">']
    for ext, ctype in sorted(exts.items()):
        ct.append(f'<Default Extension={quoteattr(ext)} ContentType={quoteattr(ctype)}/>')
    ct.append('<Override PartName="/AppxManifest.xml" ContentType="application/vnd.ms-appx.manifest+xml"/>')
    ct.append('<Override PartName="/AppxBlockMap.xml" ContentType="application/vnd.ms-appx.blockmap+xml"/>')
    for part, ctype in sorted(overrides.items()):
        ct.append(f'<Override PartName={quoteattr(part)} ContentType={quoteattr(ctype)}/>')
    ct.append("</Types>")
    _add_bytes(w, "[Content_Types].xml", "\n".join(ct).encode("utf-8"), compress)
    w.close()
    tmp.replace(out)
    return {"files": len(files), "payload_bytes": raw_total, "package_bytes": out.stat().st_size}


def _add_bytes(w: Writer, name: str, data: bytes, compress: bool) -> None:
    crc = zlib.crc32(data) & 0xFFFFFFFF
    if compress:
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        chunk = c.compress(data) + c.flush()
        w.add(name, [chunk], len(data), crc, True)
    else:
        w.add(name, [data], len(data), crc, False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("layout")
    ap.add_argument("output")
    ap.add_argument("--no-compress", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    info = pack(Path(a.layout), Path(a.output), compress=not a.no_compress)
    print(f"packed {info['files']} files, {info['payload_bytes'] / 1048576:.0f} MB -> "
          f"{a.output} ({info['package_bytes'] / 1048576:.0f} MB) in {time.time() - t0:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
