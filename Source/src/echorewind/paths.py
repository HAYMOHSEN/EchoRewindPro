"""Where EchoRewind Pro keeps its files.

Layout of an installed build (MSIX or portable folder)::

    EchoRewindPro.exe          launcher
    python312.dll ...          Python runtime
    runtime/Lib ...            standard library and packages
    app/echorewind/...         this package
    models/whisper-base/...    speech models
    models/whisper-small/...
    models/vad/silero_vad.onnx

User data always lives in %LOCALAPPDATA%\\EchoRewindPro (MSIX redirects this to the
package's private folder automatically, and removes it on uninstall).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_ID

_PACKAGE_DIR = Path(__file__).resolve().parent


def package_dir() -> Path:
    return _PACKAGE_DIR


def resources_dir() -> Path:
    return _PACKAGE_DIR / "resources"


def install_root() -> Path:
    """Folder that contains the launcher (installed build) or the source checkout (development)."""
    override = os.environ.get("ECHOREWIND_ROOT")
    if override:
        return Path(override)
    # Installed: .../app/echorewind/paths.py -> root is two levels above "echorewind".
    candidate = _PACKAGE_DIR.parent.parent
    if (candidate / "models").is_dir():
        return candidate
    # Development checkout: Source/src/echorewind -> Source
    dev = _PACKAGE_DIR.parent.parent
    return dev


def models_dir() -> Path:
    override = os.environ.get("ECHOREWIND_MODELS")
    if override:
        return Path(override)
    return install_root() / "models"


def data_dir() -> Path:
    override = os.environ.get("ECHOREWIND_DATA")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / APP_ID
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share")) / APP_ID
    base.mkdir(parents=True, exist_ok=True)
    return base


def logs_dir() -> Path:
    d = data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def backups_dir() -> Path:
    d = data_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def is_installed_build() -> bool:
    exe = Path(sys.executable).name.lower()
    return exe.startswith("echorewindpro")
