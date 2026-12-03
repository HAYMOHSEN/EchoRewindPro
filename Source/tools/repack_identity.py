"""Sets the Partner Center identity on an existing EchoRewind Pro MSIX without rebuilding it.

Partner Center (Product management > Product identity) gives the exact Package/Identity/Name
(often with a numeric prefix, e.g. 12345Jotech.EchoRewindPro) and Publisher. This tool copies
the package, writes those values into AppxManifest.xml, regenerates the block map and checks
the result. Needs only Python 3.10+ (and Pillow for the image-size check).

Usage:
  python tools/repack_identity.py EchoRewindPro_2.0.0.0_x64.msix --identity-name 12345Jotech.EchoRewindPro
         [--publisher CN=...] [--version 2.0.1.0] [--out EchoRewindPro_store.msix]
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from make_msix import pack  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("package")
    ap.add_argument("--identity-name", required=True)
    ap.add_argument("--publisher")
    ap.add_argument("--version", help="four-part package version, last part 0 (e.g. 2.0.1.0)")
    ap.add_argument("--out")
    a = ap.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9.\-]{3,50}", a.identity_name):
        raise SystemExit("identity name looks wrong: copy Package/Identity/Name exactly from Partner Center")
    if a.version and not re.fullmatch(r"\d+\.\d+\.\d+\.0", a.version):
        raise SystemExit("version must have four parts and end in .0, e.g. 2.0.1.0")
    src = Path(a.package)
    out = Path(a.out) if a.out else src.with_name(src.stem + "_store.msix")
    with tempfile.TemporaryDirectory() as tmp:
        layout = Path(tmp) / "layout"
        with zipfile.ZipFile(src) as zf:
            zf.extractall(layout)
        for meta in ("AppxBlockMap.xml", "[Content_Types].xml", "AppxSignature.p7x"):
            p = layout / meta
            if p.exists():
                p.unlink()
        man = layout / "AppxManifest.xml"
        text = man.read_text(encoding="utf-8")
        text = re.sub(r'(<Identity\s+Name=")[^"]*(")', rf"\g<1>{a.identity_name}\g<2>", text, count=1)
        if a.publisher:
            text = re.sub(r'(<Identity[^>]*\sPublisher=")[^"]*(")', rf"\g<1>{a.publisher}\g<2>", text, count=1)
        if a.version:
            text = re.sub(r'(<Identity[^>]*\sVersion=")[^"]*(")', rf"\g<1>{a.version}\g<2>", text, count=1)
        man.write_text(text, encoding="utf-8")
        info = pack(layout, out)
    print(f"written {out} ({info['package_bytes'] / 1048576:.0f} MB)")
    cmd = [sys.executable, str(HERE / "verify_msix.py"), str(out), "--expect-identity", a.identity_name]
    if a.publisher:
        cmd += ["--expect-publisher", a.publisher]
    return subprocess.call(cmd)


if __name__ == "__main__":
    sys.exit(main())
