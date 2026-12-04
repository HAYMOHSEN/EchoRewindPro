"""Static import check of a Windows layout: follows every import from the app's entry points
through the bundled standard library and packages and lists anything that cannot be found.
Runs on any OS (Windows extension modules are matched by file name).
Usage: python tools/check_imports.py <layout-dir>
"""
import modulefinder
import sys
from pathlib import Path

_orig_find = modulefinder._find_module


def _find_module(name, path=None):
    """modulefinder cannot handle namespace packages (e.g. winrt.windows); report them as missing
    here and check them separately below."""
    try:
        return _orig_find(name, path)
    except AttributeError:
        raise ImportError(f"namespace package {name}")


modulefinder._find_module = _find_module

# Treat Windows extension modules as importable when checking from another OS.
from importlib.machinery import (BYTECODE_SUFFIXES, SOURCE_SUFFIXES, ExtensionFileLoader, FileFinder,  # noqa: E402
                                 SourceFileLoader, SourcelessFileLoader)
sys.path_hooks.insert(0, FileFinder.path_hook((ExtensionFileLoader, [".cp312-win_amd64.pyd", ".pyd"]),
                                              (SourceFileLoader, SOURCE_SUFFIXES),
                                              (SourcelessFileLoader, BYTECODE_SUFFIXES)))
sys.path_importer_cache.clear()

# Built into python312.dll on Windows (PC/config.c), so they are not files in the layout.
WINDOWS_BUILTINS = set("""array _ast audioop binascii cmath errno faulthandler gc math nt _operator _signal _sha1 _sha2
_sha3 _blake2 _md5 _tokenize _tracemalloc time _thread _statistics msvcrt _locale _codecs _weakref _abc _bisect
_random _heapq _lsprof itertools _collections _symtable mmap _csv _sre winreg _struct _datetime _functools _json
_xxsubinterpreters _xxinterpchannels _opcode xxsubtype zlib _multibytecodec _codecs_cn _codecs_hk _codecs_iso2022
_codecs_jp _codecs_kr _codecs_tw _winapi _string _stat _pickle atexit _io marshal sys builtins _imp _warnings
_contextvars _typing _posixshmem _queue _sha512 _sha256 _uuid _zoneinfo _asyncio _elementtree _hashlib
""".split())

# Modules imported only on other platforms or optionally inside try/except blocks.
OPTIONAL = {
    "_posixsubprocess", "fcntl", "grp", "pwd", "termios", "_posixshmem", "posix", "resource", "_scproxy",
    "_frozen_importlib", "_frozen_importlib_external", "vms_lib", "java", "_winreg", "org", "_dummy_thread",
    "readline", "_curses", "curses", "tkinter", "_tkinter", "pyodide", "_emscripten_info", "js", "_suggestions",
    "numpy._distributor_init_local", "numpy._core._multiarray_umath_tests", "pickle5", "_typeshed", "multiprocessing.resource_sharer",
    "_pyrepl", "annotationlib", "_overlapped", "asyncio.sslproto", "__main__", "pytest", "IPython", "hypothesis",
    "numpy.distutils", "distutils", "setuptools", "Cython", "psutil", "scipy", "pandas", "matplotlib", "yaml",
    "_typing", "typing_extensions._stub", "nt._path_splitroot", "_android_support", "_apple_support", "_ios_support",
    "_aix_support", "_osx_support", "android", "ctypes._endian", "_pydecimal", "_ctypes_test",
}


def main(layout: Path) -> int:
    path = [str(layout / "runtime" / "Lib"), str(layout / "runtime" / "DLLs"),
            str(layout / "runtime" / "Lib" / "site-packages"), str(layout / "app")]
    mf = modulefinder.ModuleFinder(path=path)
    entries = ["echorewind.__main__", "echorewind.core.engine_worker", "echorewind.selftest",
               "echorewind.winsys.autostart", "sherpa_onnx", "PySide6.QtWidgets", "PySide6.QtSvg", "PySide6.QtNetwork",
               "pyaudiowpatch", "numpy", "encodings.utf_8", "encodings.cp1252",
               "sqlite3", "multiprocessing.connection", "wave", "ctypes.wintypes"]
    for e in entries:
        try:
            mf.import_hook(e)
        except ImportError as exc:
            print("ENTRY FAILED:", e, exc)
            return 1
    site = layout / "runtime" / "Lib" / "site-packages"
    for rel in ("winrt/_winrt.cp312-win_amd64.pyd", "winrt/runtime/_internals.py", "winrt/system/__init__.py",
                "winrt/windows/applicationmodel/__init__.py", "winrt/windows/applicationmodel/_table.pywinrt",
                "winrt/windows/foundation/__init__.py", "winrt/windows/foundation/_table.pywinrt"):
        if not (site / rel).exists():
            print("MISSING:", rel)
            return 1
    for rel in ("sherpa_onnx/lib/_sherpa_onnx.cp312-win_amd64.pyd", "sherpa_onnx/lib/onnxruntime.dll"):
        if not (site / rel).exists():
            print("MISSING:", rel)
            return 1

    def is_attribute(name: str) -> bool:
        """'from pkg import name' where name is an object, not a submodule."""
        parent, _, leaf = name.rpartition(".")
        mod = mf.modules.get(parent)
        if mod is None or not getattr(mod, "__path__", None):
            return bool(parent) and parent in mf.modules
        for d in mod.__path__:
            if any((Path(d) / (leaf + ext)).exists() for ext in ("", ".py", ".pyd", ".cp312-win_amd64.pyd")):
                return False
        return True

    missing = []
    for name, callers in mf.badmodules.items():
        if name.startswith(("winrt", "sherpa_onnx.lib")) or name == "devtools" or is_attribute(name):
            continue
        top = name.split(".")[0]
        if name in OPTIONAL or top in OPTIONAL or name in WINDOWS_BUILTINS:
            continue
        callers = [c for c in callers if c != "-"]
        missing.append((name, sorted(callers)[:4]))
    # Only report modules imported by our app or by modules our app actually reaches unconditionally
    ours = [(n, c) for n, c in missing if any(x.startswith("echorewind") for x in c)]
    print(f"{len(mf.modules)} modules reachable; {len(missing)} unresolved names (mostly optional or platform-specific)")
    for n, c in sorted(missing):
        print("  unresolved:", n, "<-", ", ".join(c))
    if ours:
        print("ERROR: modules imported by EchoRewind itself are missing:", ours)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
