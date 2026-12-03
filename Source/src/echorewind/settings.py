"""Validated, crash-safe user settings.

* Every value is checked against a specification (type, allowed values or range).
  Bad or unknown values fall back to the default instead of breaking the app.
* Writes are atomic (temporary file + ``os.replace``) and the previous good file is
  kept as ``settings.json.bak``; a corrupt file is moved aside and reported.
* Settings written by version 1 (``config.json``) are imported once.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger(__name__)

SCHEMA_VERSION = 2


@dataclass(frozen=True)
class Spec:
    default: Any
    kind: type
    choices: tuple | None = None
    minimum: float | None = None
    maximum: float | None = None

    def validate(self, value: Any) -> Any:
        if self.kind is bool:
            if isinstance(value, bool):
                return value
            return self.default
        if self.kind is float and isinstance(value, int) and not isinstance(value, bool):
            value = float(value)
        if self.kind is int and isinstance(value, float) and value.is_integer():
            value = int(value)
        if not isinstance(value, self.kind) or isinstance(value, bool) and self.kind is not bool:
            return self.default
        if self.choices is not None and value not in self.choices:
            return self.default
        if self.minimum is not None and value < self.minimum:
            return self.default
        if self.maximum is not None and value > self.maximum:
            return self.default
        if self.kind is str and len(value) > 512:
            return self.default
        return value


LANGUAGES = ("auto", "ar", "en", "fr", "es", "de", "tr", "ur", "fa", "hi", "id", "it", "pt", "ru", "zh", "ja", "ko")

SPECS: dict[str, Spec] = {
    # appearance
    "ui_language": Spec("system", str, ("system", "en", "ar")),
    "theme": Spec("system", str, ("system", "light", "dark")),
    # capture
    "buffer_minutes": Spec(3, int, (1, 2, 3, 5, 10)),
    "capture_device": Spec("", str),              # "" = follow the Windows default output
    "capture_on_start": Spec(True, bool),
    "clear_on_lock": Spec(True, bool),
    # replay
    "default_rewind_seconds": Spec(30, int, (10, 15, 30, 60, 120)),
    "replay_speed": Spec(1.0, float, (0.75, 1.0, 1.25, 1.5)),
    "clarity_boost": Spec(False, bool),
    # shortcuts (stored as portable text, e.g. "Ctrl+Alt+Z"; "" = none)
    "hotkey_rewind": Spec("Ctrl+Alt+Z", str),
    "hotkey_replay": Spec("Ctrl+Alt+X", str),
    "hotkey_transcribe": Spec("Ctrl+Alt+T", str),
    "hotkey_pause": Spec("", str),
    # transcription
    "transcription_quality": Spec("fast", str, ("fast", "accurate")),
    "transcription_language": Spec("auto", str, LANGUAGES),
    "translate_to_english": Spec(False, bool),
    "keep_engine_loaded": Spec(False, bool),
    # saved moments
    "save_audio_with_moments": Spec(False, bool),
    # behaviour
    "close_to_tray": Spec(True, bool),
    "start_with_windows": Spec(False, bool),
    "onboarding_done": Spec(False, bool),
    "tray_hint_shown": Spec(False, bool),
    "window_geometry": Spec("", str),
}


class Settings:
    """Thread-safe settings store. Observers are called after a value changes."""

    FILE_NAME = "settings.json"

    def __init__(self, folder: Path):
        self._folder = Path(folder)
        self._path = self._folder / self.FILE_NAME
        self._lock = threading.RLock()
        self._values: dict[str, Any] = {k: s.default for k, s in SPECS.items()}
        self._observers: list[Callable[[str, Any], None]] = []
        self.load_problem: str | None = None

    # ------------------------------------------------------------------ io
    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> "Settings":
        with self._lock:
            data = None
            if self._path.exists():
                try:
                    data = json.loads(self._path.read_text(encoding="utf-8"))
                    if not isinstance(data, dict):
                        raise ValueError("settings root is not an object")
                except Exception as exc:  # corrupt or unreadable
                    log.warning("Settings file unreadable (%s); trying backup", exc)
                    self._quarantine(self._path)
                    data = self._read_backup()
                    self.load_problem = "settings_restored" if data is not None else "settings_reset"
            else:
                data = self._import_v1()
            if data:
                for key, value in data.items():
                    spec = SPECS.get(key)
                    if spec is not None:
                        self._values[key] = spec.validate(value)
            self.save()
            return self

    def _read_backup(self) -> dict | None:
        bak = self._path.with_suffix(".json.bak")
        try:
            data = json.loads(bak.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    def _quarantine(self, path: Path) -> None:
        try:
            target = path.with_name(f"{path.name}.corrupt-{int(time.time())}")
            os.replace(path, target)
        except OSError:
            pass

    def _import_v1(self) -> dict | None:
        """Version 1 stored a small config.json in the same folder."""
        old = self._folder / "config.json"
        if not old.exists():
            return None
        try:
            v1 = json.loads(old.read_text(encoding="utf-8"))
        except Exception:
            return None
        out: dict[str, Any] = {}
        secs = v1.get("buffer_seconds")
        if isinstance(secs, int):
            minutes = max(1, round(secs / 60))
            out["buffer_minutes"] = min((1, 2, 3, 5, 10), key=lambda m: abs(m - minutes))
        if v1.get("default_rewind_seconds") in (10, 15, 30, 60, 120):
            out["default_rewind_seconds"] = v1["default_rewind_seconds"]
        if v1.get("whisper_language") in LANGUAGES:
            out["transcription_language"] = v1["whisper_language"]
        mods, key = v1.get("hotkey_mods"), v1.get("hotkey_key")
        if isinstance(mods, str) and isinstance(key, str) and key:
            parts = [p.strip().capitalize() for p in mods.split("+") if p.strip()]
            parts = ["Ctrl" if p.lower() == "ctrl" else p for p in parts]
            out["hotkey_rewind"] = "+".join(parts + [key.upper()])
        log.info("Imported version 1 settings: %s", sorted(out))
        return out

    def save(self) -> bool:
        with self._lock:
            payload = dict(self._values)
            payload["schema_version"] = SCHEMA_VERSION
            text = json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True)
            try:
                self._folder.mkdir(parents=True, exist_ok=True)
                if self._path.exists():
                    try:
                        bak = self._path.with_suffix(".json.bak")
                        bak.write_text(self._path.read_text(encoding="utf-8"), encoding="utf-8")
                    except Exception:
                        pass
                tmp = self._path.with_suffix(".json.tmp")
                with open(tmp, "w", encoding="utf-8") as fh:
                    fh.write(text)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, self._path)
                return True
            except OSError as exc:
                log.error("Could not save settings: %s", exc)
                return False

    # ------------------------------------------------------------- access
    def get(self, key: str) -> Any:
        with self._lock:
            return self._values[key]

    def __getitem__(self, key: str) -> Any:
        return self.get(key)

    def set(self, key: str, value: Any, save: bool = True) -> bool:
        """Set a value. Returns False (and changes nothing) if the value is invalid."""
        spec = SPECS[key]
        checked = spec.validate(value)
        if (checked != value or isinstance(value, bool) != (spec.kind is bool)
                or (spec.kind is str and not isinstance(value, str))):
            return False
        with self._lock:
            old = self._values.get(key)
            if old == checked:
                return True
            self._values[key] = checked
            if save:
                self.save()
        for cb in list(self._observers):
            try:
                cb(key, checked)
            except Exception:
                log.exception("Settings observer failed")
        return True

    def subscribe(self, callback: Callable[[str, Any], None]) -> None:
        self._observers.append(callback)

    def as_dict(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._values)

    def reset(self, keys: list[str] | None = None) -> None:
        for key in keys or list(SPECS):
            self.set(key, SPECS[key].default, save=False)
        self.save()
