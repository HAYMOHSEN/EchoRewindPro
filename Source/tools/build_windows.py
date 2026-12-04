"""Assembles the Windows x64 build of EchoRewind Pro (the "layout" folder).

The layout is a complete, self-contained app folder:
  * run EchoRewindPro.exe from it directly (portable use / testing),
  * register it as a packaged app in Developer Mode (Add-AppxPackage -Register AppxManifest.xml),
  * or pack it into the Store package with tools/make_msix.py.

Works on Windows and on Linux (no Windows tools are needed). Inputs are downloaded if
missing: the official python-build-standalone CPython 3.12 for Windows, the Windows wheels
from PyPI (pinned in requirements-windows.txt) and the speech models (tools/fetch_models.py).

Usage:
  python tools/build_windows.py --out build/layout [--identity-name NAME] [--publisher CN=...]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from echorewind import __version__  # noqa: E402

PY_URL = ("https://github.com/astral-sh/python-build-standalone/releases/download/20251014/"
          "cpython-3.12.12+20251014-x86_64-pc-windows-msvc-install_only.tar.gz")
PY_SHA256 = "2d670beb3b930d30e3a13cc909923a001dbdfcb5537692d5da40b6b41643ce1c"   # checked on every build
CACHE = ROOT / "build" / "cache"

DEFAULT_PUBLISHER = "CN=73B709AB-BF94-4318-AE43-BAAA136F59D9"
DEFAULT_IDENTITY = "Jotech.EchoRewindPro"

# ------------------------------------------------------------------ trimming rules
STDLIB_DROP_DIRS = {"test", "idlelib", "tkinter", "turtledemo", "ensurepip", "lib2to3", "site-packages",
                    "__phello__", "venv"}
STDLIB_DROP_FILES = {"turtle.py"}
DLLS_DROP = {"_tkinter.pyd", "tcl86t.dll", "tk86t.dll", "_msi.pyd", "_testcapi.pyd", "_testinternalcapi.pyd", "_testbuffer.pyd", "_testimportmultiple.pyd", "_testmultiphase.pyd", "_testsinglephase.pyd", "_testconsole.pyd", "_testclinic.pyd", "xxlimited.pyd", "xxlimited_35.pyd"}

PYSIDE_KEEP_MODULES = {"QtCore", "QtGui", "QtWidgets", "QtSvg", "QtNetwork"}
PYSIDE_KEEP_DLLS = {"qt6core.dll", "qt6gui.dll", "qt6widgets.dll", "qt6svg.dll", "qt6network.dll",
                    "pyside6.abi3.dll", "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll",
                    "vcruntime140.dll", "vcruntime140_1.dll"}
PYSIDE_KEEP_PLUGINS = {"platforms/qwindows.dll", "styles/qmodernwindowsstyle.dll", "imageformats/qico.dll",
                       "imageformats/qsvg.dll", "iconengines/qsvgicon.dll"}
PYSIDE_KEEP_TRANSLATIONS = {"qtbase_ar.qm"}


def log(msg: str) -> None:
    print(f"[build] {msg}", flush=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    log(f"downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as r, open(tmp, "wb") as fh:
        shutil.copyfileobj(r, fh, 1 << 20)
    tmp.replace(dest)
    return dest


# ------------------------------------------------------------------ steps
def get_python(archive: Path | None, expected_sha: str | None) -> Path:
    archive = archive or download(PY_URL, CACHE / Path(PY_URL).name)
    expected_sha = expected_sha or PY_SHA256
    if sha256(archive) != expected_sha:
        raise SystemExit(f"python archive checksum mismatch: {archive}")
    out = CACHE / "cpython-win"
    if not (out / "python" / "python312.dll").exists():
        shutil.rmtree(out, ignore_errors=True)
        out.mkdir(parents=True)
        with tarfile.open(archive) as tf:
            tf.extractall(out, filter="data")
    return out / "python"


def get_wheels(wheels: Path | None) -> Path:
    if wheels and wheels.exists():
        return wheels
    wheels = CACHE / "wheels-win_amd64"
    wheels.mkdir(parents=True, exist_ok=True)
    req = ROOT / "requirements-windows.txt"
    log("downloading Windows wheels")
    subprocess.check_call([sys.executable, "-m", "pip", "download", "--only-binary=:all:", "--platform", "win_amd64",
                           "--python-version", "3.12", "--implementation", "cp", "--abi", "cp312", "--abi", "abi3",
                           "--abi", "none", "--require-hashes", "-r", str(req), "-d", str(wheels)])
    return wheels


def copy_stdlib(py: Path, out: Path) -> None:
    for name in ("python312.dll", "python3.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(py / name, out / name)
    lib_src, lib_dst = py / "Lib", out / "runtime" / "Lib"

    def ignore(d, names):
        rel = Path(d).relative_to(lib_src)
        drop = set()
        for n in names:
            if n == "__pycache__" or n.endswith((".pyc", ".pdb")):
                drop.add(n)
            elif rel == Path(".") and (n in STDLIB_DROP_DIRS or n in STDLIB_DROP_FILES):
                drop.add(n)
            elif n in ("test", "tests") and rel.parts and rel.parts[0] in ("sqlite3", "ctypes", "unittest", "email", "json"):
                drop.add(n)
        return drop

    shutil.copytree(lib_src, lib_dst, ignore=ignore)
    (lib_dst / "site-packages").mkdir(exist_ok=True)
    dll_dst = out / "runtime" / "DLLs"
    dll_dst.mkdir(parents=True)
    for f in (py / "DLLs").iterdir():
        if f.name in DLLS_DROP or f.suffix == ".pdb" or f.name.startswith(("tcl", "tk")):
            continue
        shutil.copy2(f, dll_dst / f.name)
    lic = out / "licenses"
    lic.mkdir(exist_ok=True)
    shutil.copy2(py / "LICENSE.txt", lic / "Python-LICENSE.txt")


def install_wheels(wheels: Path, out: Path) -> list[str]:
    site = out / "runtime" / "Lib" / "site-packages"
    installed = []
    for whl in sorted(wheels.glob("*.whl")):
        with zipfile.ZipFile(whl) as zf:
            for info in zf.infolist():
                name = info.filename
                if name.endswith("/"):
                    continue
                if name.startswith(("PySide6/qml/", "PySide6/include/", "PySide6/typesystems/")):
                    continue  # The Qt Widgets application does not ship these SDK trees.
                parts = name.split("/")
                if parts[0].endswith(".data"):
                    if len(parts) > 2 and parts[1] in ("purelib", "platlib"):
                        name = "/".join(parts[2:])
                    else:
                        continue          # scripts/headers/data of wheels are not needed
                target = site / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
        installed.append(whl.name)
    return installed


def trim_site_packages(out: Path) -> None:
    site = out / "runtime" / "Lib" / "site-packages"
    ps = site / "PySide6"
    if ps.exists():
        for f in list(ps.iterdir()):
            n = f.name
            low = n.lower()
            if f.is_dir():
                if n == "plugins":
                    for p in list(f.rglob("*")):
                        if p.is_file() and p.relative_to(f).as_posix() not in PYSIDE_KEEP_PLUGINS:
                            p.unlink()
                    _remove_empty_dirs(f)
                elif n == "translations":
                    for p in list(f.iterdir()):
                        if p.name not in PYSIDE_KEEP_TRANSLATIONS:
                            if p.is_dir():
                                shutil.rmtree(p)
                            else:
                                p.unlink()
                elif n == "support":
                    continue
                else:
                    shutil.rmtree(f)               # qml, include, typesystems, metatypes, resources, examples, ...
            elif low.endswith(".pyd"):
                if f.stem.split(".")[0] not in PYSIDE_KEEP_MODULES:
                    f.unlink()
            elif low.endswith(".pyi") or low.endswith(".exe") or low.endswith(".json"):
                f.unlink()
            elif low.endswith(".dll") and low not in PYSIDE_KEEP_DLLS:
                f.unlink()
    for d in site.rglob("*"):
        if d.is_dir() and d.name in ("tests", "testing") and "numpy" in d.parts:
            shutil.rmtree(d, ignore_errors=True)
    # Preserve each wheel's original notices before trimming its metadata.
    for d in list(site.glob("*.dist-info")):
        for item in d.rglob("*"):
            rel = item.relative_to(d)
            if item.is_file() and ("licenses" in rel.parts or item.name.lower().startswith(("license", "copying", "notice", "authors"))):
                dest = out / "licenses" / d.name / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dest)
        shutil.rmtree(d)
    for pattern in ("numpy/_core/include", "numpy/f2py", "numpy/_pyinstaller", "numpy/typing/tests", "numpy/conftest.py",
                    "sherpa_onnx/include", "shiboken6_generator", "winrt/__pyinstaller", "sherpa_onnx_core-2.0.3.data"):
        target = site / pattern
        if target.is_file():
            target.unlink()
        else:
            shutil.rmtree(target, ignore_errors=True)
    so = site / "sherpa_onnx" / "lib"
    if so.exists():
        for f in so.iterdir():
            if f.suffix.lower() in (".lib",) or f.name.lower().startswith("sherpa-onnx-c"):
                f.unlink()
    for f in site.rglob("*.pyi"):
        f.unlink()
    for f in list(site.rglob("*")):
        if f.is_file() and f.suffix.lower() in (".pdb", ".lib", ".h", ".c", ".cpp"):
            f.unlink()
    _remove_empty_dirs(site)


def _remove_empty_dirs(root: Path) -> None:
    for d in sorted((p for p in root.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            d.rmdir()
        except OSError:
            pass


def unify_vc_runtime(out: Path) -> None:
    """Use the newest copy of the VC++ runtime everywhere (python's and Qt's may differ)."""
    import pefile

    def version(p: Path) -> tuple:
        pe = pefile.PE(str(p), fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
        try:
            vs = pe.VS_FIXEDFILEINFO[0]
            return (vs.FileVersionMS >> 16, vs.FileVersionMS & 0xFFFF, vs.FileVersionLS >> 16, vs.FileVersionLS & 0xFFFF)
        finally:
            pe.close()

    for name in ("vcruntime140.dll", "vcruntime140_1.dll"):
        copies = [p for p in out.rglob(name)]
        if len(copies) < 2:
            continue
        newest = max(copies, key=version)
        for p in copies:
            if p != newest:
                shutil.copy2(newest, p)
        log(f"{name}: using {'.'.join(map(str, version(newest)))} from {newest.relative_to(out)}")


def copy_app(out: Path) -> None:
    src = ROOT / "src" / "echorewind"
    dst = out / "app" / "echorewind"

    def ignore(d, names):
        drop = {n for n in names if n in ("__pycache__", "devtools") or n.endswith((".pyc", ".pyo"))}
        return drop

    shutil.copytree(src, dst, ignore=ignore)


def copy_models(models: Path, out: Path) -> dict:
    files = {}
    wanted = ["whisper-base/encoder.int8.onnx", "whisper-base/decoder.int8.onnx", "whisper-base/tokens.txt",
              "whisper-small/encoder.int8.onnx", "whisper-small/decoder.int8.onnx", "whisper-small/tokens.txt",
              "vad/silero_vad.onnx"]
    for rel in wanted:
        s = models / rel
        if not s.exists():
            raise SystemExit(f"missing model file {s} (run tools/fetch_models.py)")
        d = out / "models" / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, d)
        files[rel] = {"size": d.stat().st_size, "sha256": sha256(d)}
    (out / "models" / "manifest.json").write_text(json.dumps({"files": files}, indent=2), encoding="utf-8")
    shutil.copy2(ROOT / "models" / "LICENSES.md", out / "licenses" / "Models-LICENSES.md")
    return files


def write_pth(out: Path) -> None:
    (out / "python312._pth").write_text(
        "# EchoRewind Pro: isolated Python search path (relative to this file)\n"
        "runtime\\Lib\nruntime\\DLLs\nruntime\\Lib\\site-packages\napp\n", encoding="ascii")


def compile_bytecode(out: Path, compile_python: str | None) -> str:
    """Pre-compile .pyc (unchecked-hash: valid regardless of file timestamps, which MSIX may change)."""
    exe = compile_python or sys.executable
    ver = subprocess.check_output([exe, "-c", "import sys;print('%d.%d'%sys.version_info[:2])"], text=True).strip()
    if ver != "3.12":
        log(f"WARNING: bytecode not pre-compiled (need Python 3.12, have {ver}); the app will still run")
        return "skipped"
    code = ("import compileall,py_compile,sys\n"
            "ok=True\n"
            "for d in sys.argv[1:]:\n"
            "    ok &= compileall.compile_dir(d, quiet=1, workers=0, invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)\n"
            "sys.exit(0 if ok else 1)\n")
    targets = [str(out / "runtime" / "Lib"), str(out / "app")]
    r = subprocess.run([exe, "-c", code, *targets])
    if r.returncode != 0:
        log("WARNING: some files did not compile (see above)")
    return "unchecked-hash"


def make_assets(out: Path) -> None:
    subprocess.check_call([sys.executable, str(ROOT / "tools" / "generate_assets.py"), "--manifest-assets",
                           str(out.resolve() / "Assets")], env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})


def write_manifest(out: Path, identity: str, publisher: str, version: str) -> None:
    tpl = (ROOT / "packaging" / "msix" / "AppxManifest.template.xml").read_text(encoding="utf-8")
    xml = (tpl.replace("{IDENTITY_NAME}", identity).replace("{PUBLISHER}", publisher)
              .replace("{VERSION}", version))
    import xml.etree.ElementTree as ET
    ET.fromstring(xml.encode("utf-8"))          # fail the build early if the manifest is not well-formed XML
    (out / "AppxManifest.xml").write_text(xml, encoding="utf-8")


def copy_launcher(out: Path) -> None:
    exe = ROOT / "packaging" / "launcher" / "bin" / "EchoRewindPro.exe"
    shutil.copy2(exe, out / "EchoRewindPro.exe")
    shutil.copy2(exe, out / "EchoRewindProBackground.exe")


def copy_notices(out: Path) -> None:
    lic = out / "licenses"
    lic.mkdir(exist_ok=True)
    res = ROOT / "src" / "echorewind" / "resources"
    shutil.copy2(res / "licenses" / "THIRD_PARTY_NOTICES.txt", lic / "THIRD_PARTY_NOTICES.txt")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "build" / "layout"))
    ap.add_argument("--python-archive")
    ap.add_argument("--python-sha256")
    ap.add_argument("--wheels")
    ap.add_argument("--models", default=str(ROOT / "models"))
    ap.add_argument("--identity-name", default=DEFAULT_IDENTITY)
    ap.add_argument("--publisher", default=DEFAULT_PUBLISHER)
    ap.add_argument("--compile-python")
    args = ap.parse_args()

    t0 = time.time()
    out = Path(args.out)
    if out.exists() and any(out.iterdir()):
        raise SystemExit("Choose an empty layout folder with --out to preserve existing files")
    out.mkdir(parents=True, exist_ok=True)
    version = __version__ + ".0"

    py = get_python(Path(args.python_archive) if args.python_archive else None, args.python_sha256)
    log(f"python runtime: {py}")
    copy_stdlib(py, out)
    wheels = install_wheels(get_wheels(Path(args.wheels) if args.wheels else None), out)
    log(f"installed wheels: {', '.join(wheels)}")
    trim_site_packages(out)
    unify_vc_runtime(out)
    copy_app(out)
    copy_notices(out)
    models = copy_models(Path(args.models), out)
    write_pth(out)
    copy_launcher(out)
    pyc = compile_bytecode(out, args.compile_python)
    make_assets(out)
    write_manifest(out, args.identity_name, args.publisher, version)

    sys.path.insert(0, str(ROOT / "tools"))
    from pe_deps import check
    deps = check(out)
    if deps["missing"]:
        for k, v in deps["missing"].items():
            log(f"MISSING DLL for {k}: {v}")
        raise SystemExit("dependency check failed")

    total = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    count = sum(1 for f in out.rglob("*") if f.is_file())
    info = {
        "app_version": __version__, "package_version": version, "identity_name": args.identity_name,
        "publisher": args.publisher, "python": "3.12.12 (python-build-standalone 20251014, x86_64-pc-windows-msvc)",
        "wheels": wheels, "models": {k: v["size"] for k, v in models.items()}, "bytecode": pyc,
        "files": count, "bytes": total, "pe_binaries_checked": deps["binaries"],
        "built": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(time.time() - t0, 1),
    }
    (out / "build-info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    log(f"layout ready: {out} ({count} files, {total / 1048576:.0f} MB) in {info['seconds']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
