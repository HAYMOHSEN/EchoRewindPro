"""Notification-area icon and menu."""

from __future__ import annotations

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .. import i18n
from . import icons, theme

t = i18n.t


class Tray(QSystemTrayIcon):
    def __init__(self, controller, show_window, quit_app):
        super().__init__(icons.app_icon())
        self.c = controller
        self._show_window = show_window
        self._quit = quit_app
        self.menu = QMenu()
        self.setContextMenu(self.menu)
        self.activated.connect(self._activated)
        controller.captureStatusChanged.connect(lambda *_: self.rebuild())
        controller.settingChanged.connect(lambda k, v: self.rebuild() if k in ("default_rewind_seconds", "ui_language", "theme") or k.startswith("hotkey_") else None)
        controller.hotkeyStatusChanged.connect(self.rebuild)
        self.rebuild()

    def _action(self, text: str, icon: str, fn, hotkey: str = "") -> QAction:
        label = f"{text}\t{hotkey}" if hotkey else text
        act = QAction(icons.icon(icon, theme.current().text, 16), label, self.menu)
        act.triggered.connect(lambda *_: fn())
        self.menu.addAction(act)
        return act

    def rebuild(self) -> None:
        m = self.menu
        m.clear()
        secs = i18n.seconds_label(self.c.default_seconds())
        self._action(t("tray.rewind"), "rewind", self.c.open_rewind, self.c.hotkey_text("rewind"))
        self._action(t("tray.replay", seconds=secs), "rotate-ccw", self.c.toggle_instant_replay, self.c.hotkey_text("replay"))
        self._action(t("tray.transcribe", seconds=secs), "captions", lambda: self.c.open_rewind(auto_transcribe=True),
                     self.c.hotkey_text("transcribe"))
        m.addSeparator()
        paused = self.c.capture.paused
        self._action(t("status.resume") if paused else t("status.pause"), "circle-play" if paused else "circle-pause",
                     self.c.toggle_pause, self.c.hotkey_text("pause"))
        self._action(t("tray.clear"), "eraser", lambda: self.c.clear_memory(show_overlay=True))
        m.addSeparator()
        self._action(t("tray.open"), "audio-lines", self._show_window)
        self._action(t("tray.quit"), "power", self._quit)
        self.setToolTip(t("tray.tooltip", state=self.c.state_text()))

    def _activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._show_window()
