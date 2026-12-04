"""Independent checks of an MSIX package (used after make_msix.py or makeappx.exe).

Verifies: ZIP structure and CRCs, block map (sizes, local-header sizes, SHA-256 of every
64 KB block - for deflated files each block must inflate on its own), that every payload
file is in the block map and has a content type, the manifest (identity, version,
executables, tile images, capabilities, start-up task) and path lengths.

Usage: python tools/verify_msix.py <package.msix> [--expect-identity NAME] [--expect-publisher CN=...]
       [--report report.json]
Exit code 0 only if every check passes.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
from urllib.parse import unquote

NS = {"b": "http://schemas.microsoft.com/appx/2010/blockmap",
      "m": "http://schemas.microsoft.com/appx/manifest/foundation/windows10",
      "uap": "http://schemas.microsoft.com/appx/manifest/uap/windows10",
      "desktop": "http://schemas.microsoft.com/appx/manifest/desktop/windows10",
      "rescap": "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
      "ct": "http://schemas.openxmlformats.org/package/2006/content-types"}
INSTALL_PREFIX = len(r"C:\Program Files\WindowsApps\Jotech.EchoRewindPro_2.0.1.0_x64__0000000000000\\")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("--expect-identity")
    ap.add_argument("--expect-publisher")
    ap.add_argument("--report")
    a = ap.parse_args()
    pkg = Path(a.package)
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append((name, bool(ok), detail))

    zf = zipfile.ZipFile(pkg)
    infos = zf.infolist()
    names = [i.filename for i in infos]
    check("ZIP opens and lists entries", len(names) > 0, f"{len(names)} entries")
    check("Last entries are AppxBlockMap.xml, [Content_Types].xml",
          names[-2:] == ["AppxBlockMap.xml", "[Content_Types].xml"], str(names[-2:]))
    check("No duplicate entry names", len(set(n.lower() for n in names)) == len(names))
    try:
        bad = zf.testzip()
    except Exception as exc:          # corrupt deflate data
        bad = f"{exc.__class__.__name__}: {exc}"
    check("All CRC-32 checksums valid", bad is None, bad or "")
    if bad is not None:
        for name, good, detail in results:
            print(f"[{'PASS' if good else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
        print("RESULT: FAIL")
        return 1

    # ---------------- block map
    bm = ET.fromstring(zf.read("AppxBlockMap.xml"))
    check("Block map uses SHA-256", bm.get("HashMethod") == "http://www.w3.org/2001/04/xmlenc#sha256")
    by_name = {i.filename: i for i in infos}
    listed = set()
    block_errors = []
    raw = open(pkg, "rb")
    files = bm.findall("b:File", NS)
    for f in files:
        win_name = f.get("Name")
        rel = win_name.replace("\\", "/")
        from_zip = None
        for cand in (rel, _opc(rel)):
            if cand in by_name:
                from_zip = by_name[cand]
                break
        if from_zip is None:
            block_errors.append(f"{win_name}: not in ZIP")
            continue
        listed.add(from_zip.filename)
        size = int(f.get("Size"))
        if size != from_zip.file_size:
            block_errors.append(f"{win_name}: size {size} != {from_zip.file_size}")
        raw.seek(from_zip.header_offset)
        lfh = raw.read(30)
        n_len, x_len = struct.unpack("<HH", lfh[26:30])
        lfh_size = 30 + n_len + x_len
        if int(f.get("LfhSize")) != lfh_size:
            block_errors.append(f"{win_name}: LfhSize {f.get('LfhSize')} != {lfh_size}")
        blocks = f.findall("b:Block", NS)
        expected_blocks = (size + 65535) // 65536
        if len(blocks) != expected_blocks:
            block_errors.append(f"{win_name}: {len(blocks)} blocks, expected {expected_blocks}")
            continue
        raw.seek(from_zip.header_offset + lfh_size)
        if from_zip.compress_type == zipfile.ZIP_DEFLATED:
            remaining = size
            for b in blocks:
                csize = b.get("Size")
                if csize is None:
                    block_errors.append(f"{win_name}: compressed block without Size")
                    break
                seg = raw.read(int(csize))
                d = zlib.decompressobj(-15)
                plain = d.decompress(seg)
                if len(plain) != min(65536, remaining):
                    block_errors.append(f"{win_name}: block inflates to {len(plain)} bytes")
                    break
                remaining -= len(plain)
                if base64.b64encode(hashlib.sha256(plain).digest()).decode() != b.get("Hash"):
                    block_errors.append(f"{win_name}: block hash mismatch")
                    break
        else:
            remaining = size
            for b in blocks:
                if b.get("Size") is not None:
                    block_errors.append(f"{win_name}: stored block has Size")
                    break
                plain = raw.read(min(65536, remaining))
                remaining -= len(plain)
                if base64.b64encode(hashlib.sha256(plain).digest()).decode() != b.get("Hash"):
                    block_errors.append(f"{win_name}: block hash mismatch")
                    break
    raw.close()
    check("Block map: every block hash, size and header matches", not block_errors,
          "; ".join(block_errors[:5]) + (f" (+{len(block_errors) - 5} more)" if len(block_errors) > 5 else ""))
    payload = set(names) - {"AppxBlockMap.xml", "[Content_Types].xml"}
    check("Every payload file is in the block map", payload == listed, str(sorted(payload - listed)[:5]))

    # ---------------- content types
    ct = ET.fromstring(zf.read("[Content_Types].xml"))
    defaults = {d.get("Extension").lower(): d.get("ContentType") for d in ct.findall("ct:Default", NS)}
    overrides = {o.get("PartName").lower(): o.get("ContentType") for o in ct.findall("ct:Override", NS)}
    missing_ct = [n for n in names if n not in ("[Content_Types].xml",)
                  and "/" + n.lower() not in overrides and Path(n).suffix.lower().lstrip(".") not in defaults]
    check("Every part has a content type", not missing_ct, str(missing_ct[:5]))
    check("Manifest and block map resolve to the required content types",
          all(overrides.get("/" + name, defaults.get("xml")) == mime for name, mime in (
              ("appxmanifest.xml", "application/vnd.ms-appx.manifest+xml"),
              ("appxblockmap.xml", "application/vnd.ms-appx.blockmap+xml"))))

    # ---------------- manifest
    man = ET.fromstring(zf.read("AppxManifest.xml"))
    ident = man.find("m:Identity", NS)
    version = ident.get("Version")
    check("Identity present", ident is not None, f"{ident.get('Name')} | {ident.get('Publisher')} | {version} | {ident.get('ProcessorArchitecture')}")
    if a.expect_identity:
        check("Identity name matches --expect-identity", ident.get("Name") == a.expect_identity, ident.get("Name"))
    if a.expect_publisher:
        check("Publisher matches --expect-publisher", ident.get("Publisher") == a.expect_publisher, ident.get("Publisher"))
    parts = version.split(".")
    check("Version has four parts and ends in .0 (Store rule)", len(parts) == 4 and parts[3] == "0", version)
    check("Architecture is x64", ident.get("ProcessorArchitecture") == "x64")
    tdf = man.find("m:Dependencies/m:TargetDeviceFamily", NS)
    check("Target device family Windows.Desktop", tdf is not None and tdf.get("Name") == "Windows.Desktop",
          f"MinVersion {tdf.get('MinVersion') if tdf is not None else '?'}")
    app = man.find("m:Applications/m:Application", NS)
    exe = app.get("Executable")
    check("Application executable is in the package", exe.replace("\\", "/") in names, exe)
    check("Full-trust desktop entry point", app.get("EntryPoint") == "Windows.FullTrustApplication")
    ve = app.find("uap:VisualElements", NS)
    images = [ve.get("Square150x150Logo"), ve.get("Square44x44Logo")]
    tile = ve.find("uap:DefaultTile", NS)
    if tile is not None:
        images += [tile.get(k) for k in ("Wide310x150Logo", "Square310x310Logo", "Square71x71Logo") if tile.get(k)]
    splash = ve.find("uap:SplashScreen", NS)
    if splash is not None:
        images.append(splash.get("Image"))
    images.append(man.find("m:Properties/m:Logo", NS).text)
    missing_img = [i for i in images if i.replace("\\", "/") not in names]
    check("All tile and logo images are in the package", not missing_img, str(missing_img))
    from PIL import Image
    import io
    sizes_ok = []
    for img, (w, h) in (("Assets/Square44x44Logo.png", (44, 44)), ("Assets/Square150x150Logo.png", (150, 150)),
                        ("Assets/Wide310x150Logo.png", (310, 150)), ("Assets/Square310x310Logo.png", (310, 310)),
                        ("Assets/Square71x71Logo.png", (71, 71)), ("Assets/StoreLogo.png", (50, 50)),
                        ("Assets/SplashScreen.png", (620, 300))):
        if img in names:
            sizes_ok.append(Image.open(io.BytesIO(zf.read(img))).size == (w, h))
    check("Tile images have the exact sizes the manifest needs", all(sizes_ok) and len(sizes_ok) == 7)
    st = app.find("m:Extensions/desktop:Extension/desktop:StartupTask", NS)
    if st is not None:
        ext = app.find("m:Extensions/desktop:Extension", NS)
        check("Start-up task is disabled by default and its exe exists",
              st.get("Enabled") == "false" and ext.get("Executable").replace("\\", "/") in names,
              f"{st.get('TaskId')} -> {ext.get('Executable')}")
    caps = [c.get("Name") for c in man.find("m:Capabilities", NS)]
    check("Capabilities are only runFullTrust", caps == ["runFullTrust"], str(caps))
    langs = [r.get("Language") for r in man.findall("m:Resources/m:Resource", NS)]
    check("Declared languages", bool(langs), ", ".join(langs))

    # ---------------- paths
    longest = max((len(unquote(n)) for n in names), default=0)
    check("Installed paths stay under 260 characters", INSTALL_PREFIX + longest < 260,
          f"longest entry {longest} chars (+{INSTALL_PREFIX} for the install folder)")
    total = sum(i.file_size for i in infos)
    check("Package size", True, f"{pkg.stat().st_size / 1048576:.0f} MB on disk, {total / 1048576:.0f} MB installed")

    ok = all(r[1] for r in results)
    for name, good, detail in results:
        print(f"[{'PASS' if good else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))
    print("RESULT:", "PASS" if ok else "FAIL")
    if a.report:
        Path(a.report).write_text(json.dumps({"package": pkg.name, "passed": ok,
                                              "checks": [{"check": n, "passed": g, "detail": d} for n, g, d in results]},
                                             indent=2), encoding="utf-8")
    return 0 if ok else 1


def _opc(rel: str) -> str:
    safe = set(b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
    return "/".join("".join(chr(b) if b in safe else f"%{b:02X}" for b in seg.encode()) for seg in rel.split("/"))


if __name__ == "__main__":
    sys.exit(main())
