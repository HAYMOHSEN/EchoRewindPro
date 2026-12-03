"""Small always-on-top pill shown during instant replay and for quick confirmations.
It never takes keyboard focus away from the app you are using."""

from __future__ import annotations

import time

from PySide6.QtCore import QPoint, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QWidget

from .. import i18n
from . import icons, theme
from .widgets import hbox, label, vbox


class Overlay(QWidget):
    def __init__(self, controller):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.c = controller
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.frame = QFrame(self)
        self.frame.setObjectName("Overlay")
        self.icon = QLabel()
        self.title = label("", "H3")
        self.hint = label("", "Caption")
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(300)
        text = vbox(self.title, self.hint, self.bar, spacing=4)
        hbox(self.icon, text, spacing=14, margins=(18, 14, 22, 14), parent=self.frame)
        vbox(self.frame, margins=(10, 10, 10, 10), parent=self)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        self._replay_len = 0.0
        self._replay_speed = 1.0
        self._started = 0.0

    def _place(self) -> None:
        self.adjustSize()
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.move(QPoint(geo.center().x() - self.width() // 2, geo.bottom() - self.height() - 48))

    def show_replay(self, seconds: float, speed: float, hotkey: str) -> None:
        p = theme.current()
        self.icon.setPixmap(icons.pixmap("rotate-ccw", p.amber, 26))
        self.title.setText(i18n.t("ov.replaying", seconds=i18n.seconds_label(seconds)))
        self.hint.setText(i18n.t("ov.stop_hint", hotkey=hotkey) if hotkey else "")
        self.hint.setVisible(bool(hotkey))
        self.bar.setValue(0)
        self.bar.show()
        self._replay_len = seconds / max(0.1, speed)
        self._started = time.monotonic()
        self._hide_timer.stop()
        self._timer.start(50)
        self._place()
        self.show()
        self.raise_()

    def _tick(self) -> None:
        if self._replay_len <= 0:
            return
        frac = (time.monotonic() - self._started) / self._replay_len
        self.bar.setValue(int(min(1.0, frac) * 1000))

    def finish_replay(self) -> None:
        self._timer.stop()
        self.bar.setValue(1000)
        self._hide_timer.start(400)

    def flash(self, text: str, kind: str = "info", ms: int = 1800) -> None:
        p = theme.current()
        name, color = {"ok": ("circle-check", p.success), "error": ("circle-alert", p.danger)}.get(kind, ("info", p.accent))
        self._timer.stop()
        self.icon.setPixmap(icons.pixmap(name, color, 24))
        self.title.setText(text)
        self.hint.hide()
        self.bar.hide()
        self._place()
        self.show()
        self.raise_()
        self._hide_timer.start(ms)
