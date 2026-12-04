"""Settings page. Every control writes through Settings (validated, saved immediately)."""

from __future__ import annotations

import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QMessageBox, QScrollArea, QSizePolicy, QWidget

from .. import i18n
from ..paths import data_dir
from ..settings import LANGUAGES
from ..winsys import autostart, winutil
from . import icons, theme
from .widgets import (Segmented, ShortcutField, Toast, ToggleSwitch, button, card, divider, hbox, label, vbox)

t = i18n.t
MB_PER_MIN = 48000 * 2 * 2 * 60 / 1048576     # 16-bit stereo at 48 kHz


def confirm(parent, text: str, ok_text: str) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle("EchoRewind Pro")
    box.setText(text)
    box.setIcon(QMessageBox.Icon.Warning)
    ok = box.addButton(ok_text, QMessageBox.ButtonRole.DestructiveRole)
    box.addButton(t("dlg.cancel"), QMessageBox.ButtonRole.RejectRole)
    box.exec()
    return box.clickedButton() is ok


class SettingsPage(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.setObjectName("Page")
        self.c = controller
        self.s = controller.settings
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        vbox(scroll, parent=self)
        self.root = vbox(spacing=18, margins=(36, 30, 36, 36), parent=body)
        self.root.addWidget(label(t("set.title"), "H1"))
        self._build_general()
        self._build_listening()
        self._build_shortcuts()
        self._build_replay()
        self._build_transcription()
        self._build_moments()
        reset = button(t("set.reset"), "undo-2", on_click=self._reset)
        self.root.addLayout(hbox(reset, "stretch"))
        self.root.addStretch(1)
        self.toast = Toast(self)
        controller.hotkeyStatusChanged.connect(self._refresh_hotkeys)
        controller.startupStateChanged.connect(self._refresh_startup)
        self._refresh_hotkeys()
        self._refresh_startup(controller.startup_state)

    # ------------------------------------------------------------ helpers
    def _section(self, title: str, icon_name: str, desc: str = ""):
        fr, lay = card(padding=20, spacing=14)
        ic = label()
        ic.setPixmap(icons.pixmap(icon_name, theme.current().accent, 20))
        head = vbox(label(title, "H2"), spacing=2)
        if desc:
            head.addWidget(label(desc, "Caption", wrap=True))
        header = hbox(ic, head, spacing=10)
        header.setStretch(1, 1)
        header.setAlignment(ic, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(header)
        self.root.addWidget(fr)
        return lay

    def _row(self, lay, title: str, desc: str, control: QWidget, status: QWidget | None = None):
        if lay.count() > 1:
            lay.addWidget(divider())
        text = vbox(label(title), spacing=2)
        if desc:
            d = label(desc, "Caption", wrap=True)
            text.addWidget(d)
        if status is not None:
            text.addWidget(status)
        control.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        row = hbox(text, control, spacing=24)
        row.setStretch(0, 1)
        lay.addLayout(row)
        if hasattr(control, "setAccessibleName") and not control.accessibleName():
            control.setAccessibleName(title)

    def _combo(self, items, value, key: str, width: int = 260) -> QComboBox:
        cb = QComboBox()
        for val, text in items:
            cb.addItem(text, val)
        idx = cb.findData(value)
        cb.setCurrentIndex(idx if idx >= 0 else 0)
        cb.setMinimumWidth(width)
        cb.currentIndexChanged.connect(lambda _i, c=cb, k=key: self.s.set(k, c.currentData()))
        return cb

    def _switch(self, key: str, title: str) -> ToggleSwitch:
        sw = ToggleSwitch(self.s[key], title)
        sw.toggled.connect(lambda on, k=key: self.s.set(k, bool(on)))
        return sw

    # ------------------------------------------------------------ sections
    def _build_general(self) -> None:
        lay = self._section(t("set.general"), "settings")
        self._row(lay, t("set.language"), "", self._combo(
            [("system", t("set.language_system")), ("en", "English"), ("ar", "العربية")], self.s["ui_language"], "ui_language", 220))
        self._row(lay, t("set.theme"), "", self._combo(
            [("system", t("set.theme_system")), ("light", t("set.theme_light")), ("dark", t("set.theme_dark"))],
            self.s["theme"], "theme", 220))
        self.startup = ToggleSwitch(False, t("set.startup"))
        self.startup.toggled.connect(self._on_startup_toggled)
        self.startup_status = label("", "Caption", wrap=True)
        self._row(lay, t("set.startup"), t("set.startup_desc"), self.startup, self.startup_status)
        self._row(lay, t("set.close_to_tray"), t("set.close_to_tray_desc"), self._switch("close_to_tray", t("set.close_to_tray")))

    def _build_listening(self) -> None:
        lay = self._section(t("set.listening"), "headphones")
        self.device = QComboBox()
        self.device.setMinimumWidth(300)
        self.device.currentIndexChanged.connect(self._on_device)
        refresh = button("", "refresh-cw", "Ghost", t("set.device_refresh"), self._load_devices)
        refresh.setAccessibleName(t("set.device_refresh"))
        dev_box = QWidget()
        hbox(self.device, refresh, spacing=6, parent=dev_box)
        self._row(lay, t("set.device"), t("set.device_desc"), dev_box)
        self._load_devices()
        mem_items = [(m, t("set.minutes", n=m)) for m in (1, 2, 3, 5, 10)]
        self.mem_desc = label("", "Caption", wrap=True)
        mem = self._combo(mem_items, self.s["buffer_minutes"], "buffer_minutes", 140)
        mem.currentIndexChanged.connect(lambda *_: self._update_mem_desc())
        self._row(lay, t("set.memory"), "", mem, self.mem_desc)
        self._update_mem_desc()
        self._row(lay, t("set.capture_on_start"), "", self._switch("capture_on_start", t("set.capture_on_start")))
        self._row(lay, t("set.clear_on_lock"), t("set.clear_on_lock_desc"), self._switch("clear_on_lock", t("set.clear_on_lock")))
        self._row(lay, t("set.clear_now"), "", button(t("set.clear_now"), "eraser", on_click=self._clear_now))

    def _build_shortcuts(self) -> None:
        lay = self._section(t("set.shortcuts"), "keyboard", t("set.shortcuts_desc"))
        self.hk_fields: dict[str, ShortcutField] = {}
        self.hk_status: dict[str, object] = {}
        for action, key in (("rewind", "set.hk_rewind"), ("replay", "set.hk_replay"),
                            ("transcribe", "set.hk_transcribe"), ("pause", "set.hk_pause")):
            field = ShortcutField(self.s[f"hotkey_{action}"], t(key), t("set.hk_clear"))
            field.edited.connect(lambda text, a=action: self._on_hotkey(a, text))
            status = label("", "Caption")
            self.hk_fields[action] = field
            self.hk_status[action] = status
            self._row(lay, t(key), "", field, status)

    def _build_replay(self) -> None:
        lay = self._section(t("set.replay"), "rotate-ccw")
        self._row(lay, t("set.default_length"), t("set.default_length_desc"), self._combo(
            [(n, i18n.seconds_label(n)) for n in (10, 15, 30, 60, 120)], self.s["default_rewind_seconds"],
            "default_rewind_seconds", 140))
        speed = Segmented([(0.75, "0.75×"), (1.0, "1×"), (1.25, "1.25×"), (1.5, "1.5×")], self.s["replay_speed"])
        speed.changed.connect(lambda v: self.s.set("replay_speed", float(v)))
        self._row(lay, t("set.default_speed"), "", speed)
        self._row(lay, t("set.clarity_default"), t("rw.clarity_tip"), self._switch("clarity_boost", t("set.clarity_default")))

    def _build_transcription(self) -> None:
        lay = self._section(t("set.transcription"), "captions", t("home.engine_body"))
        self._row(lay, t("set.tr_language"), "", self._combo(
            [(c, i18n.language_name(c)) for c in LANGUAGES], self.s["transcription_language"], "transcription_language", 220))
        avail = self.c.engine.available_qualities()
        q = Segmented([("fast", t("set.q_fast")), ("accurate", t("set.q_accurate"))], self.s["transcription_quality"])
        q.changed.connect(self._on_quality)
        for b, val in zip(q.buttons(), ("fast", "accurate")):
            b.setEnabled(val in avail)
        self.q_desc = label("", "Caption", wrap=True)
        self._row(lay, t("set.tr_quality"), "", q, self.q_desc)
        self.translate_sw = self._switch("translate_to_english", t("set.translate_default"))
        self._row(lay, t("set.translate_default"), t("rw.translate_tip"), self.translate_sw)
        self._row(lay, t("set.keep_loaded"), t("set.keep_loaded_desc"), self._switch("keep_engine_loaded", t("set.keep_loaded")))
        self._update_quality_desc()

    def _build_moments(self) -> None:
        lay = self._section(t("set.moments"), "bookmark")
        self._row(lay, t("set.save_audio_default"), t("rw.include_audio_tip"),
                  self._switch("save_audio_with_moments", t("set.save_audio_default")))
        path = label(str(data_dir()), "Mono", selectable=True)
        path.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._row(lay, t("set.data_folder"), "", button(t("set.open_folder"), "folder-open",
                                                       on_click=lambda: winutil.open_folder(data_dir())), path)
        self._row(lay, t("set.backup_now"), t("set.backup_desc"), button(t("set.backup_now"), "save", on_click=self._backup))
        self._row(lay, t("set.delete_all"), "", button(t("set.delete_all"), "trash-2", "Danger", on_click=self._delete_all,
                                                     icon_color=theme.current().danger))

    # ------------------------------------------------------------ behaviour
    def _load_devices(self) -> None:
        self.device.blockSignals(True)
        self.device.clear()
        self.device.addItem(t("set.device_default"), "")
        try:
            names = [d.name for d in self.c.capture.list_devices()]
        except Exception:
            names = []
        current = self.s["capture_device"]
        for n in names:
            self.device.addItem(n, n)
        if current and current not in names:
            self.device.addItem(current, current)       # keep the saved choice visible even if unplugged
        idx = self.device.findData(current)
        self.device.setCurrentIndex(idx if idx >= 0 else 0)
        self.device.blockSignals(False)

    def _on_device(self, _i: int) -> None:
        self.s.set("capture_device", self.device.currentData() or "")

    def _update_mem_desc(self) -> None:
        mb = self.s["buffer_minutes"] * MB_PER_MIN
        self.mem_desc.setText(t("set.memory_desc", mb=f"{mb:.0f}"))

    def _clear_now(self) -> None:
        self.c.clear_memory()
        self.toast.show_message(t("ov.cleared"), "ok")

    def _on_hotkey(self, action: str, text: str) -> None:
        from ..winsys.hotkeys import normalise
        self.s.set(f"hotkey_{action}", normalise(text) if text else "")
        self._refresh_hotkeys()

    def _refresh_hotkeys(self) -> None:
        for action, status in self.hk_status.items():
            field = self.hk_fields[action]
            text = self.s[f"hotkey_{action}"]
            field.set_text(text)
            err = self.c.hotkey_errors.get(action)
            if err:
                status.setObjectName("Error")
                status.setText(t(f"set.hk.{err}"))
            elif not text:
                status.setObjectName("Caption")
                status.setText(t("set.hk_none"))
            else:
                status.setObjectName("Ok")
                status.setText(t("set.hk_ok") if self.c.hotkeys.supported else "")
            status.style().unpolish(status)
            status.style().polish(status)

    def _on_startup_toggled(self, on: bool) -> None:
        self.startup.setEnabled(False)
        self.c.set_startup(on)

    def _refresh_startup(self, state: str) -> None:
        self.startup.blockSignals(True)
        self.startup.setChecked(state == autostart.ENABLED)
        self.startup.blockSignals(False)
        msgs = {autostart.DISABLED_BY_USER: t("set.startup_user_off"),
                autostart.DISABLED_BY_POLICY: t("set.startup_policy"),
                autostart.UNAVAILABLE: t("set.startup_unavailable")}
        self.startup_status.setText(msgs.get(state, ""))
        self.startup_status.setVisible(state in msgs)
        self.startup.setEnabled(state in (autostart.ENABLED, autostart.DISABLED))

    def _on_quality(self, value) -> None:
        self.s.set("transcription_quality", value)
        self._update_quality_desc()

    def _update_quality_desc(self) -> None:
        q = self.s["transcription_quality"]
        self.q_desc.setText(t("set.q_fast_desc") if q == "fast" else t("set.q_accurate_desc"))
        accurate = q == "accurate"
        self.translate_sw.setEnabled(accurate)

    def _backup(self) -> None:
        def work():
            try:
                path = self.c.store.backup_now() if self.c.store.count() else None
            except Exception:
                self.c.post_notice(t("set.backup_failed"), "error")
                return
            msg = t("set.backup_done") if path else t("set.backup_none")
            self.c.post_notice(msg, "ok" if path else "info")
        threading.Thread(target=work, daemon=True).start()

    def _delete_all(self) -> None:
        n = self.c.store.count()
        if n == 0:
            self.toast.show_message(t("set.backup_none"), "info")
            return
        if confirm(self, t("set.delete_all_confirm", count=n), t("dlg.delete")):
            self.c.store.delete_all()
            self.c.momentsChanged.emit()
            self.toast.show_message(t("set.deleted_all"), "ok")

    def _reset(self) -> None:
        if confirm(self, t("set.reset_confirm"), t("dlg.yes")):
            keep = {k: self.s[k] for k in ("onboarding_done", "tray_hint_shown", "window_geometry", "start_with_windows")}
            self.s.reset()
            for k, v in keep.items():
                self.s.set(k, v)
            self.c.notice.emit(t("set.reset_done"), "ok")
