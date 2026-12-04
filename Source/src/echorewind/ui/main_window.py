"""Main window: sidebar navigation + pages. Closing it keeps EchoRewind running in the tray."""

from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QButtonGroup, QFrame, QLabel, QMainWindow, QPushButton, QStackedWidget, QWidget

from .. import i18n
from ..core.capture import CaptureState
from ..winsys import winutil
from . import icons, theme
from .page_about import AboutPage
from .page_home import HomePage
from .page_moments import MomentsPage
from .page_settings import SettingsPage
from .widgets import Dot, ElidedLabel, Toast, button, hbox, label, vbox

log = logging.getLogger(__name__)
t = i18n.t


class MainWindow(QMainWindow):
    def __init__(self, controller, on_quit, show_tour):
        super().__init__()
        self.c = controller
        self._on_quit = on_quit
        self._show_tour = show_tour
        self._page_index = 0
        self.setWindowTitle("EchoRewind Pro")
        self.setWindowIcon(icons.app_icon())
        self.setMinimumSize(980, 660)
        self.resize(1180, 780)
        geo = controller.settings["window_geometry"]
        if geo:
            try:
                self.restoreGeometry(QByteArray.fromBase64(geo.encode("ascii")))
            except Exception:
                pass
        self._rebuild_pending = False
        self.build()
        controller.captureStatusChanged.connect(lambda *_: self._refresh_status())
        controller.settingChanged.connect(self._on_setting)
        controller.notice.connect(lambda msg, kind: self.toast.show_message(msg, kind))
        for i in range(4):
            sc = QShortcut(QKeySequence(f"Ctrl+{i + 1}"), self)
            sc.activated.connect(lambda i=i: self.go(i))
        self._session_registered = False

    # ------------------------------------------------------------ build
    def build(self) -> None:
        p = theme.current()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if i18n.is_rtl() else Qt.LayoutDirection.LeftToRight)
        central = QWidget()
        self.setCentralWidget(central)
        side = QFrame()
        side.setObjectName("Sidebar")
        side.setFixedWidth(248)
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(36, small=True))
        brand = vbox(label("EchoRewind Pro", "Brand"), label("by Jotech", "BrandSub"), spacing=0)
        sl = vbox(spacing=4, margins=(16, 20, 16, 16), parent=side)
        sl.addLayout(hbox(logo, brand, "stretch", spacing=10))
        sl.addSpacing(22)
        self.nav = QButtonGroup(self)
        self.nav_buttons: list[QPushButton] = []
        for i, (key, icon_name) in enumerate((("nav.home", "audio-lines"), ("nav.moments", "bookmark"),
                                               ("nav.settings", "settings"), ("nav.about", "circle-help"))):
            b = button(t(key), icon_name, "Nav", icon_color=p.text2)
            b.setCheckable(True)
            b.setToolTip(f"{t(key)} (Ctrl+{i + 1})")
            self.nav.addButton(b, i)
            self.nav_buttons.append(b)
            sl.addWidget(b)
        self.nav.idClicked.connect(self.go)
        sl.addStretch(1)

        status = QFrame()
        status.setObjectName("StatusCard")
        self.dot = Dot(p.success, 9, pulse=True)
        self.state = label("", "H3")
        self.device = ElidedLabel("", "Caption")
        self.pause_btn = button("", None, on_click=lambda: self.c.toggle_pause())
        vbox(hbox(self.dot, self.state, "stretch", spacing=6), self.device, self.pause_btn, spacing=6,
             margins=(12, 12, 12, 12), parent=status)
        sl.addWidget(status)

        self.stack = QStackedWidget()
        self.home = HomePage(self.c, self.open_moment)
        self.moments = MomentsPage(self.c)
        self.settings_page = SettingsPage(self.c)
        self.about = AboutPage(self.c, self._show_tour)
        for page in (self.home, self.moments, self.settings_page, self.about):
            self.stack.addWidget(page)
        hbox(side, self.stack, spacing=0, parent=central)
        self.toast = Toast(central)
        self.go(self._page_index)
        self._refresh_status()
        winutil.set_dark_title_bar(int(self.winId()), p.name == "dark")

    def rebuild(self) -> None:
        """Re-create all pages (after a theme or language change)."""
        self._rebuild_pending = False
        self.build()

    def go(self, index: int) -> None:
        self._page_index = index
        self.stack.setCurrentIndex(index)
        self.nav_buttons[index].setChecked(True)
        p = theme.current()
        for i, (b, name) in enumerate(zip(self.nav_buttons, ("audio-lines", "bookmark", "settings", "circle-help"))):
            b.setIcon(icons.icon(name, p.accent if i == index else p.text2, 18))

    def open_moment(self, moment_id: int) -> None:
        self.show_and_raise()
        self.go(1)
        self.moments.select(moment_id)

    def show_and_raise(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    # ------------------------------------------------------------ status
    def _refresh_status(self) -> None:
        p = theme.current()
        st = self.c.capture_status
        color = {CaptureState.LISTENING: p.success, CaptureState.PAUSED: p.text3,
                 CaptureState.UNAVAILABLE: p.danger}.get(st.state, p.warning)
        self.dot.set_color(color)
        self.dot.set_pulse(st.state is CaptureState.LISTENING)
        self.state.setText(self.c.state_text())
        self.device.setText(st.device or (st.detail if st.state is CaptureState.UNAVAILABLE else ""))
        paused = st.state is CaptureState.PAUSED
        self.pause_btn.setText(t("status.resume") if paused else t("status.pause"))
        self.pause_btn.setIcon(icons.icon("circle-play" if paused else "circle-pause", p.text, 16))

    def _on_setting(self, key: str, value) -> None:
        if key in ("theme", "ui_language") and not self._rebuild_pending:
            self._rebuild_pending = True
            QTimer.singleShot(0, self.c.reapply_appearance)

    # ------------------------------------------------------------ window events
    def register_session(self) -> None:
        """Ask Windows to tell this (possibly hidden) window when the PC locks or sleeps."""
        if not self._session_registered:
            self._session_registered = winutil.register_session_notifications(int(self.winId()))

    def nativeEvent(self, event_type, message):
        try:
            if bytes(event_type) == b"windows_generic_MSG" and winutil.is_lock_or_sleep(int(message)):
                self.c.on_lock_or_sleep()
        except Exception:
            pass
        return super().nativeEvent(event_type, message)

    def closeEvent(self, ev):
        self.c.settings.set("window_geometry", bytes(self.saveGeometry().toBase64()).decode("ascii"))
        if self.c.settings["close_to_tray"] and self.c.tray is not None and self.c.tray.isVisible():
            ev.ignore()
            self.hide()
            if not self.c.settings["tray_hint_shown"]:
                self.c.tray.showMessage("EchoRewind Pro", t("tray.still_running"), icons.app_icon(), 6000)
                self.c.settings.set("tray_hint_shown", True)
            return
        ev.ignore()
        self._on_quit()
