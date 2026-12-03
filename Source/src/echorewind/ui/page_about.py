"""Help & about: how it works, shortcuts, privacy, support, diagnostics, licences."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QFrame, QLabel, QScrollArea, QTextBrowser, QWidget

from .. import PRIVACY_URL, SUPPORT_EMAIL, __version__, i18n
from ..diagnostics import diagnostic_report
from ..paths import logs_dir, resources_dir
from ..winsys import winutil
from . import icons
from .widgets import Toast, button, card, hbox, kbd, label, vbox

t = i18n.t


def _text_dialog(parent, title: str, text: str, html: bool = False) -> None:
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.resize(760, 620)
    view = QTextBrowser()
    view.setOpenExternalLinks(False)
    view.setOpenLinks(False)
    if html:
        view.setHtml(text)
    else:
        view.setPlainText(text)
    close = button(t("dlg.close"), on_click=dlg.accept)
    vbox(view, hbox("stretch", close), spacing=12, margins=(16, 16, 16, 16), parent=dlg)
    dlg.exec()


class AboutPage(QWidget):
    def __init__(self, controller, show_tour):
        super().__init__()
        self.setObjectName("Page")
        self.c = controller
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        vbox(scroll, parent=self)
        root = vbox(spacing=18, margins=(36, 30, 36, 36), parent=body)

        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(72))
        root.addLayout(hbox(logo, vbox(label("EchoRewind Pro", "H1"), label(t("ab.version", version=__version__), "Muted"),
                                       label(t("app.tagline"), "Caption"), spacing=2), "stretch", spacing=18))

        how, hl = card(padding=20, spacing=12)
        hl.addWidget(label(t("ab.how"), "H2"))
        self.how2 = label("", wrap=True)
        for n, w in ((1, label(t("ab.how1"), wrap=True)), (2, self.how2), (3, label(t("ab.how3"), wrap=True))):
            num = QLabel(str(n))
            num.setObjectName("PillAccent")
            num.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num.setFixedSize(26, 22)
            row = hbox(num, w, spacing=12)
            row.setAlignment(num, Qt.AlignmentFlag.AlignTop)
            row.setStretch(1, 1)
            hl.addLayout(row)
        root.addWidget(how)

        keys, kl = card(padding=20, spacing=10)
        kl.addWidget(label(t("ab.shortcuts"), "H2"))
        self.key_rows = vbox(spacing=8)
        kl.addLayout(self.key_rows)
        kl.addWidget(label(t("ab.panel_keys"), "Caption", wrap=True))
        root.addWidget(keys)

        priv, pl = card(padding=20, spacing=10)
        pl.addWidget(label(t("ab.privacy"), "H2"))
        pl.addWidget(label(t("ab.privacy_body"), "Muted", wrap=True))
        pl.addLayout(hbox(button(t("ab.privacy_policy"), "shield-check", on_click=self._policy), "stretch"))
        root.addWidget(priv)

        sup, sl = card(padding=20, spacing=10)
        sl.addWidget(label(t("ab.support"), "H2"))
        sl.addWidget(label(t("ab.support_body"), "Muted", wrap=True))
        email = label(SUPPORT_EMAIL, "Link", selectable=True)
        email.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        sl.addWidget(email)
        sl.addLayout(hbox(button(t("ab.copy_email"), "mail", on_click=self._copy_email),
                          button(t("ab.copy_diag"), "bug", on_click=self._copy_diag),
                          button(t("ab.open_logs"), "folder-open", on_click=lambda: winutil.open_folder(logs_dir())),
                          "stretch", spacing=8))
        root.addWidget(sup)

        root.addLayout(hbox(button(t("ab.licenses"), "scroll-text", on_click=self._licenses),
                            button(t("ab.tour"), "sparkles", on_click=show_tour), "stretch", spacing=8))
        root.addStretch(1)
        self.toast = Toast(self)
        controller.hotkeyStatusChanged.connect(self._refresh_keys)
        self._refresh_keys()

    def _refresh_keys(self) -> None:
        while self.key_rows.count():
            item = self.key_rows.takeAt(0)
            lay = item.layout()
            if lay is not None:
                while lay.count():
                    w = lay.takeAt(0).widget()
                    if w is not None:
                        w.deleteLater()
        for action, key in (("rewind", "set.hk_rewind"), ("replay", "set.hk_replay"),
                            ("transcribe", "set.hk_transcribe"), ("pause", "set.hk_pause")):
            txt = self.c.hotkey_text(action)
            self.key_rows.addLayout(hbox(label(t(key)), "stretch", kbd(txt) if txt else label(t("set.hk_none"), "Caption")))
        hk = self.c.hotkey_text("rewind") or t("home.rewind")
        self.how2.setText(t("ab.how2", hotkey=hk))

    def _policy(self) -> None:
        name = "privacy-ar.md" if i18n.is_rtl() else "privacy-en.md"
        path = resources_dir() / "licenses" / name
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            text = t("ab.privacy_body")
        text += f"\n\n{PRIVACY_URL}\n"
        _text_dialog(self, t("ab.privacy_policy"), text)

    def _licenses(self) -> None:
        try:
            text = (resources_dir() / "licenses" / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
        except OSError:
            text = "Third-party notices file missing."
        _text_dialog(self, t("ab.licenses"), text)

    def _copy_email(self) -> None:
        QGuiApplication.clipboard().setText(SUPPORT_EMAIL)
        self.toast.show_message(t("rw.copied"), "ok", ms=1500)

    def _copy_diag(self) -> None:
        QGuiApplication.clipboard().setText(diagnostic_report(self.c))
        self.toast.show_message(t("ab.diag_copied"), "ok")
