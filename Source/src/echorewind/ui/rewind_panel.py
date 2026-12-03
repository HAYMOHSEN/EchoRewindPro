"""The Rewind panel: a floating window opened by the shortcut from any app."""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QPoint, QSize, Qt, QTimer
from PySide6.QtGui import QCursor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QLabel, QListWidget, QListWidgetItem,
                               QMenu, QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget)

from .. import i18n
from ..core import exporters
from ..core.clip import Clip
from ..core.playback import PlayerState
from ..core.textclean import format_timestamp, is_rtl_text
from ..core.transcriber import Transcript
from ..settings import LANGUAGES
from . import icons, theme
from .waveform import ClipWaveform
from .widgets import (Segmented, Toast, button, card, divider, hbox, icon_button, label, shadow, vbox)

log = logging.getLogger(__name__)
t = i18n.t

RANGES = [(10, None), (15, None), (30, None), (60, None), (120, None), (None, "rw.all")]


class SegmentRow(QWidget):
    def __init__(self, start: float, text: str):
        super().__init__()
        stamp = QLabel(format_timestamp(start))
        stamp.setObjectName("PillAccent")
        stamp.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        stamp.setAlignment(Qt.AlignmentFlag.AlignCenter)
        stamp.setFixedWidth(52)
        body = QLabel(text)
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        rtl = is_rtl_text(text)
        body.setLayoutDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        body.setAlignment((Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft)
                          | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignTop)
        lay = hbox(stamp, body, spacing=12, margins=(8, 6, 8, 6), parent=self)
        lay.setAlignment(stamp, Qt.AlignmentFlag.AlignTop)
        self.setAccessibleName(f"{format_timestamp(start)} {text}")


class RewindPanel(QWidget):
    def __init__(self, controller):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.c = controller
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setWindowTitle("EchoRewind Pro — " + t("rw.title"))
        self.setWindowIcon(icons.app_icon())
        self.clip: Optional[Clip] = None
        self.transcript: Optional[Transcript] = None
        self._tr_offset = 0.0
        self._job = None
        self._dirty = False
        self._play_timer = QTimer(self)
        self._play_timer.timeout.connect(self._update_playhead)
        self._build()
        controller.playerStateChanged.connect(self._on_player_state)
        controller.settingChanged.connect(self._on_setting)
        for seq, fn in ((Qt.Key.Key_Escape, self.close_panel), (Qt.Key.Key_Space, self.toggle_play)):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WindowShortcut)
            sc.activated.connect(fn)
        copy = QShortcut(QKeySequence.StandardKey.Copy, self)
        copy.activated.connect(self._copy_if_no_selection)

    # ================================================================ build
    def _build(self) -> None:
        if self.layout() is not None:
            QWidget().setLayout(self.layout())          # discard the old layout and its widgets
        s = self.c.settings
        p = theme.current()
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft if i18n.is_rtl() else Qt.LayoutDirection.LeftToRight)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 18, 22, 26)
        self.frame, lay = card("Hud", padding=20, spacing=14)
        shadow(self.frame, 48, 12)
        outer.addWidget(self.frame)

        # header
        logo = QLabel()
        logo.setPixmap(icons.logo_pixmap(30, small=True))
        self.title = label(t("rw.title"), "H2")
        self.caption = label("", "Caption")
        self.header = QWidget()
        self.header.setCursor(Qt.CursorShape.SizeAllCursor)
        hbox(logo, vbox(self.title, self.caption, spacing=0), "stretch",
             icon_button("refresh-cw", t("rw.refresh"), self.refresh_now),
             icon_button("x", t("rw.close"), self.close_panel), spacing=12, parent=self.header)
        self.header.mousePressEvent = self._start_move
        lay.addWidget(self.header)

        # waveform
        self.wave = ClipWaveform()
        self.wave.selectionChanged.connect(self._on_selection)
        self.wave.seekRequested.connect(self._on_seek)
        lay.addWidget(self.wave)

        # ranges
        opts = [(secs if secs else "all", i18n.seconds_label(secs) if secs else t(key)) for secs, key in RANGES]
        self.ranges = Segmented(opts, None, name="Chip")
        self.ranges.changed.connect(self._on_range)
        self.sel_label = label("", "Muted")
        lay.addLayout(hbox(self.ranges, "stretch", self.sel_label))

        # transport
        self.play_btn = QPushButton()
        self.play_btn.setObjectName("Round")
        self.play_btn.setIconSize(QSize(20, 20))
        self.play_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.play_btn.clicked.connect(self.toggle_play)
        self.stop_btn = icon_button("square", t("rw.stop"), self.stop_play, 16)
        self.speed = Segmented([(0.75, "0.75×"), (1.0, "1×"), (1.25, "1.25×"), (1.5, "1.5×")], s["replay_speed"])
        self.speed.setAccessibleName(t("rw.speed"))
        self.speed.changed.connect(self._on_speed)
        self.clarity = QCheckBox(t("rw.clarity"))
        self.clarity.setChecked(s["clarity_boost"])
        self.clarity.setToolTip(t("rw.clarity_tip"))
        self.export_btn = QToolButton()
        self.export_btn.setText(t("rw.export"))
        self.export_btn.setIcon(icons.icon("download", p.text, 16))
        self.export_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.export_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.export_btn)
        menu.addAction(icons.icon("file-audio", p.text, 16), t("rw.export_wav"), self.export_wav)
        self.act_txt = menu.addAction(icons.icon("file-text", p.text, 16), t("rw.export_txt"), lambda: self.export_text("txt"))
        self.act_srt = menu.addAction(icons.icon("captions", p.text, 16), t("rw.export_srt"), lambda: self.export_text("srt"))
        self.export_btn.setMenu(menu)
        lay.addLayout(hbox(self.play_btn, self.stop_btn, 10, label(t("rw.speed"), "Muted"), self.speed, 10,
                           self.clarity, "stretch", self.export_btn, spacing=8))
        self._set_play_icon(False)

        lay.addWidget(divider())

        # transcript header
        self.lang = QComboBox()
        for code in LANGUAGES:
            self.lang.addItem(i18n.language_name(code), code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(s["transcription_language"])))
        self.lang.setAccessibleName(t("set.tr_language"))
        self.quality = Segmented([("fast", t("set.q_fast")), ("accurate", t("set.q_accurate"))], s["transcription_quality"])
        self.quality.setAccessibleName(t("set.tr_quality"))
        self.quality.changed.connect(self._on_quality)
        self.translate = QCheckBox(t("rw.translate"))
        self.translate.setChecked(s["translate_to_english"])
        self.translate.setToolTip(t("rw.translate_tip"))
        self.tr_btn = button(t("rw.transcribe"), "captions", "Primary", on_click=self.transcribe)
        self.cancel_btn = button(t("rw.cancel"), "x", on_click=self.cancel_transcription)
        self.cancel_btn.hide()
        lay.addLayout(hbox(label(t("rw.transcript"), "H3"), "stretch", self.lang, self.quality, self.translate,
                           self.cancel_btn, self.tr_btn, spacing=10))
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.stage = label("", "Caption")
        self.progress_row = QWidget()
        hbox(self.progress, self.stage, spacing=10, parent=self.progress_row)
        self.progress_row.hide()
        lay.addWidget(self.progress_row)

        # transcript body
        self.placeholder = label(t("rw.placeholder"), "Muted", wrap=True)
        self.placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.placeholder.setMinimumHeight(120)
        self.segments = QListWidget()
        self.segments.setMinimumHeight(150)
        self.segments.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.segments.itemActivated.connect(self._on_segment)
        self.segments.itemClicked.connect(self._on_segment)
        self.segments.setAccessibleName(t("rw.transcript"))
        self.segments.hide()
        self.meta = label("", "Caption")
        self.warn = label("", "Caption", wrap=True)
        lay.addWidget(self.placeholder, 1)
        lay.addWidget(self.segments, 1)
        lay.addLayout(hbox(self.meta, "stretch", self.warn))

        # footer
        self.replay_note = QFrame()
        self.replay_note.setObjectName("Notice")
        note_icon = QLabel()
        note_icon.setPixmap(icons.pixmap("info", p.amber, 16))
        hbox(note_icon, label(t("rw.replay_note"), "Caption", wrap=True), spacing=8, margins=(10, 6, 10, 6),
             parent=self.replay_note)
        self.replay_note.hide()
        self.include_audio = QCheckBox(t("rw.include_audio"))
        self.include_audio.setChecked(s["save_audio_with_moments"])
        self.include_audio.setToolTip(t("rw.include_audio_tip"))
        self.copy_btn = button(t("rw.copy"), "copy", on_click=self.copy_text)
        self.save_btn = button(t("rw.save"), "bookmark-plus", "Primary", on_click=self.save_moment)
        lay.addWidget(self.replay_note)
        lay.addLayout(hbox(self.include_audio, "stretch", self.copy_btn, self.save_btn, spacing=10))

        self.toast = Toast(self.frame)
        self._sync_translate()
        self.resize(940, 700)
        self._dirty = False

    # ================================================================ open / close
    def open_snapshot(self, clip: Clip, auto_transcribe: bool = False) -> None:
        if self._dirty:
            self._build()
        if self._job is not None:
            self.cancel_transcription()
        self.c.player.stop()
        self.clip = clip
        self._clear_transcript()
        self.wave.set_clip(clip)
        secs = self.c.default_seconds()
        self.wave.select_last(secs)
        self.speed.set_value(self.c.settings["replay_speed"])
        self.clarity.setChecked(self.c.settings["clarity_boost"])
        self._update_caption()
        self._place_on_screen()
        self.show()
        self.raise_()
        self.activateWindow()
        self.wave.setFocus()
        if auto_transcribe and not clip.is_empty:
            QTimer.singleShot(50, self.transcribe)

    def refresh_now(self) -> None:
        a, b = self.wave.selection()
        old_len = self.clip.duration if self.clip else 0.0
        keep_tail = old_len - b < 0.5
        length = b - a
        self.c.player.stop()
        self.clip = self.c.ring.snapshot()
        self.wave.set_clip(self.clip)
        if keep_tail:
            self.wave.select_last(length or self.c.default_seconds())
        self._update_caption()

    def on_memory_cleared(self) -> None:
        """Privacy: the panel's copy of the audio is dropped too."""
        if self._job is not None:
            self.cancel_transcription()
        self.clip = None
        self._clear_transcript()
        self.hide()

    def close_panel(self) -> None:
        if self._job is not None:
            self.cancel_transcription()
        self.c.player.stop()
        self.hide()
        self.clip = None             # release the audio copy

    def closeEvent(self, ev):
        self.close_panel()
        ev.ignore()

    def _place_on_screen(self) -> None:
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        w = min(980, geo.width() - 40)
        h = min(740, geo.height() - 40)
        self.resize(w, h)
        self.move(QPoint(geo.center().x() - w // 2, geo.center().y() - h // 2))

    def _start_move(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton and self.windowHandle() is not None:
            self.windowHandle().startSystemMove()

    def _update_caption(self) -> None:
        if not self.clip:
            return
        when = datetime.fromtimestamp(self.clip.captured_at).strftime("%H:%M:%S")
        self.caption.setText(t("rw.captured", time=when, length=format_timestamp(self.clip.duration)))
        empty = self.clip.is_empty
        for w in (self.play_btn, self.tr_btn, self.save_btn, self.export_btn, self.ranges):
            w.setEnabled(not empty)

    # ================================================================ selection & playback
    def _on_range(self, value) -> None:
        if value == "all":
            self.wave.select_last(None)
        else:
            self.wave.select_last(float(value))

    def _on_selection(self, a: float, b: float) -> None:
        self.sel_label.setText(t("rw.selected", length=format_timestamp(b - a)))
        d = self.wave.duration
        match = None
        if d - b < 0.05:
            for secs, _ in RANGES:
                if secs and secs < d - 0.05 and abs((b - a) - secs) < 0.05:
                    match = secs
            if match is None and a < 0.05:
                match = "all"
        self.ranges.set_value(match if match is not None else "__none__")
        self.replay_note.setVisible(bool(self.clip and self.clip.overlaps_replay(a, b)))

    def _set_play_icon(self, playing: bool) -> None:
        p = theme.current()
        self.play_btn.setIcon(icons.icon("pause" if playing else "play", p.accent_text, 20))
        tip = t("rw.pause") if playing else t("rw.play")
        self.play_btn.setToolTip(tip)
        self.play_btn.setAccessibleName(tip)

    def toggle_play(self) -> None:
        if not self.isVisible() or not self.clip or self.clip.is_empty:
            return
        st = self.c.player.state
        if st in (PlayerState.PLAYING, PlayerState.PAUSED):
            self.c.player.toggle_pause()
            return
        a, b = self.wave.selection()
        if b - a < 0.1:
            a, b = 0.0, self.clip.duration
        self._play(a, b)

    def _play(self, a: float, b: float) -> None:
        self.c.player.play(self.clip, start=a, end=b, speed=float(self.speed.value() or 1.0),
                           clarity=self.clarity.isChecked())

    def stop_play(self) -> None:
        self.c.player.stop()

    def _on_seek(self, t_: float) -> None:
        if self.c.player.state in (PlayerState.PLAYING, PlayerState.PAUSED) and self.c.player.seek(t_):
            return
        if self.clip:
            a, b = self.wave.selection()
            end = b if a <= t_ < b else self.clip.duration
            self._play(t_, end)

    def _on_speed(self, value) -> None:
        if self.c.player.state in (PlayerState.PLAYING, PlayerState.PAUSED):
            pos = self.c.player.position()
            _, b = self.wave.selection()
            self._play(pos, max(b, pos + 0.5))

    def _on_player_state(self, state: str, message: str) -> None:
        playing = state in (PlayerState.PLAYING.value, PlayerState.PREPARING.value)
        self._set_play_icon(state == PlayerState.PLAYING.value)
        if playing or state == PlayerState.PAUSED.value:
            if not self._play_timer.isActive():
                self._play_timer.start(33)
        else:
            self._play_timer.stop()
            self.wave.set_playhead(None)
        if state == PlayerState.ERROR.value and self.isVisible() and message and message != "empty":
            self.toast.show_message(t("err.play", detail=message), "error")

    def _update_playhead(self) -> None:
        if self.isVisible():
            active = self.c.player.state in (PlayerState.PLAYING, PlayerState.PAUSED)
            self.wave.set_playhead(self.c.player.position() if active else None)

    # ================================================================ transcription
    def _on_quality(self, value) -> None:
        self._sync_translate()
        if value not in self.c.engine.available_qualities():
            self.toast.show_message(t("err.tr.no_model"), "warn")

    def _sync_translate(self) -> None:
        accurate = self.quality.value() == "accurate"
        self.translate.setEnabled(accurate)
        if not accurate:
            self.translate.setChecked(False)

    def transcribe(self) -> None:
        if not self.clip or self.clip.is_empty or self._job is not None:
            return
        a, b = self.wave.selection()
        if b - a < 0.3:
            a, b = 0.0, self.clip.duration
            self.wave.select_last(None)
        part = self.clip.slice(a, b)
        self._tr_offset = a
        self._clear_transcript()
        self.placeholder.setText("")
        self.progress.setValue(10)
        self.stage.setText(t("rw.stage.starting"))
        self.progress_row.show()
        self.tr_btn.hide()
        self.cancel_btn.show()
        job = self.c.new_transcription(part, self.lang.currentData(), self.quality.value() or "fast",
                                       self.translate.isChecked() and self.translate.isEnabled())
        job.progress.connect(self._on_progress)
        job.finished.connect(self._on_transcribed)
        job.failed.connect(self._on_failed)
        self._job = job
        job.start()

    def cancel_transcription(self) -> None:
        if self._job is not None:
            self._job.cancel()

    def _on_progress(self, frac: float, stage: str) -> None:
        self.progress.setValue(int(frac * 1000))
        key = f"rw.stage.{stage}"
        if key in i18n.S:
            self.stage.setText(t(key))

    def _end_job(self) -> None:
        self._job = None
        self.progress_row.hide()
        self.cancel_btn.hide()
        self.tr_btn.show()

    def _on_transcribed(self, tr: Transcript) -> None:
        self._end_job()
        if self.clip is None:
            return
        self.transcript = tr
        self.segments.clear()
        if tr.is_empty:
            key = "rw.silence" if "silence" in tr.warnings else "rw.no_speech"
            self.placeholder.setText(t(key))
            self.placeholder.show()
            self.segments.hide()
            self.meta.setText("")
            return
        for seg in tr.segments:
            row = SegmentRow(seg.start, seg.text)
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, (seg.start, seg.end))
            item.setToolTip(t("rw.click_to_play"))
            self.segments.addItem(item)
            self.segments.setItemWidget(item, row)
            row.adjustSize()
            item.setSizeHint(QSize(10, max(40, row.sizeHint().height())))
        self.placeholder.hide()
        self.segments.show()
        lang = i18n.language_name(tr.language) if tr.language else "—"
        if tr.translated:
            lang = f"{lang} → {i18n.language_name('en')}"
        self.meta.setText(t("rw.result_meta", language=lang, seconds=f"{tr.speech_seconds:.0f}",
                            elapsed=f"{tr.elapsed:.1f}"))
        self.warn.setText(t("rw.repetition") if "repetition" in tr.warnings else "")
        QTimer.singleShot(0, self._fit_rows)

    def _fit_rows(self) -> None:
        width = self.segments.viewport().width() - 8
        for i in range(self.segments.count()):
            item = self.segments.item(i)
            row = self.segments.itemWidget(item)
            if row is not None:
                row.setFixedWidth(width)
                item.setSizeHint(QSize(width, row.heightForWidth(width) if row.hasHeightForWidth() else row.sizeHint().height()))

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        if self.segments.isVisible():
            QTimer.singleShot(0, self._fit_rows)

    def _on_failed(self, code: str, detail: str) -> None:
        self._end_job()
        msg = t(f"err.tr.{code}") if f"err.tr.{code}" in i18n.S else t("err.tr.engine")
        if code == "cancelled":
            self.placeholder.setText(t("rw.placeholder"))
        else:
            self.placeholder.setText(msg)
            log.warning("Transcription failed: %s %s", code, detail)
        self.placeholder.show()
        self.segments.hide()

    def _clear_transcript(self) -> None:
        self.transcript = None
        self.segments.clear()
        self.segments.hide()
        self.placeholder.setText(t("rw.placeholder"))
        self.placeholder.show()
        self.meta.setText("")
        self.warn.setText("")

    def _on_segment(self, item: QListWidgetItem) -> None:
        start, end = item.data(Qt.ItemDataRole.UserRole)
        if self.clip:
            self._play(self._tr_offset + start, self._tr_offset + end + 0.3)

    # ================================================================ output
    def _text(self, timed: bool = False) -> str:
        if not self.transcript:
            return ""
        if timed:
            return exporters.segments_to_timed_text(self._segment_dicts())
        return self.transcript.text

    def _segment_dicts(self) -> list[dict]:
        return [{"start": s.start, "end": s.end, "text": s.text} for s in (self.transcript.segments if self.transcript else [])]

    def copy_text(self) -> None:
        text = self._text()
        if text:
            QGuiApplication.clipboard().setText(text)
            self.toast.show_message(t("rw.copied"), "ok", ms=1500)

    def _copy_if_no_selection(self) -> None:
        focus = QGuiApplication.focusObject()
        if isinstance(focus, QLabel) and focus.hasSelectedText():
            QGuiApplication.clipboard().setText(focus.selectedText())
            return
        self.copy_text()

    def save_moment(self) -> None:
        if not self.clip or self.clip.is_empty:
            return
        with_audio = self.include_audio.isChecked()
        if self.transcript is None or self.transcript.is_empty:
            if not with_audio:
                self.toast.show_message(t("rw.nothing_to_save"), "warn")
                return
        a, b = self.wave.selection()
        if self.transcript is not None:
            # Save exactly what was transcribed
            a = self._tr_offset
            b = min(self.clip.duration, a + self.transcript.audio_seconds)
        part = self.clip.slice(a, b)
        when = datetime.fromtimestamp(part.captured_at - part.duration).strftime("%H:%M")
        title = t("rw.default_title", time=when)
        tr = self.transcript
        try:
            self.c.store.add(title, tr.text if tr else "", self._segment_dicts(), language=tr.language if tr else "",
                             duration=part.duration, quality=tr.quality if tr else "",
                             audio=part.float_stereo() if with_audio else None, audio_rate=part.rate)
        except Exception as exc:
            log.exception("Saving a moment failed")
            self.toast.show_message(t("err.ex.other", detail=str(exc)), "error")
            return
        if with_audio != self.c.settings["save_audio_with_moments"]:
            self.c.settings.set("save_audio_with_moments", with_audio)
        self.c.momentsChanged.emit()
        self.toast.show_message(t("rw.saved"), "ok")

    def _ask_path(self, title: str, suggested: str, filt: str) -> Optional[Path]:
        start = Path.home() / "Documents"
        if not start.exists():
            start = Path.home()
        self.raise_()
        path, _ = QFileDialog.getSaveFileName(self, title, str(start / suggested), filt)
        return Path(path) if path else None

    def _stamp(self) -> str:
        return datetime.now().strftime("EchoRewind %Y-%m-%d %H-%M")

    def export_wav(self) -> None:
        if not self.clip:
            return
        a, b = self.wave.selection()
        if b - a < 0.1:
            a, b = 0.0, self.clip.duration
        part = self.clip.slice(a, b)
        path = self._ask_path(t("rw.export_wav"), self._stamp() + ".wav", "WAV (*.wav)")
        if not path:
            return
        if path.suffix.lower() != ".wav":
            path = path.with_suffix(".wav")
        self._run_export(lambda: exporters.write_wav(path, part.float_stereo(), part.rate))

    def export_text(self, kind: str) -> None:
        if not self.transcript or self.transcript.is_empty:
            self.toast.show_message(t("rw.nothing_to_save"), "warn")
            return
        ext = ".srt" if kind == "srt" else ".txt"
        path = self._ask_path(t("rw.export_srt" if kind == "srt" else "rw.export_txt"), self._stamp() + ext,
                              "SubRip (*.srt)" if kind == "srt" else "Text (*.txt)")
        if not path:
            return
        if path.suffix.lower() != ext:
            path = path.with_suffix(ext)
        content = exporters.segments_to_srt(self._segment_dicts()) if kind == "srt" else self._text(timed=True)
        self._run_export(lambda: exporters.write_text(path, content))

    def _run_export(self, fn) -> None:
        try:
            fn()
            self.toast.show_message(t("rw.exported"), "ok")
        except exporters.ExportError as exc:
            key = f"err.ex.{exc}"
            self.toast.show_message(t(key) if key in i18n.S else t("err.ex.other", detail=str(exc)), "error")

    # ================================================================ settings
    def _on_setting(self, key: str, value) -> None:
        if key in ("theme", "ui_language"):
            if self.isVisible():
                self._build()
                if self.clip:
                    self.wave.set_clip(self.clip)
                    self.wave.select_last(self.c.default_seconds())
                    self._update_caption()
            else:
                self._dirty = True
