"""System-wide keyboard shortcuts (Win32 RegisterHotKey).

Shortcuts are stored as portable text such as ``Ctrl+Alt+Z``. Windows refuses a
shortcut another app already owns; that is reported back so the UI can say so instead
of silently not working.
"""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

log = logging.getLogger(__name__)

WM_HOTKEY = 0x0312
MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000

_NAMED = {
    "SPACE": 0x20, "PGUP": 0x21, "PGDOWN": 0x22, "END": 0x23, "HOME": 0x24, "LEFT": 0x25, "UP": 0x26,
    "RIGHT": 0x27, "DOWN": 0x28, "INS": 0x2D, "INSERT": 0x2D, "DEL": 0x2E, "DELETE": 0x2E, "PAUSE": 0x13,
    "BACKSPACE": 0x08, "TAB": 0x09, "RETURN": 0x0D, "ENTER": 0x0D,
}
_MODS = {"CTRL": MOD_CONTROL, "CONTROL": MOD_CONTROL, "ALT": MOD_ALT, "SHIFT": MOD_SHIFT,
         "META": MOD_WIN, "WIN": MOD_WIN}


class ShortcutError(ValueError):
    """code: empty | no_modifier | unsupported_key | taken | unsupported_platform"""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class ParsedShortcut:
    mods: int
    vk: int
    text: str


def vk_for(key: str) -> int | None:
    k = key.upper()
    if len(k) == 1 and ("A" <= k <= "Z" or "0" <= k <= "9"):
        return ord(k)
    if k.startswith("F") and k[1:].isdigit() and 1 <= int(k[1:]) <= 24:
        return 0x70 + int(k[1:]) - 1
    if k.startswith("NUM+") or k.startswith("KEYPAD+"):
        return None
    return _NAMED.get(k)


def parse(text: str) -> ParsedShortcut:
    """Validate a shortcut such as 'Ctrl+Alt+Z'. Raises ShortcutError."""
    text = (text or "").strip()
    if not text:
        raise ShortcutError("empty")
    parts = [p.strip() for p in text.replace(" ", "").split("+") if p.strip()]
    if text.endswith("++"):
        parts.append("+")
    mods = 0
    key = None
    for p in parts:
        m = _MODS.get(p.upper())
        if m is not None:
            mods |= m
        elif key is None:
            key = p
        else:
            raise ShortcutError("unsupported_key")
    if key is None:
        raise ShortcutError("unsupported_key")
    vk = vk_for(key)
    if vk is None:
        raise ShortcutError("unsupported_key")
    is_fkey = 0x70 <= vk <= 0x87
    if not (mods & (MOD_CONTROL | MOD_ALT | MOD_WIN)) and not is_fkey:
        raise ShortcutError("no_modifier")
    return ParsedShortcut(mods, vk, normalise(text))


def normalise(text: str) -> str:
    order = ["Ctrl", "Alt", "Shift", "Meta"]
    parts = [p.strip() for p in (text or "").split("+") if p.strip()]
    mods = []
    key = ""
    for p in parts:
        u = p.upper()
        if u in ("CTRL", "CONTROL"):
            mods.append("Ctrl")
        elif u == "ALT":
            mods.append("Alt")
        elif u == "SHIFT":
            mods.append("Shift")
        elif u in ("META", "WIN"):
            mods.append("Meta")
        else:
            key = p.upper() if len(p) == 1 else p[:1].upper() + p[1:]
    mods = sorted(set(mods), key=order.index)
    return "+".join(mods + ([key] if key else []))


def display(text: str) -> str:
    """Human-friendly form ('Meta' is shown as 'Win')."""
    return "+".join("Win" if p == "Meta" else p for p in normalise(text).split("+")) if text else ""


class _Filter(QAbstractNativeEventFilter):
    def __init__(self, owner: "GlobalHotkeys"):
        super().__init__()
        self._owner = owner

    def nativeEventFilter(self, eventType, message):  # noqa: N802 (Qt name)
        try:
            if bytes(eventType) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                from ctypes import wintypes
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    if self._owner._dispatch(int(msg.wParam)):
                        return True, 0
        except Exception:
            log.exception("hotkey filter error")
        return False, 0


class GlobalHotkeys(QObject):
    """Registers named shortcuts; emits ``activated(name)``."""

    activated = Signal(str)

    def __init__(self, app):
        super().__init__()
        self._app = app
        self._ids: dict[str, int] = {}
        self._names: dict[int, str] = {}
        self._next_id = 0x4E50
        self._filter = None
        self._window = None
        self._hwnd = None
        self.supported = sys.platform == "win32"

    def _ensure_filter(self) -> None:
        if self._filter is None and self.supported:
            self._filter = _Filter(self)
            self._app.installNativeEventFilter(self._filter)
        if self._window is None and self.supported:
            # A hidden native window receives WM_HOTKEY. Window messages (unlike thread
            # messages) are not lost while a menu or a move/resize loop is running.
            from PySide6.QtCore import Qt
            from PySide6.QtWidgets import QWidget
            self._window = QWidget(None, Qt.WindowType.Tool)
            self._window.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
            self._window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
            self._hwnd = int(self._window.winId())

    def _dispatch(self, hotkey_id: int) -> bool:
        name = self._names.get(hotkey_id)
        if name:
            self.activated.emit(name)
            return True
        return False

    def register(self, name: str, text: str) -> None:
        """(Re)bind ``name``. Empty text just removes it. Raises ShortcutError."""
        self.unregister(name)
        if not text:
            return
        parsed = parse(text)
        if not self.supported:
            raise ShortcutError("unsupported_platform")
        import ctypes
        self._ensure_filter()
        hid = self._next_id
        self._next_id += 1
        user32 = ctypes.windll.user32
        user32.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_uint]
        ok = user32.RegisterHotKey(ctypes.c_void_p(self._hwnd), hid, parsed.mods | MOD_NOREPEAT, parsed.vk)
        if not ok:
            raise ShortcutError("taken")
        self._ids[name] = hid
        self._names[hid] = name
        log.info("Shortcut %s -> %s", name, parsed.text)

    def unregister(self, name: str) -> None:
        hid = self._ids.pop(name, None)
        if hid is None:
            return
        self._names.pop(hid, None)
        if self.supported:
            import ctypes
            user32 = ctypes.windll.user32
            user32.UnregisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.UnregisterHotKey(ctypes.c_void_p(self._hwnd), hid)

    def unregister_all(self) -> None:
        for name in list(self._ids):
            self.unregister(name)
        if self._filter is not None:
            self._app.removeNativeEventFilter(self._filter)
            self._filter = None
