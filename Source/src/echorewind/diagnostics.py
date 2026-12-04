"""Logging set-up, crash handling and the 'Copy diagnostic info' report.

Logs never contain audio or transcript text. They rotate at 1 MB (3 files kept).
"""

from __future__ import annotations

import faulthandler
import logging
import os
import platform
import sys
import threading
import traceback
from logging.handlers import RotatingFileHandler

from . import APP_NAME, __version__
from .paths import logs_dir

log = logging.getLogger("echorewind")
_fault_file = None


def setup_logging(debug: bool = False) -> None:
    global _fault_file
    root = logging.getLogger()
    if any(getattr(h, "_echorewind", False) for h in root.handlers):
        return
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    try:
        fh = RotatingFileHandler(logs_dir() / "echorewind.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        fh.setFormatter(fmt)
        fh._echorewind = True  # type: ignore[attr-defined]
        root.addHandler(fh)
    except OSError:
        pass
    if sys.stderr is not None:          # no console in the windowed build
        sh = logging.StreamHandler(sys.stderr)
        sh.setFormatter(fmt)
        sh._echorewind = True  # type: ignore[attr-defined]
        root.addHandler(sh)
    try:
        _fault_file = open(logs_dir() / "crash.log", "a", encoding="utf-8")
        faulthandler.enable(_fault_file)
    except Exception:
        pass
    log.info("%s %s starting (Python %s, %s)", APP_NAME, __version__, platform.python_version(), platform.platform())


def install_exception_hooks(on_error=None) -> None:
    """Log unhandled exceptions (UI and worker threads) and let the UI show a friendly message."""

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, tb)
            return
        text = "".join(traceback.format_exception(exc_type, exc, tb))
        log.error("Unhandled exception:\n%s", text)
        if on_error is not None:
            try:
                on_error(text)
            except Exception:
                pass

    def thread_hook(args):
        if args.exc_type is SystemExit:
            return
        text = "".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        log.error("Unhandled exception in thread %s:\n%s", getattr(args.thread, "name", "?"), text)

    sys.excepthook = hook
    threading.excepthook = thread_hook


def diagnostic_report(controller=None) -> str:
    from .winsys.winutil import is_packaged, windows_version
    lines = [
        f"{APP_NAME} {__version__}",
        f"OS: {windows_version()} ({platform.machine()})",
        f"Packaged (MSIX): {is_packaged()}",
        f"Python: {platform.python_version()}",
        f"CPU threads: {os.cpu_count()}",
    ]
    try:
        from PySide6 import __version__ as pyside_version
        from PySide6.QtCore import qVersion
        lines.append(f"Qt: {qVersion()} (PySide6 {pyside_version})")
    except Exception:
        pass
    if controller is not None:
        try:
            st = controller.capture_status
            lines += [
                f"Capture: {st.state.value}; device rate {st.rate} Hz; channels {st.channels}",
                f"Device chosen: {'Windows default' if not controller.settings['capture_device'] else 'specific'}",
                f"Detail: {st.detail[:200]}" if st.detail else "Detail: -",
                f"Buffer: {controller.ring.buffered_seconds:.0f}/{controller.ring.capacity_seconds:.0f} s at "
                f"{controller.ring.rate} Hz, {controller.ring.ram_bytes / 1048576:.0f} MB",
                f"Speech models: {', '.join(controller.engine.available_qualities()) or 'none'}; "
                f"loaded: {controller.engine.loaded_quality or 'no'}",
                f"Shortcut problems: {controller.hotkey_errors or 'none'}",
                f"Startup task: {controller.startup_state}",
                f"Saved moments: {controller.store.count()}",
            ]
            s = controller.settings
            for key in ("ui_language", "theme", "buffer_minutes", "transcription_quality", "transcription_language",
                        "clear_on_lock", "keep_engine_loaded", "close_to_tray"):
                lines.append(f"  {key} = {s[key]}")
        except Exception as exc:
            lines.append(f"(controller details unavailable: {exc})")
    lines.append("No audio, transcripts or file names are included in this report.")
    return "\n".join(lines)
