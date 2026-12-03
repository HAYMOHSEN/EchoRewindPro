"""Small Windows helpers that degrade to no-ops elsewhere."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

log = logging.getLogger(__name__)

IS_WINDOWS = sys.platform == "win32"


def is_packaged() -> bool:
    """True when running with MSIX package identity (installed from the Store or an MSIX)."""
    if not IS_WINDOWS:
        return False
    try:
        import ctypes
        from ctypes import wintypes
        length = wintypes.UINT(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return rc != 15700          # APPMODEL_ERROR_NO_PACKAGE
    except Exception:
        return False


def set_app_user_model_id(app_id: str) -> None:
    """Groups taskbar buttons and notifications under the app when running unpackaged."""
    if not IS_WINDOWS or is_packaged():
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))
    except Exception:
        pass


def set_dark_title_bar(win_id: int, dark: bool) -> None:
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        value = ctypes.c_int(1 if dark else 0)
        dwm = ctypes.windll.dwmapi
        for attr in (20, 19):    # DWMWA_USE_IMMERSIVE_DARK_MODE (new id, then pre-20H1 id)
            if dwm.DwmSetWindowAttribute(ctypes.c_void_p(win_id), attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass


def open_folder(path: Path) -> bool:
    path = Path(path)
    try:
        path.mkdir(parents=True, exist_ok=True)
        if IS_WINDOWS:
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception as exc:
        log.warning("Could not open %s: %s", path, exc)
        return False


def reveal_file(path: Path) -> bool:
    if IS_WINDOWS:
        try:
            subprocess.Popen(["explorer", "/select,", str(path)])
            return True
        except Exception:
            return False
    return open_folder(Path(path).parent)


# --------------------------------------------------------------- session events
WM_WTSSESSION_CHANGE = 0x02B1
WM_POWERBROADCAST = 0x0218
WTS_SESSION_LOCK = 0x7
PBT_APMSUSPEND = 0x4


def register_session_notifications(win_id: int) -> bool:
    if not IS_WINDOWS:
        return False
    try:
        import ctypes
        return bool(ctypes.windll.wtsapi32.WTSRegisterSessionNotification(ctypes.c_void_p(win_id), 0))
    except Exception:
        return False


def is_lock_or_sleep(message_ptr: int) -> bool:
    """For QWidget.nativeEvent: True if the message says the PC is locking or going to sleep."""
    if not IS_WINDOWS:
        return False
    try:
        from ctypes import wintypes
        msg = wintypes.MSG.from_address(int(message_ptr))
        if msg.message == WM_WTSSESSION_CHANGE and msg.wParam == WTS_SESSION_LOCK:
            return True
        if msg.message == WM_POWERBROADCAST and msg.wParam == PBT_APMSUSPEND:
            return True
    except Exception:
        pass
    return False


def windows_version() -> str:
    if not IS_WINDOWS:
        import platform
        return platform.platform()
    try:
        v = sys.getwindowsversion()
        return f"Windows {v.major}.{v.minor} build {v.build}"
    except Exception:
        return "Windows"
