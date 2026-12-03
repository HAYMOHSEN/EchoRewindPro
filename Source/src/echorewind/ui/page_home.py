"""Home page: live sound, the big Rewind button and the privacy/engine status."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QListWidget, QListWidgetItem, QScrollArea, QSizePolicy, QWidget

from .. import i18n
from ..core.capture import CaptureState
from ..core.textclean import format_timestamp
from . import icons, theme
from .waveform import LiveWaveform
from .widgets import Dot, ElidedLabel, button, card, hbox, kbd, label, vbox

t = i18n.t


class HomePage(QWidget):
    def __init__(self, controller, open_moment):
        super().__init__()
        self.setObjectName("Page")
        self.c = controller
        self._open_moment = open_moment
        p = theme.current()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        scroll.setWidget(body)
        vbox(scroll, parent=self)
        root = vbox(spacing=18, margins=(36, 30, 36, 30), parent=body)

        self.subtitle = label("", "Muted", wrap=True)
        root.addLayout(vbox(label(t("home.title"), "H1"), self.subtitle, spacing=6))

        # ---- live card
        live, lay = card(padding=20, spacing=14)
        self.dot = Dot(p.success, 10, pulse=True)
        self.state = label("", "H3")
        self.device = ElidedLabel("", "Caption")
        self.pause_btn = button("", None, "Ghost", on_click=lambda: self.c.toggle_pause())
        head = hbox(self.dot, vbox(self.state, self.device, spacing=0), self.pause_btn, spacing=10)
        head.setStretch(1, 1)
        lay.addLayout(head)
        self.wave = LiveWaveform(60)
        self.wave.setMinimumHeight(110)
        lay.addWidget(self.wave)
        self.stat_mem = label("—", "Stat")
        self.stat_ram = label("—", "Stat")
        self.stat_disk = label(t("home.nothing"), "Stat")
        stats = hbox(spacing=28)
        for title, value in ((t("home.in_memory"), self.stat_mem), (t("home.memory_use"), self.stat_ram),
                             (t("home.on_disk"), self.stat_disk)):
            stats.addLayout(vbox(label(title, "Caption"), value, spacing=2))
        stats.addStretch(1)
        lay.addLayout(stats)
        self.unavailable = label(t("status.unavailable_detail"), "Error", wrap=True)
        self.unavailable.hide()
        lay.addWidget(self.unavailable)
        root.addWidget(live)

        # ---- actions
        self.rewind_btn = button(t("home.rewind"), "rewind", "Hero", on_click=lambda: self.c.open_rewind())
        self.rewind_btn.setMinimumWidth(200)
        self.rewind_key = kbd("")
        self.replay_btn = button("", "rotate-ccw", on_click=lambda: self.c.toggle_instant_replay())
        self.replay_key = kbd("")
        self.read_btn = button("", "captions", on_click=lambda: self.c.open_rewind(auto_transcribe=True))
        self.read_key = kbd("")
        acts = hbox(spacing=14)
        for btn, key in ((self.rewind_btn, self.rewind_key), (self.replay_btn, self.replay_key), (self.read_btn, self.read_key)):
            btn.setMinimumHeight(52)
            acts.addLayout(vbox(btn, key, spacing=6))
            vbox_last = acts.itemAt(acts.count() - 1).layout()
            vbox_last.setAlignment(key, Qt.AlignmentFlag.AlignHCenter)
        acts.addStretch(1)
        root.addLayout(acts)

        # ---- tiles
        tiles = hbox(spacing=14)
        privacy, pl = card("Card", padding=16, spacing=6)
        pl.addLayout(hbox(self._icon("shield-check", p.accent), label(t("home.privacy_title"), "H3"), "stretch"))
        pl.addWidget(label(t("home.privacy_body"), "Muted", wrap=True))
        pl.addStretch(1)
        engine, el = card("Card", padding=16, spacing=6)
        el.addLayout(hbox(self._icon("cpu", p.accent), label(t("home.engine_title"), "H3"), "stretch"))
        self.engine_state = label("", "Muted", wrap=True)
        el.addWidget(self.engine_state)
        el.addWidget(label(t("home.engine_body"), "Caption", wrap=True))
        el.addStretch(1)
        moments, ml = card("Card", padding=16, spacing=6)
        ml.addLayout(hbox(self._icon("bookmark", p.amber), label(t("home.moments_title"), "H3"), "stretch"))
        self.moments_count = label("", "Stat")
        ml.addWidget(self.moments_count)
        ml.addStretch(1)
        for w in (privacy, engine, moments):
            w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            tiles.addWidget(w, 1)
        root.addLayout(tiles)

        # ---- recent
        root.addWidget(label(t("home.recent"), "H3"))
        self.recent = QListWidget()
        self.recent.setObjectName("Recent")
        self.recent.setFixedHeight(3 * 58 + 8)
        self.recent.itemActivated.connect(self._open)
        self.recent.itemClicked.connect(self._open)
        self.recent.setAccessibleName(t("home.recent"))
        self.recent_empty = label(t("home.recent_empty"), "Caption", wrap=True)
        root.addWidget(self.recent)
        root.addWidget(self.recent_empty)
        root.addStretch(1)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        controller.captureStatusChanged.connect(self._on_capture)
        controller.engineStateChanged.connect(self.refresh_engine)
        controller.momentsChanged.connect(self.refresh_moments)
        controller.hotkeyStatusChanged.connect(self.refresh_labels)
        controller.settingChanged.connect(self._on_setting)
        self.refresh_labels()
        self.refresh_status()
        self.refresh_engine()
        self.refresh_moments()

    def _icon(self, name: str, color: str) -> QLabel:
        lb = QLabel()
        lb.setPixmap(icons.pixmap(name, color, 20))
        return lb

    # ------------------------------------------------------------ refresh
    def showEvent(self, ev):
        super().showEvent(ev)
        self._timer.start(100)
        self._tick()

    def hideEvent(self, ev):
        super().hideEvent(ev)
        self._timer.stop()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        ring = self.c.ring
        self.wave.set_peaks(ring.recent_peaks(60))
        self.stat_mem.setText(f"{format_timestamp(ring.buffered_seconds)} / {format_timestamp(ring.capacity_seconds)}")
        self.stat_ram.setText(t("unit.mb", n=f"{ring.ram_bytes / 1048576:.0f}"))

    def refresh_labels(self) -> None:
        secs = self.c.default_seconds()
        hk = self.c.hotkey_text("rewind")
        minutes = i18n.minutes_phrase(self.c.settings["buffer_minutes"])
        self.subtitle.setText(t("home.subtitle", minutes=minutes, hotkey=hk) if hk else
                              t("home.subtitle_nohotkey", minutes=minutes))
        self.replay_btn.setText(t("home.replay", seconds=i18n.seconds_label(secs)))
        self.read_btn.setText(t("home.transcribe", seconds=i18n.seconds_label(secs)))
        for key_label, action in ((self.rewind_key, "rewind"), (self.replay_key, "replay"), (self.read_key, "transcribe")):
            txt = self.c.hotkey_text(action)
            key_label.setText(txt)
            key_label.setVisible(bool(txt))

    def _on_capture(self, _status) -> None:
        self.refresh_status()

    def refresh_status(self) -> None:
        p = theme.current()
        st = self.c.capture_status
        color = {CaptureState.LISTENING: p.success, CaptureState.PAUSED: p.text3,
                 CaptureState.UNAVAILABLE: p.danger}.get(st.state, p.warning)
        self.dot.set_color(color)
        self.dot.set_pulse(st.state is CaptureState.LISTENING)
        self.state.setText(self.c.state_text())
        dev = st.device or ""
        if dev and not self.c.settings["capture_device"]:
            dev = f"{dev} · {t('status.device_default')}"
        self.device.setText(dev)
        paused = st.state is CaptureState.PAUSED
        self.pause_btn.setText(t("status.resume") if paused else t("status.pause"))
        self.pause_btn.setIcon(icons.icon("circle-play" if paused else "circle-pause", p.text, 18))
        self.unavailable.setVisible(st.state is CaptureState.UNAVAILABLE)

    def refresh_engine(self) -> None:
        q = self.c.settings["transcription_quality"]
        qname = t("set.q_fast") if q == "fast" else t("set.q_accurate")
        if q not in self.c.engine.available_qualities():
            self.engine_state.setText(t("home.engine_missing"))
        elif self.c.engine.busy:
            self.engine_state.setText(t("home.engine_busy", quality=qname))
        elif self.c.engine.loaded_quality == q:
            self.engine_state.setText(t("home.engine_ready", quality=qname))
        else:
            self.engine_state.setText(t("home.engine_sleeping", quality=qname))

    def refresh_moments(self) -> None:
        items = self.c.store.find(limit=3)
        self.moments_count.setText(t("home.moments_count", count=self.c.store.count()))
        self.recent.clear()
        for m in items:
            when = i18n.fmt_datetime(m.created_local)
            snippet = (m.transcript or "").replace("\n", " ")
            snippet = snippet[:110] + ("…" if len(snippet) > 110 else "")
            item = QListWidgetItem(f"{m.title}  ·  {when}\n{snippet}")
            item.setData(Qt.ItemDataRole.UserRole, m.id)
            item.setIcon(icons.icon("file-audio" if m.has_audio else "file-text", theme.current().text2, 20))
            self.recent.addItem(item)
        has = bool(items)
        self.recent.setVisible(has)
        self.recent_empty.setVisible(not has)
        if has:
            self.recent.setFixedHeight(len(items) * 58 + 8)

    def _open(self, item: QListWidgetItem) -> None:
        self._open_moment(item.data(Qt.ItemDataRole.UserRole))

    def _on_setting(self, key: str, value) -> None:
        if key in ("default_rewind_seconds", "buffer_minutes") or key.startswith("hotkey_"):
            self.refresh_labels()
        if key == "transcription_quality":
            self.refresh_engine()
        if key == "capture_device":
            self.refresh_status()
