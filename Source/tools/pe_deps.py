"""Checks that every DLL imported by the binaries in a Windows layout can be found.

A DLL counts as found if it is in the package (any folder that Windows or the loading
code searches) or is a Windows system DLL. Run on the assembled layout before packaging:
    python tools/pe_deps.py <layout-dir> [--report out.json]
Exit code 1 if anything is missing.
"""
import json
import sys
from pathlib import Path

import pefile

# DLLs that ship with every supported Windows 10/11 installation.
SYSTEM = {n.lower() for n in """
kernel32.dll user32.dll gdi32.dll advapi32.dll shell32.dll ole32.dll oleaut32.dll comdlg32.dll ws2_32.dll
winmm.dll version.dll shlwapi.dll imm32.dll uxtheme.dll dwmapi.dll setupapi.dll crypt32.dll bcrypt.dll
ncrypt.dll secur32.dll iphlpapi.dll dnsapi.dll netapi32.dll userenv.dll wtsapi32.dll mpr.dll winspool.drv
comctl32.dll msvcrt.dll ntdll.dll rpcrt4.dll psapi.dll dbghelp.dll d3d9.dll d3d11.dll d3d12.dll dxgi.dll
dcomp.dll dwrite.dll d2d1.dll opengl32.dll glu32.dll avrt.dll mmdevapi.dll ksuser.dll authz.dll
shcore.dll propsys.dll wininet.dll winhttp.dll urlmon.dll cfgmgr32.dll powrprof.dll combase.dll
windowscodecs.dll mfplat.dll mfreadwrite.dll mf.dll msimg32.dll hid.dll wintrust.dll normaliz.dll
dxcore.dll d3dcompiler_47.dll cabinet.dll msi.dll uiautomationcore.dll oleacc.dll usp10.dll credui.dll wevtapi.dll tdh.dll pdh.dll icu.dll icuuc.dll icuin.dll
api-ms-win-core-synch-l1-2-0.dll api-ms-win-core-winrt-l1-1-0.dll api-ms-win-core-winrt-string-l1-1-0.dll
api-ms-win-core-path-l1-1-0.dll mscoree.dll ucrtbase.dll ext-ms-win-ntuser-window-l1-1-0.dll
""".split()}


def is_system(name: str) -> bool:
    n = name.lower()
    return n in SYSTEM or n.startswith("api-ms-win-") or n.startswith("ext-ms-")


def imports(path: Path) -> list[str]:
    try:
        pe = pefile.PE(str(path), fast_load=True)
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                                               pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"]])
        names = [e.dll.decode("ascii", "ignore") for e in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])]
        names += [e.dll.decode("ascii", "ignore") for e in getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", [])]
        machine = pe.FILE_HEADER.Machine
        pe.close()
        if machine != 0x8664:
            return ["!!not-x64"]
        return names
    except pefile.PEFormatError:
        return []


def check(layout: Path) -> dict:
    binaries = [p for p in layout.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")]
    by_name: dict[str, list[Path]] = {}
    for p in binaries:
        by_name.setdefault(p.name.lower(), []).append(p)
    missing = {}
    for b in binaries:
        for dll in imports(b):
            if dll == "!!not-x64":
                missing.setdefault(str(b.relative_to(layout)), []).append("not an x64 binary")
                continue
            if is_system(dll):
                continue
            if dll.lower() in by_name:
                continue
            missing.setdefault(str(b.relative_to(layout)), []).append(dll)
    return {"binaries": len(binaries), "missing": missing}


if __name__ == "__main__":
    root = Path(sys.argv[1])
    res = check(root)
    if "--report" in sys.argv:
        Path(sys.argv[sys.argv.index("--report") + 1]).write_text(json.dumps(res, indent=2))
    print(f"{res['binaries']} binaries checked")
    for k, v in sorted(res["missing"].items()):
        print("MISSING", k, "->", ", ".join(sorted(set(v))))
    sys.exit(1 if res["missing"] else 0)
