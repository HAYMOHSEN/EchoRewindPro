"""'Start with Windows'.

* Installed as MSIX (Store): uses the package's StartupTask, which Windows lists under
  Settings > Apps > Startup and in Task Manager, so the user stays in control.
  The task is declared disabled in the manifest and only enabled on request.
* Portable/unpackaged run: uses the per-user Run key.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from .. import STARTUP_TASK_ID
from .winutil import IS_WINDOWS, is_packaged

log = logging.getLogger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "EchoRewindPro"

# Result states (stable ids the UI translates)
ENABLED = "enabled"
DISABLED = "disabled"
DISABLED_BY_USER = "disabled_by_user"        # switched off in Task Manager/Settings: only the user can re-enable
DISABLED_BY_POLICY = "disabled_by_policy"
UNAVAILABLE = "unavailable"


def _startup_task():
    from winrt.windows.applicationmodel import StartupTask  # type: ignore
    return StartupTask.get_async(STARTUP_TASK_ID).get()


def _state_name(state) -> str:
    try:
        value = int(state)
    except Exception:
        value = int(getattr(state, "value", -1))
    return {0: DISABLED, 1: DISABLED_BY_USER, 2: ENABLED, 3: DISABLED_BY_POLICY, 4: ENABLED}.get(value, UNAVAILABLE)


def get_state() -> str:
    if not IS_WINDOWS:
        return UNAVAILABLE
    if is_packaged():
        try:
            return _state_name(_startup_task().state)
        except Exception as exc:
            log.warning("StartupTask query failed: %s", exc)
            return UNAVAILABLE
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_VALUE)
            return ENABLED
    except FileNotFoundError:
        return DISABLED
    except Exception:
        return UNAVAILABLE


def set_enabled(enabled: bool) -> str:
    """Returns the resulting state. Call from a worker thread (may wait for Windows)."""
    if not IS_WINDOWS:
        return UNAVAILABLE
    if is_packaged():
        try:
            task = _startup_task()
            if enabled:
                return _state_name(task.request_enable_async().get())
            task.disable()
            return _state_name(task.state)
        except Exception as exc:
            log.warning("StartupTask change failed: %s", exc)
            return UNAVAILABLE
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if enabled:
                exe = Path(sys.executable)
                winreg.SetValueEx(k, RUN_VALUE, 0, winreg.REG_SZ, f'"{exe}" --background')
            else:
                try:
                    winreg.DeleteValue(k, RUN_VALUE)
                except FileNotFoundError:
                    pass
        return get_state()
    except Exception as exc:
        log.warning("Run key change failed: %s", exc)
        return UNAVAILABLE
