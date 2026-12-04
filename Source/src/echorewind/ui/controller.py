"""AppController: owns the engine objects and connects them to windows, tray and shortcuts.

Background threads never touch widgets: they emit Qt signals, which Qt delivers on the
UI thread.
"""

from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QApplication

from .. import i18n
from ..core.audio_backend import AudioSystem
from ..core.capture import CaptureState, CaptureStatus, LoopbackCapture
from ..core.clip import Clip
from ..core.engine_client import EngineClient
from ..core.moments import MomentStore
from ..core.playback import Player, PlayerState
from ..core.ring_buffer import RingBuffer
from ..core.transcriber import TranscriptionError
from ..paths import backups_dir, data_dir, models_dir
from ..settings import Settings
from ..winsys import autostart
from ..winsys.hotkeys import GlobalHotkeys, ShortcutError

log = logging.getLogger(__name__)

HOTKEY_ACTIONS = ("rewind", "replay", "transcribe", "pause")
ENGINE_IDLE_SECONDS = 300


def _demo_module():
    """Developer-only simulated sound source (see devtools/demo_audio.py). Not in release builds."""
    import os
    spec = os.environ.get("ECHOREWIND_DEMO_AUDIO")
    if not spec:
        return None
    try:
        from ..devtools import demo_audio
    except ImportError:
        return None
    log.warning("Using the developer demo audio source")
    return demo_audio.module(spec)


class TranscriptionJob(QObject):
    progress = Signal(float, str)
    finished = Signal(object)          # Transcript
    failed = Signal(str, str)          # code, detail

    def __init__(self, engine: EngineClient, clip: Clip, language: str, quality: str, translate: bool):
        super().__init__()
        self._engine = engine
        self._clip = clip
        self._opts = dict(language=language, quality=quality, translate=translate)
        self.cancelled = False

    def start(self) -> None:
        threading.Thread(target=self._run, name="transcribe", daemon=True).start()

    def cancel(self) -> None:
        self.cancelled = True
        self._engine.cancel()

    def _run(self) -> None:
        try:
            tr = self._engine.transcribe(self._clip.float_mono(), self._clip.rate,
                                         progress=lambda f, s: self.progress.emit(f, s), **self._opts)
            if self.cancelled:
                self.failed.emit("cancelled", "")
            else:
                self.finished.emit(tr)
        except TranscriptionError as exc:
            self.failed.emit("cancelled" if self.cancelled else exc.code, exc.detail)
        except Exception as exc:  # pragma: no cover
            log.exception("Transcription failed")
            self.failed.emit("engine", str(exc))


class AppController(QObject):
    captureStatusChanged = Signal(object)          # CaptureStatus
    playerStateChanged = Signal(str, str)
    momentsChanged = Signal()
    engineStateChanged = Signal()
    settingChanged = Signal(str, object)
    hotkeyStatusChanged = Signal()
    startupStateChanged = Signal(str)
    notice = Signal(str, str)                      # message, kind

    # Background threads emit these; Qt queues them to the UI thread, where they are
    # re-emitted as the public signals above. That way every listener (lambdas included)
    # always runs on the UI thread.
    _capture_raw = Signal(object)
    _player_raw = Signal(str, str)
    _engine_raw = Signal()
    _startup_raw = Signal(str)
    _notice_raw = Signal(str, str)

    def __init__(self, app: QApplication, settings: Settings):
        super().__init__()
        self.app = app
        self.settings = settings
        self.audio = AudioSystem(module=_demo_module())
        self.ring = RingBuffer(settings["buffer_minutes"] * 60)
        self._capture_raw.connect(self._relay_capture)
        self._player_raw.connect(self._relay_player)
        self._engine_raw.connect(self._relay_engine)
        self._startup_raw.connect(self._relay_startup)
        self._notice_raw.connect(self._relay_notice)
        self.capture = LoopbackCapture(self.ring, self.audio, on_status=self._capture_raw.emit)
        self.capture.set_preferred_device(settings["capture_device"])
        self.player = Player(self.audio, self.ring, on_state=lambda s, m: self._player_raw.emit(s.value, m))
        self.engine = EngineClient(models_dir())
        self.store = MomentStore(data_dir() / "echorewind.db", backups_dir())
        self.hotkeys = GlobalHotkeys(app)
        self.hotkeys.activated.connect(self._on_hotkey)
        self.hotkey_errors: dict[str, str] = {}
        self.startup_state = autostart.UNAVAILABLE
        self.instant_replay_active = False
        self._closing = False

        # windows (created by the app module; set later)
        self.main_window = None
        self.rewind_panel = None
        self.overlay = None
        self.tray = None

        settings.subscribe(self._on_setting)
        self.playerStateChanged.connect(self._on_player_state)
        self._idle_timer = QTimer(self)
        self._idle_timer.timeout.connect(self._engine_housekeeping)
        self._idle_timer.start(30_000)

    # ------------------------------------------------------------ thread hops
    def _relay_capture(self, status) -> None:
        self.captureStatusChanged.emit(status)

    def _relay_player(self, state: str, message: str) -> None:
        self.playerStateChanged.emit(state, message)

    def _relay_engine(self) -> None:
        self.engineStateChanged.emit()

    def _relay_startup(self, state: str) -> None:
        if state in (autostart.ENABLED, autostart.DISABLED):
            self.settings.set("start_with_windows", state == autostart.ENABLED)
        self.startupStateChanged.emit(state)

    def _relay_notice(self, message: str, kind: str) -> None:
        self.notice.emit(message, kind)

    def post_notice(self, message: str, kind: str = "info") -> None:
        """Safe from any thread."""
        self._notice_raw.emit(message, kind)

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if self.settings["capture_on_start"]:
            self.capture.start()
        else:
            self.capture.start()
            self.capture.pause()
        self.apply_hotkeys()
        threading.Thread(target=self._background_startup, daemon=True).start()

    def _background_startup(self) -> None:
        try:
            self.store.backup_if_due()
        except Exception as exc:
            log.warning("Automatic backup failed: %s", exc)
        state = autostart.get_state()
        self.startup_state = state
        self._startup_raw.emit(state)

    def shutdown(self) -> None:
        if self._closing:
            return
        self._closing = True
        log.info("Shutting down")
        try:
            self.hotkeys.unregister_all()
        except Exception:
            pass
        self.player.stop()
        self.capture.stop()
        self.engine.shutdown()
        self.audio.shutdown()
        self.ring.clear()
        try:
            self.store.close()
        except Exception:
            pass

    # ------------------------------------------------------------ status helpers
    @property
    def capture_status(self) -> CaptureStatus:
        return self.capture.status

    def state_text(self) -> str:
        st = self.capture.status.state
        return i18n.t({
            CaptureState.LISTENING: "status.listening", CaptureState.PAUSED: "status.paused",
            CaptureState.STARTING: "status.starting", CaptureState.RECONNECTING: "status.reconnecting",
            CaptureState.UNAVAILABLE: "status.unavailable", CaptureState.STOPPED: "status.stopped",
        }[st])

    def default_seconds(self) -> int:
        return int(self.settings["default_rewind_seconds"])

    def hotkey_text(self, action: str) -> str:
        from ..winsys.hotkeys import display
        if action in self.hotkey_errors:
            return ""
        return display(self.settings[f"hotkey_{action}"])

    # ------------------------------------------------------------ shortcuts
    def apply_hotkeys(self) -> None:
        self.hotkey_errors.clear()
        seen: dict[str, str] = {}
        for action in HOTKEY_ACTIONS:
            text = self.settings[f"hotkey_{action}"]
            try:
                if text and text in seen:
                    self.hotkeys.unregister(action)
                    raise ShortcutError("duplicate")
                if text:
                    seen[text] = action
                self.hotkeys.register(action, text)
            except ShortcutError as exc:
                if exc.code != "unsupported_platform":
                    self.hotkey_errors[action] = exc.code
        self.hotkeyStatusChanged.emit()

    def _on_hotkey(self, action: str) -> None:
        log.info("Shortcut: %s", action)
        if action == "rewind":
            self.open_rewind()
        elif action == "replay":
            self.toggle_instant_replay()
        elif action == "transcribe":
            self.open_rewind(auto_transcribe=True)
        elif action == "pause":
            self.toggle_pause(show_overlay=True)

    # ------------------------------------------------------------ actions
    def open_rewind(self, auto_transcribe: bool = False) -> None:
        if self.instant_replay_active:
            self.player.stop()
        if self.rewind_panel is not None:
            self.rewind_panel.open_snapshot(self.ring.snapshot(), auto_transcribe=auto_transcribe)
        self.preload_engine()

    def toggle_instant_replay(self) -> None:
        if self.instant_replay_active and self.player.is_active:
            self.player.stop()
            return
        seconds = self.default_seconds()
        clip = self.ring.snapshot(seconds)
        if clip.duration < 0.3:
            if self.overlay:
                self.overlay.flash(i18n.t("ov.nothing"), "info")
            return
        self.player.play(clip, speed=self.settings["replay_speed"], clarity=self.settings["clarity_boost"])
        self.instant_replay_active = True
        if self.overlay:
            self.overlay.show_replay(clip.duration, self.settings["replay_speed"], self.hotkey_text("replay"))

    def _on_player_state(self, state: str, message: str) -> None:
        if state in (PlayerState.FINISHED.value, PlayerState.ERROR.value, PlayerState.IDLE.value):
            was_instant = self.instant_replay_active
            self.instant_replay_active = False
            if was_instant and self.overlay is not None:
                if state == PlayerState.ERROR.value:
                    self.overlay.flash(i18n.t("err.play", detail=message), "error")
                else:
                    self.overlay.finish_replay()

    def toggle_pause(self, show_overlay: bool = False) -> None:
        if self.capture.paused:
            self.capture.resume()
            msg = i18n.t("ov.resumed")
        else:
            self.capture.pause()
            msg = i18n.t("ov.paused")
        if show_overlay and self.overlay:
            self.overlay.flash(msg, "info")
        self._capture_raw.emit(self.capture.status)

    def clear_memory(self, show_overlay: bool = False) -> None:
        self.player.stop()
        self.ring.clear()
        if self.rewind_panel is not None:
            self.rewind_panel.on_memory_cleared()
        if show_overlay and self.overlay:
            self.overlay.flash(i18n.t("ov.cleared"), "ok")
        log.info("Memory cleared")

    def on_lock_or_sleep(self) -> None:
        if self.settings["clear_on_lock"]:
            log.info("PC locking or sleeping: clearing memory")
            self.clear_memory()

    # ------------------------------------------------------------ engine
    def preload_engine(self) -> None:
        quality = self.settings["transcription_quality"]
        if quality not in self.engine.available_qualities() or self.engine.busy:
            return
        if self.engine.loaded_quality == quality:
            return

        def work():
            try:
                self.engine.preload(quality)
            except TranscriptionError as exc:
                log.info("Engine preload: %s", exc.code)
            self._engine_raw.emit()

        threading.Thread(target=work, name="engine-preload", daemon=True).start()

    def new_transcription(self, clip: Clip, language: str, quality: str, translate: bool) -> TranscriptionJob:
        job = TranscriptionJob(self.engine, clip, language, quality, translate)
        job.finished.connect(lambda *_: self._engine_raw.emit())
        job.failed.connect(lambda *_: self._engine_raw.emit())
        return job

    def _engine_housekeeping(self) -> None:
        if self.settings["keep_engine_loaded"]:
            return
        if self.rewind_panel is not None and self.rewind_panel.isVisible():
            return
        if self.engine.unload_if_idle(ENGINE_IDLE_SECONDS):
            self.engineStateChanged.emit()

    # ------------------------------------------------------------ appearance
    def reapply_appearance(self) -> None:
        from . import icons, theme
        i18n.set_language(self.settings["ui_language"])
        theme.apply(self.app, self.settings["theme"])
        icons.clear_cache()
        self.app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if i18n.is_rtl() else Qt.LayoutDirection.LeftToRight)
        if self.main_window is not None:
            self.main_window.rebuild()
        if self.tray is not None:
            self.tray.rebuild()

    # ------------------------------------------------------------ settings
    def _on_setting(self, key: str, value) -> None:
        if key == "buffer_minutes":
            self.ring.resize(int(value) * 60)
        elif key == "capture_device":
            self.capture.set_preferred_device(value)
        elif key.startswith("hotkey_"):
            self.apply_hotkeys()
        elif key == "transcription_quality":
            if self.rewind_panel is not None and self.rewind_panel.isVisible():
                self.preload_engine()
        elif key == "keep_engine_loaded" and value:
            self.preload_engine()
        self.settingChanged.emit(key, value)

    def set_startup(self, enabled: bool, done: Optional[Callable[[str], None]] = None) -> None:
        def work():
            state = autostart.set_enabled(enabled)
            self.startup_state = state
            self._startup_raw.emit(state)

        threading.Thread(target=work, name="startup-task", daemon=True).start()
