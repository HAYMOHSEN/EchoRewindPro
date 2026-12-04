"""Downloads the speech models into ./models and verifies their SHA-256 checksums.

Sources are the sherpa-onnx project's GitHub releases (Whisper int8 ONNX conversions and
Silero VAD). Only the int8 files and tokens are kept.
Usage: python tools/fetch_models.py [--dest models]
"""
import argparse
import hashlib
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
EXPECTED = {
    "vad/silero_vad.onnx": "9e2449e1087496d8d4caba907f23e0bd3f78d91fa552479bb9c23ac09cbb1fd6",
    "whisper-base/decoder.int8.onnx": "9759d217388a01b3a4c7c15533201067b48ae819c4daafc8624e64b9409dc02d",
    "whisper-base/encoder.int8.onnx": "0b8fb1304b6109976038efff5ace81720e00386f3ff6b54ee8c75291ca0a1e11",
    "whisper-base/tokens.txt": "b34b360dbb493e781e479794586d661700670d65564001f23024971d1f2fa126",
    "whisper-small/decoder.int8.onnx": "acad50b5c782696e91b55914cc5ab4f756f1532f76e22aa6fc615f39fb69a8ee",
    "whisper-small/encoder.int8.onnx": "4cbe7b22fa9026b843b60a68640c747de05bafb1a11b57edc0e66c232d9f33a9",
    "whisper-small/tokens.txt": "b34b360dbb493e781e479794586d661700670d65564001f23024971d1f2fa126",
}


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def fetch(url: str, dest: Path) -> None:
    print("downloading", url, flush=True)
    with urllib.request.urlopen(url, timeout=300) as r, open(dest, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", default=str(ROOT / "models"))
    dest = Path(ap.parse_args().dest)
    if all((dest / k).exists() and sha(dest / k) == v for k, v in EXPECTED.items()):
        print("models already present and verified")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        (dest / "vad").mkdir(parents=True, exist_ok=True)
        fetch(BASE + "silero_vad.onnx", dest / "vad" / "silero_vad.onnx")
        for size in ("base", "small"):
            arc = tmp / f"whisper-{size}.tar.bz2"
            fetch(BASE + f"sherpa-onnx-whisper-{size}.tar.bz2", arc)
            with tarfile.open(arc) as tf:
                tf.extractall(tmp, filter="data")
            src = tmp / f"sherpa-onnx-whisper-{size}"
            out = dest / f"whisper-{size}"
            out.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / f"{size}-encoder.int8.onnx", out / "encoder.int8.onnx")
            shutil.copy2(src / f"{size}-decoder.int8.onnx", out / "decoder.int8.onnx")
            shutil.copy2(src / f"{size}-tokens.txt", out / "tokens.txt")
    bad = [k for k, v in EXPECTED.items() if sha(dest / k) != v]
    if bad:
        print("CHECKSUM MISMATCH:", bad)
        return 1
    print("models downloaded and verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
