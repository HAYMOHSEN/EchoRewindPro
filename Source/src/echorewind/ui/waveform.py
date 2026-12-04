"""Waveform views: the live strip on the home page and the interactive timeline in Rewind."""

from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..core import dsp
from ..core.clip import Clip
from ..core.textclean import format_timestamp
from .. import i18n
from . import theme

BAR_W = 3.0
BAR_GAP = 2.0


def _bars(values: np.ndarray, n: int) -> np.ndarray:
    """Reduce an array of peaks to n bars (mean of each group, so speech rhythm stays visible)."""
    if n <= 0:
        return np.zeros(0, np.float32)
    if len(values) == 0:
        return np.zeros(n, np.float32)
    edges = np.linspace(0, len(values), n + 1).astype(np.int64)
    edges[-1] = len(values)
    out = np.zeros(n, np.float32)
    valid = edges[1:] > edges[:-1]
    if valid.any():
        sums = np.add.reduceat(values.astype(np.float64), edges[:-1][valid])
        counts = (edges[1:] - edges[:-1])[valid]
        out[valid] = (sums / counts).astype(np.float32)
    # fill gaps (when fewer values than bars) by nearest value
    if not valid.all():
        idx = np.minimum((np.arange(n) * len(values)) // n, len(values) - 1)
        out[~valid] = values[idx[~valid]]
    return out


def _shape(v: np.ndarray) -> np.ndarray:
    """Perceptual scaling with gentle auto-gain so quiet sound is still visible."""
    v = np.clip(v, 0.0, 1.0)
    top = float(np.percentile(v, 98)) if len(v) else 0.0
    if top > 0.02:
        v = np.clip(v / top, 0.0, 1.0) * 0.95
    return np.power(v, 0.75)


class LiveWaveform(QWidget):
    """Scrolling view of the most recent sound (newest at the right)."""

    def __init__(self, seconds: int = 60, parent=None):
        super().__init__(parent)
        self.seconds = seconds
        self._peaks = np.zeros(seconds * 100, np.float32)
        self.setMinimumHeight(96)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.setAccessibleName(i18n.t("home.live"))
        self.waiting_text = i18n.t("home.waiting")

    def set_peaks(self, peaks: np.ndarray) -> None:
        self._peaks = peaks
        self.update()

    def paintEvent(self, _):
        p = theme.current()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        label_h = 18
        area = QRectF(0, 0, w, h - label_h)
        mid = area.center().y()
        n = int(w // (BAR_W + BAR_GAP))
        bars = _shape(_bars(self._peaks, n))
        grad = QLinearGradient(0, 0, w, 0)
        c0 = QColor(p.accent)
        c0.setAlphaF(0.25)
        grad.setColorAt(0.0, c0)
        grad.setColorAt(0.85, QColor(p.accent))
        grad.setColorAt(1.0, QColor(p.accent))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(grad))
        max_h = area.height() * 0.92
        any_sound = bool(bars.max() > 0.02) if len(bars) else False
        for i, v in enumerate(bars):
            bh = max(2.0, float(v) * max_h)
            x = i * (BAR_W + BAR_GAP)
            painter.drawRoundedRect(QRectF(x, mid - bh / 2, BAR_W, bh), 1.5, 1.5)
        painter.setPen(QColor(p.text3))
        f = QFont(self.font())
        f.setPixelSize(11)
        painter.setFont(f)
        painter.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        painter.drawText(QRectF(0, h - label_h, 120, label_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                         i18n.t("home.ago", n=self.seconds))
        painter.drawText(QRectF(w - 120, h - label_h, 120, label_h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                         i18n.t("home.now"))
        if not any_sound:
            painter.setPen(QColor(p.text3))
            f.setPixelSize(13)
            painter.setFont(f)
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, self.waiting_text)


class ClipWaveform(QWidget):
    """Interactive timeline of a captured clip.

    Drag to select a range, drag the edges to adjust it, click to move the playhead.
    Keyboard: ←/→ move the selection by 5 s, Shift+←/→ change its length, Home/End jump.
    """

    selectionChanged = Signal(float, float)
    seekRequested = Signal(float)

    EDGE = 7
    RULER = 22

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(150)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self._duration = 0.0
        self._env: Optional[np.ndarray] = None
        self._replays: tuple = ()
        self._sel = (0.0, 0.0)
        self._playhead: Optional[float] = None
        self._drag: Optional[str] = None
        self._anchor = 0.0
        self._press_x = 0
        self._hover_x: Optional[float] = None

    # ------------------------------------------------------------ data
    def set_clip(self, clip: Clip) -> None:
        self._duration = clip.duration
        self._replays = clip.replay_ranges
        if clip.is_empty:
            self._env = None
        else:
            mono = np.abs(clip.float_mono())
            buckets = min(4000, max(1, len(mono) // 64))
            _, mx = dsp.peak_envelope(mono, buckets)
            self._env = mx
        self.update()

    @property
    def duration(self) -> float:
        return self._duration

    def selection(self) -> tuple[float, float]:
        return self._sel

    def set_selection(self, start: float, end: float, emit: bool = True) -> None:
        d = self._duration
        start = max(0.0, min(start, d))
        end = max(0.0, min(end, d))
        if end < start:
            start, end = end, start
        self._sel = (start, end)
        self._update_accessible()
        self.update()
        if emit:
            self.selectionChanged.emit(start, end)

    def select_last(self, seconds: Optional[float]) -> None:
        d = self._duration
        if seconds is None:
            self.set_selection(0.0, d)
        else:
            self.set_selection(max(0.0, d - seconds), d)

    def set_playhead(self, t: Optional[float]) -> None:
        self._playhead = t
        self.update()

    def _update_accessible(self) -> None:
        a, b = self._sel
        self.setAccessibleDescription(i18n.t("rw.selected", length=format_timestamp(b - a)) +
                                      f" ({format_timestamp(a)} – {format_timestamp(b)})")

    # ------------------------------------------------------------ geometry
    def _plot(self) -> QRectF:
        return QRectF(8, 6, max(10, self.width() - 16), max(10, self.height() - self.RULER - 10))

    def _x_for(self, t: float) -> float:
        r = self._plot()
        if self._duration <= 0:
            return r.left()
        return r.left() + (t / self._duration) * r.width()

    def _t_for(self, x: float) -> float:
        r = self._plot()
        if r.width() <= 0 or self._duration <= 0:
            return 0.0
        return max(0.0, min(self._duration, (x - r.left()) / r.width() * self._duration))

    # ------------------------------------------------------------ painting
    def paintEvent(self, _):
        p = theme.current()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = self._plot()
        bg = QColor(p.surface2)
        painter.setPen(QPen(QColor(p.border), 1))
        painter.setBrush(bg)
        painter.drawRoundedRect(r.adjusted(-6, -4, 6, 4), 10, 10)

        if self._duration <= 0 or self._env is None:
            painter.setPen(QColor(p.text3))
            painter.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, i18n.t("rw.empty"))
            return

        # replay shading (hatched)
        for a, b in self._replays:
            xa, xb = self._x_for(a), self._x_for(b)
            if xb - xa < 1:
                continue
            band = QRectF(xa, r.top(), xb - xa, r.height())
            hatch = QColor(p.text3)
            hatch.setAlphaF(0.25)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(hatch, Qt.BrushStyle.BDiagPattern))
            painter.drawRect(band)

        # selection band
        sa, sb = self._sel
        xa, xb = self._x_for(sa), self._x_for(sb)
        if xb - xa >= 1:
            sel = QColor(p.amber)
            sel.setAlphaF(0.14)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sel)
            painter.drawRect(QRectF(xa, r.top() - 2, xb - xa, r.height() + 4))

        # bars
        n = int(r.width() // (BAR_W + BAR_GAP))
        bars = _shape(_bars(self._env, n))
        mid = r.center().y()
        max_h = r.height() * 0.9
        col_in, col_out = QColor(p.amber), QColor(p.wave)
        painter.setPen(Qt.PenStyle.NoPen)
        for i, v in enumerate(bars):
            x = r.left() + i * (BAR_W + BAR_GAP)
            bh = max(2.0, float(v) * max_h)
            centre_t = self._t_for(x + BAR_W / 2)
            painter.setBrush(col_in if sa <= centre_t <= sb and sb > sa else col_out)
            painter.drawRoundedRect(QRectF(x, mid - bh / 2, BAR_W, bh), 1.5, 1.5)

        # selection edges (handles)
        if xb - xa >= 1:
            pen = QPen(QColor(p.amber), 2)
            painter.setPen(pen)
            for x in (xa, xb):
                painter.drawLine(QPointF(x, r.top() - 2), QPointF(x, r.bottom() + 2))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(p.amber))
            for x in (xa, xb):
                painter.drawRoundedRect(QRectF(x - 4, mid - 12, 8, 24), 3, 3)

        # hover line
        if self._hover_x is not None and self._drag is None:
            c = QColor(p.text2)
            c.setAlphaF(0.5)
            painter.setPen(QPen(c, 1, Qt.PenStyle.DashLine))
            painter.drawLine(QPointF(self._hover_x, r.top()), QPointF(self._hover_x, r.bottom()))

        # playhead
        if self._playhead is not None:
            x = self._x_for(self._playhead)
            painter.setPen(QPen(QColor(p.text), 2))
            painter.drawLine(QPointF(x, r.top() - 4), QPointF(x, r.bottom() + 4))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(p.text))
            painter.drawEllipse(QPointF(x, r.top() - 4), 4, 4)

        self._paint_ruler(painter, r)

        if self.hasFocus():
            painter.setPen(QPen(QColor(p.accent), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(r.adjusted(-6, -4, 6, 4), 10, 10)

    def _paint_ruler(self, painter: QPainter, r: QRectF) -> None:
        p = theme.current()
        d = self._duration
        steps = [5, 10, 15, 30, 60, 120]
        px_per_s = r.width() / d if d else 1
        step = next((s for s in steps if s * px_per_s >= 70), 300)
        f = QFont(self.font())
        f.setPixelSize(11)
        painter.setFont(f)
        painter.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        y = r.bottom() + 6
        k = 0
        while True:
            back = k * step              # seconds before the end
            t = d - back
            if t < -0.01:
                break
            x = self._x_for(max(0.0, t))
            painter.setPen(QPen(QColor(p.border_strong), 1))
            painter.drawLine(QPointF(x, y), QPointF(x, y + 4))
            text = i18n.t("home.now") if back == 0 else "\u2212" + format_timestamp(back)
            painter.setPen(QColor(p.text3))
            align = Qt.AlignmentFlag.AlignRight if back == 0 else Qt.AlignmentFlag.AlignHCenter
            box = QRectF(x - 60 if back == 0 else x - 30, y + 3, 60, 16)
            painter.drawText(box, align | Qt.AlignmentFlag.AlignTop, text)
            k += 1

    # ------------------------------------------------------------ interaction
    def _hit_edge(self, x: float) -> Optional[str]:
        xa, xb = self._x_for(self._sel[0]), self._x_for(self._sel[1])
        if abs(x - xa) <= self.EDGE:
            return "start"
        if abs(x - xb) <= self.EDGE:
            return "end"
        return None

    def mousePressEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton or self._duration <= 0:
            return
        x = ev.position().x()
        self._press_x = x
        edge = self._hit_edge(x)
        if edge:
            self._drag = edge
        else:
            self._drag = "new"
            self._anchor = self._t_for(x)
        self.setFocus()

    def mouseMoveEvent(self, ev):
        x = ev.position().x()
        if self._drag is None:
            self._hover_x = x if self._plot().contains(QPointF(x, self._plot().center().y())) else None
            self.setCursor(Qt.CursorShape.SizeHorCursor if self._hit_edge(x) else Qt.CursorShape.IBeamCursor)
            self.update()
            return
        t = self._t_for(x)
        a, b = self._sel
        if self._drag == "start":
            self.set_selection(min(t, b), b)
        elif self._drag == "end":
            self.set_selection(a, max(t, a))
        elif self._drag == "new" and abs(x - self._press_x) > 4:
            self.set_selection(min(self._anchor, t), max(self._anchor, t))

    def mouseReleaseEvent(self, ev):
        if self._drag == "new" and abs(ev.position().x() - self._press_x) <= 4:
            self.seekRequested.emit(self._t_for(ev.position().x()))
        self._drag = None

    def mouseDoubleClickEvent(self, ev):
        self.select_last(None)

    def leaveEvent(self, _):
        self._hover_x = None
        self.update()

    def keyPressEvent(self, ev):
        key = ev.key()
        a, b = self._sel
        length = b - a
        shift = bool(ev.modifiers() & Qt.KeyboardModifier.ShiftModifier)
        step = 5.0
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            sign = -1 if key == Qt.Key.Key_Left else 1
            if shift:
                self.set_selection(a, max(a + 1.0, b + sign * step))
            else:
                na = max(0.0, min(self._duration - length, a + sign * step))
                self.set_selection(na, na + length)
        elif key == Qt.Key.Key_Home:
            self.set_selection(0.0, length)
        elif key == Qt.Key.Key_End:
            self.set_selection(self._duration - length, self._duration)
        else:
            super().keyPressEvent(ev)
