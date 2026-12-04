"""First-run welcome tour (three short pages)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel, QStackedWidget, QWidget

from .. import i18n
from ..winsys.hotkeys import normalise
from . import icons, theme
from .widgets import ShortcutField, ToggleSwitch, button, hbox, label, vbox

t = i18n.t


class Onboarding(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.setObjectName("Onboarding")
        self.c = controller
        self.setWindowTitle("EchoRewind Pro")
        self.setModal(True)
        self.setFixedSize(640, 520)
        p = theme.current()
        self.stack = QStackedWidget()

        # page 1
        p1 = QWidget()
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(96))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h1 = label(t("ob.p1_title"), "H1")
        h1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b1 = label(t("ob.p1_body"), "Muted", wrap=True)
        b1.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vbox("stretch", logo, 10, h1, b1, "stretch", spacing=12, margins=(30, 10, 30, 10), parent=p1)
        self.stack.addWidget(p1)

        # page 2
        p2 = QWidget()
        lay2 = vbox(spacing=14, margins=(30, 10, 30, 10), parent=p2)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("shield-check", p.accent, 56))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h2 = label(t("ob.p2_title"), "H1")
        h2.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay2.addStretch(1)
        lay2.addWidget(ic)
        lay2.addWidget(h2)
        for key, name in (("ob.p2_a", "memory-stick"), ("ob.p2_b", "hard-drive"), ("ob.p2_c", "cpu"), ("ob.p2_d", "lock")):
            i = QLabel()
            i.setPixmap(icons.pixmap(name, p.accent, 20))
            row = hbox(i, label(t(key), wrap=True), spacing=12)
            row.setStretch(1, 1)
            lay2.addLayout(row)
        lay2.addStretch(1)
        self.stack.addWidget(p2)

        # page 3
        p3 = QWidget()
        ic3 = QLabel()
        ic3.setPixmap(icons.pixmap("keyboard", p.accent, 56))
        ic3.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h3 = label(t("ob.p3_title"), "H1")
        h3.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b3 = label(t("ob.p3_body"), "Muted", wrap=True)
        b3.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.field = ShortcutField(controller.settings["hotkey_rewind"], t("set.hk_rewind"), t("set.hk_clear"))
        self.field.edited.connect(self._hotkey)
        self.hk_status = label("", "Caption")
        self.hk_status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.startup = ToggleSwitch(False, t("set.startup"))
        try3 = label(t("ob.p3_try"), "Caption", wrap=True)
        try3.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay3 = vbox("stretch", ic3, h3, b3, spacing=12, margins=(30, 10, 30, 10), parent=p3)
        lay3.addLayout(hbox("stretch", self.field, "stretch"))
        lay3.addWidget(self.hk_status)
        lay3.addLayout(hbox("stretch", self.startup, label(t("set.startup")), "stretch", spacing=10))
        lay3.addWidget(try3)
        lay3.addStretch(1)
        self.stack.addWidget(p3)

        self.dots = label("", "Caption")
        self.back = button(t("ob.back"), on_click=self._back)
        self.skip = button(t("ob.skip"), name="Ghost", on_click=self._finish)
        self.next = button(t("ob.next"), name="Primary", on_click=self._next)
        vbox(self.stack, hbox(self.skip, "stretch", self.dots, "stretch", self.back, self.next, spacing=10),
             spacing=10, margins=(20, 20, 20, 20), parent=self)
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if i18n.is_rtl() else Qt.LayoutDirection.LeftToRight)
        self._update()

    def _update(self) -> None:
        i = self.stack.currentIndex()
        n = self.stack.count()
        self.dots.setText("  ".join("●" if k == i else "○" for k in range(n)))
        self.back.setVisible(i > 0)
        self.next.setText(t("ob.done") if i == n - 1 else t("ob.next"))
        self.skip.setVisible(i < n - 1)
        if i == n - 1:
            self._hotkey_status()

    def _next(self) -> None:
        if self.stack.currentIndex() == self.stack.count() - 1:
            self._finish()
            return
        self.stack.setCurrentIndex(self.stack.currentIndex() + 1)
        self._update()

    def _back(self) -> None:
        self.stack.setCurrentIndex(max(0, self.stack.currentIndex() - 1))
        self._update()

    def _hotkey(self, text: str) -> None:
        self.c.settings.set("hotkey_rewind", normalise(text) if text else "")
        self._hotkey_status()

    def _hotkey_status(self) -> None:
        err = self.c.hotkey_errors.get("rewind")
        self.hk_status.setObjectName("Error" if err else "Caption")
        self.hk_status.setText(t(f"set.hk.{err}") if err else "")
        self.hk_status.style().unpolish(self.hk_status)
        self.hk_status.style().polish(self.hk_status)

    def _finish(self) -> None:
        if self.startup.isChecked():
            self.c.set_startup(True)
        self.c.settings.set("onboarding_done", True)
        self.accept()
