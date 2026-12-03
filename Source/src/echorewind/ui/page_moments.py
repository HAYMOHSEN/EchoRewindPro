"""Saved moments: browse, search, edit, listen, export, delete (with undo)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QFileDialog, QFrame, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu,
                               QPlainTextEdit, QSplitter, QStackedWidget, QToolButton, QWidget)

from .. import i18n
from ..core import exporters
from ..core.clip import Clip
from ..core.moments import Moment
from ..core.playback import PlayerState
from ..core.textclean import format_timestamp, is_rtl_text
from ..core import dsp
from . import icons, theme
from .widgets import Segmented, Toast, button, card, hbox, label, vbox

log = logging.getLogger(__name__)
t = i18n.t


class MomentsPage(QWidget):
    def __init__(self, controller):
        super().__init__()
        self.setObjectName("Page")
        self.c = controller
        self.current: Optional[Moment] = None
        self._loading = False
        p = theme.current()

        root = vbox(spacing=16, margins=(36, 30, 36, 24), parent=self)
        self.count = label("", "Caption")
        root.addLayout(hbox(label(t("mo.title"), "H1"), "stretch", self.count))

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.setHandleWidth(14)
        root.addWidget(split, 1)

        # ---- list side
        left = QWidget()
        self.search = QLineEdit()
        self.search.setObjectName("Search")
        self.search.setPlaceholderText(t("mo.search"))
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icons.icon("search", p.text3, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setAccessibleName(t("mo.search"))
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self.reload)
        self.search.textChanged.connect(lambda *_: self._search_timer.start(180))
        self.list = QListWidget()
        self.list.setObjectName("MomentList")
        self.list.setIconSize(QSize(20, 20))
        self.list.currentItemChanged.connect(self._on_current)
        self.list.setAccessibleName(t("mo.title"))
        self.list_empty = label("", "Muted", wrap=True)
        self.list_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        vbox(self.search, self.list, self.list_empty, spacing=10, parent=left)
        left.setMinimumWidth(280)
        split.addWidget(left)

        # ---- detail side
        self.detail_stack = QStackedWidget()
        empty = QWidget()
        ic = QLabel()
        ic.setPixmap(icons.pixmap("bookmark", p.text3, 44))
        ic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_title = label(t("mo.empty_title"), "H2")
        self.empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_body = label("", "Muted", wrap=True)
        self.empty_body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_body.setMaximumWidth(460)
        ev = vbox("stretch", ic, self.empty_title, self.empty_body, "stretch", spacing=10, parent=empty)
        ev.setAlignment(self.empty_body, Qt.AlignmentFlag.AlignHCenter)
        self.detail_stack.addWidget(empty)

        detail, dl = card(padding=20, spacing=12)
        self.title_edit = QLineEdit()
        self.title_edit.setObjectName("TitleEdit")
        self.title_edit.setAccessibleName(t("mo.title_label"))
        self.title_edit.setMaxLength(200)
        self.title_edit.editingFinished.connect(self._save_title)
        self.meta = label("", "Caption")
        self.copy_btn = button(t("mo.copy"), "copy", on_click=self.copy)
        self.export_btn = QToolButton()
        self.export_btn.setText(t("mo.export"))
        self.export_btn.setIcon(icons.icon("download", p.text, 16))
        self.export_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.export_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.export_menu = QMenu(self.export_btn)
        self.export_btn.setMenu(self.export_menu)
        self.delete_btn = button(t("mo.delete"), "trash-2", "Danger", on_click=self.delete, icon_color=p.danger)
        head = hbox(vbox(self.title_edit, self.meta, spacing=2), self.copy_btn, self.export_btn, self.delete_btn, spacing=8)
        head.setStretch(0, 1)
        dl.addLayout(head)

        # audio row
        self.audio_row = QFrame()
        self.audio_row.setObjectName("CardFlat")
        self.play_btn = button(t("mo.play_audio"), "play", "Primary", on_click=self.toggle_audio)
        self.speed = Segmented([(0.75, "0.75×"), (1.0, "1×"), (1.25, "1.25×"), (1.5, "1.5×")], 1.0)
        self.audio_pos = label("", "Caption")
        hbox(self.play_btn, self.speed, "stretch", self.audio_pos, spacing=10, margins=(12, 10, 12, 10),
             parent=self.audio_row)
        dl.addWidget(self.audio_row)

        dl.addWidget(label(t("mo.transcript"), "H3"))
        self.text = QPlainTextEdit()
        self.text.setAccessibleName(t("mo.transcript"))
        self.text.textChanged.connect(lambda: (not self._loading) and self._save_timer.start(800))
        dl.addWidget(self.text, 2)
        self.saved_hint = label(t("mo.autosaved"), "Caption")
        dl.addWidget(self.saved_hint)
        self.timeline_title = label(t("mo.timeline"), "H3")
        self.timeline = QListWidget()
        self.timeline.setObjectName("Recent")
        self.timeline.setWordWrap(True)
        self.timeline.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.timeline.itemClicked.connect(self._play_segment)
        self.timeline.itemActivated.connect(self._play_segment)
        dl.addWidget(self.timeline_title)
        dl.addWidget(self.timeline, 1)
        self.detail_stack.addWidget(detail)
        split.addWidget(self.detail_stack)
        split.setSizes([340, 700])

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._save_text)
        self._pos_timer = QTimer(self)
        self._pos_timer.timeout.connect(self._update_pos)
        self._audio_clip: Optional[Clip] = None
        self._playing_here = False
        self.toast = Toast(self)

        controller.momentsChanged.connect(self.reload)
        controller.playerStateChanged.connect(self._on_player_state)
        controller.hotkeyStatusChanged.connect(self._update_empty_text)
        self._update_empty_text()
        self.reload()

    # ------------------------------------------------------------ list
    def _update_empty_text(self) -> None:
        hk = self.c.hotkey_text("rewind") or t("home.rewind")
        self.empty_body.setText(t("mo.empty_body", hotkey=hk))

    def reload(self, select_id: Optional[int] = None) -> None:
        keep = select_id if select_id is not None else (self.current.id if self.current else None)
        query = self.search.text()
        items = self.c.store.find(query)
        total = self.c.store.count()
        self.count.setText((t("mo.count_one") if total == 1 else t("mo.count", count=total)) if total else "")
        self.list.blockSignals(True)
        self.list.clear()
        p = theme.current()
        selected_row = -1
        for i, m in enumerate(items):
            when = i18n.fmt_datetime(m.created_local)
            line2 = f"{when} · {format_timestamp(m.duration)}"
            item = QListWidgetItem(f"{m.title}\n{line2}")
            item.setData(Qt.ItemDataRole.UserRole, m.id)
            item.setIcon(icons.icon("file-audio" if m.has_audio else "file-text", p.text2, 20))
            item.setToolTip((m.transcript or "")[:300])
            self.list.addItem(item)
            if m.id == keep:
                selected_row = i
        self.list.blockSignals(False)
        has = bool(items)
        self.list.setVisible(has)
        self.list_empty.setVisible(not has)
        if not has:
            self.list_empty.setText(t("mo.no_results", query=query) if query else "")
            self.show_moment(None)
            return
        self.list.setCurrentRow(selected_row if selected_row >= 0 else 0)
        self._on_current(self.list.currentItem(), None)

    def select(self, moment_id: int) -> None:
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.reload(select_id=moment_id)

    def _on_current(self, item, _prev) -> None:
        self._flush_pending()
        if item is None:
            self.show_moment(None)
            return
        self.show_moment(self.c.store.get(item.data(Qt.ItemDataRole.UserRole)))

    # ------------------------------------------------------------ detail
    def show_moment(self, m: Optional[Moment]) -> None:
        self._stop_audio()
        self.current = m
        if m is None:
            self.detail_stack.setCurrentIndex(0)
            self.empty_title.setVisible(self.c.store.count() == 0)
            self.empty_body.setVisible(self.c.store.count() == 0)
            if self.c.store.count():
                self.empty_title.setText(t("mo.select"))
                self.empty_title.setVisible(True)
            else:
                self.empty_title.setText(t("mo.empty_title"))
            return
        self._loading = True
        self.detail_stack.setCurrentIndex(1)
        self.title_edit.setText(m.title)
        self.title_edit.setCursorPosition(0)
        bits = [t("mo.saved_at", date=i18n.fmt_datetime(m.created_local), length=format_timestamp(m.duration))]
        if m.language:
            bits.append(i18n.language_name(m.language))
        if m.has_audio:
            bits.append(t("mo.with_audio"))
        self.meta.setText(" · ".join(bits))
        self.text.setPlainText(m.transcript)
        rtl = is_rtl_text(m.transcript)
        opt = self.text.document().defaultTextOption()
        opt.setTextDirection(Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight)
        opt.setAlignment((Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignAbsolute)
        self.text.document().setDefaultTextOption(opt)
        self.audio_row.setVisible(m.has_audio)
        self.timeline.clear()
        for seg in m.segments:
            seg_text = str(seg.get("text", ""))
            item = QListWidgetItem(f"{format_timestamp(seg.get('start', 0))}   {seg_text}")
            if is_rtl_text(seg_text):
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter)
            item.setData(Qt.ItemDataRole.UserRole, (float(seg.get("start", 0)), float(seg.get("end", 0))))
            self.timeline.addItem(item)
        has_tl = bool(m.segments)
        self.timeline.setVisible(has_tl)
        self.timeline_title.setVisible(has_tl)
        self._build_export_menu(m)
        self._loading = False

    def _build_export_menu(self, m: Moment) -> None:
        p = theme.current()
        menu = self.export_menu
        menu.clear()
        menu.addAction(icons.icon("file-text", p.text, 16), t("rw.export_txt"), lambda: self.export("txt"))
        menu.addAction(icons.icon("scroll-text", p.text, 16), t("mo.export_md"), lambda: self.export("md"))
        a = menu.addAction(icons.icon("captions", p.text, 16), t("rw.export_srt"), lambda: self.export("srt"))
        a.setEnabled(bool(m.segments))
        if m.has_audio:
            menu.addAction(icons.icon("file-audio", p.text, 16), t("rw.export_wav"), lambda: self.export("wav"))

    def _flush_pending(self) -> None:
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_text()

    def _save_title(self) -> None:
        if self.current and not self._loading:
            new = self.title_edit.text().strip()
            if new and new != self.current.title:
                self.c.store.update(self.current.id, title=new)
                self.current.title = new
                item = self.list.currentItem()
                if item is not None:
                    lines = item.text().split("\n", 1)
                    item.setText(new + ("\n" + lines[1] if len(lines) > 1 else ""))

    def _save_text(self) -> None:
        if self.current and not self._loading:
            text = self.text.toPlainText()
            if text != self.current.transcript:
                self.c.store.update(self.current.id, transcript=text)
                self.current.transcript = text

    def hideEvent(self, ev):
        self._flush_pending()
        self._save_title()
        self._stop_audio()
        super().hideEvent(ev)

    # ------------------------------------------------------------ actions
    def copy(self) -> None:
        if self.current:
            QGuiApplication.clipboard().setText(self.text.toPlainText())
            self.toast.show_message(t("rw.copied"), "ok", ms=1500)

    def delete(self) -> None:
        if not self.current:
            return
        mid = self.current.id
        self._stop_audio()
        self.c.store.delete(mid)
        self.current = None
        self.c.momentsChanged.emit()

        def undo():
            self.c.store.undelete(mid)
            self.c.momentsChanged.emit()
            self.select(mid)

        self.toast.show_message(t("mo.deleted"), "info", action=t("mo.undo"), callback=undo)

    def export(self, kind: str) -> None:
        m = self.current
        if not m:
            return
        self._flush_pending()
        name = exporters.safe_filename(m.title)
        ext = {"txt": ".txt", "md": ".md", "srt": ".srt", "wav": ".wav"}[kind]
        filt = {"txt": "Text (*.txt)", "md": "Markdown (*.md)", "srt": "SubRip (*.srt)", "wav": "WAV (*.wav)"}[kind]
        start = Path.home() / "Documents"
        if not start.exists():
            start = Path.home()
        path, _ = QFileDialog.getSaveFileName(self, t("mo.export"), str(start / (name + ext)), filt)
        if not path:
            return
        path = Path(path)
        if path.suffix.lower() != ext:
            path = path.with_suffix(ext)
        try:
            text = self.text.toPlainText()
            if kind == "txt":
                exporters.write_text(path, text)
            elif kind == "md":
                exporters.write_text(path, exporters.moment_markdown(
                    m.title, m.created_local.strftime("%Y-%m-%d %H:%M"), m.duration,
                    i18n.language_name(m.language) if m.language else "", text, m.segments))
            elif kind == "srt":
                exporters.write_text(path, exporters.segments_to_srt(m.segments))
            else:
                got = self.c.store.audio(m.id)
                if not got:
                    raise exporters.ExportError("empty")
                exporters.write_wav(path, got[0], got[1])
            self.toast.show_message(t("rw.exported"), "ok")
        except exporters.ExportError as exc:
            key = f"err.ex.{exc}"
            self.toast.show_message(t(key) if key in i18n.S else t("err.ex.other", detail=str(exc)), "error")

    # ------------------------------------------------------------ audio
    def _clip(self) -> Optional[Clip]:
        if not self.current or not self.current.has_audio:
            return None
        if self._audio_clip is None:
            got = self.c.store.audio(self.current.id)
            if not got:
                return None
            audio, rate = got
            pcm = dsp.to_int16(dsp.downmix_to_stereo(audio))
            self._audio_clip = Clip(pcm, rate)
        return self._audio_clip

    def toggle_audio(self) -> None:
        st = self.c.player.state
        if self._playing_here and st in (PlayerState.PLAYING, PlayerState.PAUSED, PlayerState.PREPARING):
            self.c.player.toggle_pause()
            return
        clip = self._clip()
        if clip is None:
            return
        self.c.player.play(clip, speed=float(self.speed.value() or 1.0))
        self._playing_here = True

    def _play_segment(self, item) -> None:
        clip = self._clip()
        if clip is None:
            return
        start, end = item.data(Qt.ItemDataRole.UserRole)
        self.c.player.play(clip, start=start, end=max(end + 0.3, start + 0.5), speed=float(self.speed.value() or 1.0))
        self._playing_here = True

    def _stop_audio(self) -> None:
        if self._playing_here:
            self.c.player.stop()
        self._playing_here = False
        self._audio_clip = None
        self._pos_timer.stop()
        self.audio_pos.setText("")

    def _on_player_state(self, state: str, _msg: str) -> None:
        if not self._playing_here:
            return
        p = theme.current()
        playing = state == PlayerState.PLAYING.value
        self.play_btn.setIcon(icons.icon("pause" if playing else "play", p.accent_text, 18))
        if state in (PlayerState.PLAYING.value, PlayerState.PAUSED.value, PlayerState.PREPARING.value):
            self._pos_timer.start(200)
        else:
            self._pos_timer.stop()
            self.audio_pos.setText("")
            if state in (PlayerState.FINISHED.value, PlayerState.IDLE.value, PlayerState.ERROR.value):
                self._playing_here = False

    def _update_pos(self) -> None:
        clip = self._audio_clip
        if clip is not None:
            self.audio_pos.setText(f"{format_timestamp(self.c.player.position())} / {format_timestamp(clip.duration)}")
