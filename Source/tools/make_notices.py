"""Builds resources/licenses/THIRD_PARTY_NOTICES.txt from the bundled components' licences.

Usage: python tools/make_notices.py <windows-wheels-dir> <python-license-file>
"""
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src" / "echorewind" / "resources" / "licenses" / "THIRD_PARTY_NOTICES.txt"
COMMON = Path("/usr/share/common-licenses")

MIT = """Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the
following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial
portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT
LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO
EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER
IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE
USE OR OTHER DEALINGS IN THE SOFTWARE."""

COMPONENTS = [
    # (name, licence, url, how the text is obtained)
    ("Python 3.12 (CPython runtime)", "PSF License Version 2", "https://www.python.org/", ("file", "python")),
    ("Qt 6.10 / Qt for Python (PySide6 6.10.3, shiboken6)", "GNU LGPL v3",
     "https://www.qt.io/ - source: https://code.qt.io/ and https://download.qt.io/official_releases/QtForPython/",
     ("common", "LGPL-3")),
    ("GNU General Public License v3 (incorporated by reference in the LGPL v3)", "GNU GPL v3",
     "https://www.gnu.org/licenses/gpl-3.0.html", ("common", "GPL-3")),
    ("NumPy 2.3.5 (with bundled OpenBLAS)", "BSD 3-Clause (and bundled-component licences)", "https://numpy.org/",
     ("wheel", "numpy-")),
    ("PyAudioWPatch 0.2.12 (PortAudio with WASAPI loopback)", "MIT", "https://github.com/s0d3s/PyAudioWPatch",
     ("wheel", "pyaudiowpatch-")),
    ("sherpa-onnx 2.0.3", "Apache License 2.0", "https://github.com/k2-fsa/sherpa-onnx", ("common", "Apache-2.0")),
    ("ONNX Runtime (bundled with sherpa-onnx)", "MIT", "https://github.com/microsoft/onnxruntime",
     ("mit", "Copyright (c) Microsoft Corporation")),
    ("Whisper speech models (base and small; int8 ONNX conversions by the sherpa-onnx project)", "MIT",
     "https://github.com/openai/whisper", ("mit", "Copyright (c) 2022 OpenAI")),
    ("Silero VAD model", "MIT", "https://github.com/snakers4/silero-vad", ("mit", "Copyright (c) 2020-present Silero Team")),
    ("Python/WinRT (winrt-runtime and namespace packages)", "MIT", "https://github.com/pywinrt/pywinrt",
     ("wheel", "winrt_runtime-")),
    ("typing_extensions", "PSF License", "https://github.com/python/typing_extensions", ("wheel", "typing_extensions-")),
    ("IBM Plex Sans Arabic typeface", "SIL Open Font License 1.1", "https://github.com/IBM/plex",
     ("path", ROOT / "src" / "echorewind" / "resources" / "fonts" / "OFL-IBM-Plex.txt")),
    ("Lucide icons", "ISC License", "https://lucide.dev/",
     ("path", ROOT / "src" / "echorewind" / "resources" / "icons" / "LICENSE-lucide.txt")),
]


def wheel_license(wheels: Path, prefix: str) -> str:
    for whl in sorted(wheels.glob(prefix + "*.whl")):
        with zipfile.ZipFile(whl) as zf:
            for n in zf.namelist():
                low = n.lower()
                if ".dist-info/" in low and ("license" in low.rsplit("/", 1)[-1]) and not low.endswith("commercial.txt"):
                    return zf.read(n).decode("utf-8", "replace")
    raise SystemExit(f"licence for {prefix} not found")


def main() -> None:
    wheels, py_license = Path(sys.argv[1]), Path(sys.argv[2])
    parts = ["EchoRewind Pro - third-party notices",
             "=" * 40, "",
             "EchoRewind Pro (c) 2026 Jotech. It includes the open-source components listed below, each",
             "used under its own licence. Qt and Qt for Python are used under the GNU LGPL v3 as dynamically",
             "linked libraries (the Qt DLLs in the app folder); their source code is available from the",
             "addresses given. You may contact Jotech at haymohsen@gmail.com for a copy of any LGPL source",
             "used in this build.", ""]
    for name, lic, url, _ in COMPONENTS:
        parts.append(f"* {name}\n  Licence: {lic}\n  {url}")
    parts.append("")
    for name, lic, url, (kind, ref) in COMPONENTS:
        parts += ["", "-" * 78, f"{name} - {lic}", "-" * 78, ""]
        if kind == "file":
            parts.append(py_license.read_text(encoding="utf-8", errors="replace"))
        elif kind == "common":
            parts.append((COMMON / ref).read_text(encoding="utf-8", errors="replace"))
        elif kind == "wheel":
            parts.append(wheel_license(wheels, ref))
        elif kind == "mit":
            parts.append(f"MIT License\n\n{ref}\n\n{MIT}")
        elif kind == "path":
            parts.append(Path(ref).read_text(encoding="utf-8", errors="replace"))
    OUT.write_text("\n".join(parts), encoding="utf-8")
    print("written", OUT, OUT.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
