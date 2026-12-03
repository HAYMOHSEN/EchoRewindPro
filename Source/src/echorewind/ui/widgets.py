"""Reusable widgets: cards, switches, segmented controls, key caps, toasts."""

from __future__ import annotations

from typing import Callable, Iterable, Optional

from PySide6.QtCore import (QEasingCurve, QPoint, QPropertyAnimation, QRectF, QSize, Qt, QTimer, Property,
                            Signal)
from PySide6.QtGui import QColor, QFontMetrics, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
                               QKeySequenceEdit, QLabel, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from . import icons, theme


# ------------------------------------------------------------------ layout helpers
def vbox(*items, spacing: int = 8, margins=(0, 0, 0, 0), parent: QWidget | None = None) -> QVBoxLayout:
    lay = QVBoxLayout(parent) if parent is not None else QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def hbox(*items, spacing: int = 8, margins=(0, 0, 0, 0), parent: QWidget | None = None) -> QHBoxLayout:
    lay = QHBoxLayout(parent) if parent is not None else QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        _add(lay, it)
    return lay


def _add(lay, it) -> None:
    if it is None:
        return
    if it == "stretch":
        lay.addStretch(1)
    elif isinstance(it, int):
        lay.addSpacing(it)
    elif isinstance(it, QWidget):
        lay.addWidget(it)
    else:
        lay.addLayout(it)


def label(text: str = "", name: str = "", wrap: bool = False, selectable: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


def card(name: str = "Card", padding: int = 18, spacing: int = 10) -> tuple[QFrame, QVBoxLayout]:
    fr = QFrame()
    fr.setObjectName(name)
    lay = QVBoxLayout(fr)
    lay.setContentsMargins(padding, padding, padding, padding)
    lay.setSpacing(spacing)
    return fr, lay


def divider() -> QFrame:
    fr = QFrame()
    fr.setObjectName("Divider")
    fr.setFrameShape(QFrame.Shape.NoFrame)
    return fr


def button(text: str, icon_name: str | None = None, name: str = "", tooltip: str = "",
           on_click: Callable | None = None, icon_color: str | None = None) -> QPushButton:
    b = QPushButton(text.replace("&", "&&"))
    if name:
        b.setObjectName(name)
    if icon_name:
        color = icon_color
        if color is None:
            p = theme.current()
            color = p.accent_text if name in ("Primary", "Hero", "Round") else p.text
        b.setIcon(icons.icon(icon_name, color, 18))
        b.setIconSize(QSize(18, 18))
    if tooltip:
        b.setToolTip(tooltip)
        b.setAccessibleDescription(tooltip)
    b.setAccessibleName(text or tooltip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if on_click is not None:
        b.clicked.connect(lambda *_: on_click())
    return b


def icon_button(icon_name: str, tooltip: str, on_click: Callable | None = None, size: int = 18,
                color: str | None = None) -> QToolButton:
    b = QToolButton()
    b.setObjectName("Ghost")
    b.setIcon(icons.icon(icon_name, color or theme.current().text2, size))
    b.setIconSize(QSize(size, size))
    b.setToolTip(tooltip)
    b.setAccessibleName(tooltip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFixedSize(size + 18, size + 18)
    if on_click is not None:
        b.clicked.connect(lambda *_: on_click())
    return b


def kbd(text: str) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("Kbd")
    lb.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
    return lb


def shadow(widget: QWidget, blur: int = 40, y: int = 10) -> None:
    eff = QGraphicsDropShadowEffect(widget)
    eff.setBlurRadius(blur)
    eff.setOffset(0, y)
    eff.setColor(QColor(0, 0, 0, 140 if theme.current().name == "dark" else 50))
    widget.setGraphicsEffect(eff)


# ------------------------------------------------------------------ toggle switch
class ToggleSwitch(QAbstractButton):
    """Windows-style on/off switch with a short animation. Space/Enter toggle it."""

    def __init__(self, checked: bool = False, accessible_name: str = "", parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(checked)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(46, 26)
        self._pos = 1.0 if checked else 0.0
        self._anim = QPropertyAnimation(self, b"knob", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._animate)
        if accessible_name:
            self.setAccessibleName(accessible_name)

    def _animate(self, on: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if on else 0.0)
        self._anim.start()

    def _get(self) -> float:
        return self._pos

    def _set(self, v: float) -> None:
        self._pos = v
        self.update()

    knob = Property(float, _get, _set)

    def setChecked(self, on: bool) -> None:  # noqa: N802
        super().setChecked(on)
        self._pos = 1.0 if on else 0.0
        self.update()

    def sizeHint(self) -> QSize:
        return QSize(46, 26)

    def paintEvent(self, _ev) -> None:
        p = theme.current()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 3, 44, 20)
        on = self.isChecked()
        enabled = self.isEnabled()
        track = QColor(p.accent if on else p.surface3)
        if not enabled:
            track = QColor(p.surface3)
        painter.setPen(QPen(QColor(p.accent if on and enabled else p.border_strong), 1))
        painter.setBrush(track)
        painter.drawRoundedRect(r, 10, 10)
        rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        pos = 1 - self._pos if rtl else self._pos
        x = 4 + pos * 20
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p.accent_text if on else p.text2) if enabled else QColor(p.text3))
        painter.drawEllipse(QRectF(x, 6, 14, 14))
        if self.hasFocus():
            painter.setPen(QPen(QColor(p.accent), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(QRectF(0.5, 1.5, 45, 23), 11, 11)


# ------------------------------------------------------------------ segmented control
class Segmented(QWidget):
    """A row of mutually exclusive buttons. ``changed`` emits the selected value."""

    changed = Signal(object)

    def __init__(self, options: Iterable[tuple[object, str]], value=None, name: str = "Seg", parent=None):
        super().__init__(parent)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._values: list = []
        lay = hbox(spacing=0)
        self.setLayout(lay)
        opts = list(options)
        for i, (val, text) in enumerate(opts):
            b = QPushButton(text)
            b.setObjectName(name)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            if name == "Seg":
                radius_l = "9px" if i == 0 else "0px"
                radius_r = "9px" if i == len(opts) - 1 else "0px"
                b.setStyleSheet(f"QPushButton#Seg {{ border-top-left-radius: {radius_l}; border-bottom-left-radius: {radius_l};"
                                f" border-top-right-radius: {radius_r}; border-bottom-right-radius: {radius_r}; }}")
            self._group.addButton(b, i)
            self._values.append(val)
            lay.addWidget(b)
            if name != "Seg" and i < len(opts) - 1:
                lay.addSpacing(6)
        self._group.idClicked.connect(lambda i: self.changed.emit(self._values[i]))
        if value is not None:
            self.set_value(value)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)

    def set_value(self, value) -> None:
        for i, v in enumerate(self._values):
            if v == value:
                self._group.button(i).setChecked(True)
                return
        checked = self._group.checkedButton()
        if checked is not None:
            self._group.setExclusive(False)
            checked.setChecked(False)
            self._group.setExclusive(True)

    def value(self):
        i = self._group.checkedId()
        return self._values[i] if i >= 0 else None

    def buttons(self) -> list[QPushButton]:
        return list(self._group.buttons())


# ------------------------------------------------------------------ status dot
class Dot(QWidget):
    def __init__(self, color: str = "#888", size: int = 10, pulse: bool = False, parent=None):
        super().__init__(parent)
        self._color = QColor(color)
        self._size = size
        self.setFixedSize(size + 8, size + 8)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.set_pulse(pulse)

    def set_color(self, color: str) -> None:
        self._color = QColor(color)
        self.update()

    def set_pulse(self, on: bool) -> None:
        if on and not self._timer.isActive():
            self._timer.start(60)
        elif not on:
            self._timer.stop()
            self._phase = 0.0
            self.update()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        self._phase = (self._phase + 0.06) % 1.0
        self.update()

    def paintEvent(self, _):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        c = QRectF(4, 4, self._size, self._size)
        if self._timer.isActive():
            halo = QColor(self._color)
            halo.setAlphaF(0.35 * (1 - self._phase))
            grow = 4 * self._phase
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(c.adjusted(-grow, -grow, grow, grow))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self._color)
        painter.drawEllipse(c)


# ------------------------------------------------------------------ toast
class Toast(QFrame):
    """Small message at the bottom of a window, with an optional action (e.g. Undo)."""

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.setObjectName("Toast")
        self._label = QLabel()
        self._label.setWordWrap(True)
        self._action = QPushButton()
        self._action.setObjectName("Ghost")
        self._action.setCursor(Qt.CursorShape.PointingHandCursor)
        self._action.hide()
        self._icon = QLabel()
        hbox(self._icon, self._label, "stretch", self._action, spacing=10, margins=(14, 10, 10, 10), parent=self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        self._callback: Optional[Callable] = None
        self._action.clicked.connect(self._run_action)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.hide()

    def show_message(self, text: str, kind: str = "info", action: str = "", callback: Callable | None = None,
                     ms: int = 3200) -> None:
        p = theme.current()
        name, color = {"ok": ("circle-check", p.success), "error": ("circle-alert", p.danger),
                       "warn": ("triangle-alert", p.warning)}.get(kind, ("info", p.accent))
        self._icon.setPixmap(icons.pixmap(name, color, 18))
        self._label.setText(text)
        self._label.setAccessibleName(text)
        self._callback = callback
        if action and callback:
            self._action.setText(action)
            self._action.show()
        else:
            self._action.hide()
        self._place()
        self.show()
        self.raise_()
        self._timer.start(ms if not action else max(ms, 6000))

    def _run_action(self) -> None:
        cb, self._callback = self._callback, None
        self.hide()
        if cb:
            cb()

    def _place(self) -> None:
        host = self.parentWidget()
        w = min(520, max(300, host.width() - 80))
        self.setFixedWidth(w)
        self.adjustSize()
        x = (host.width() - w) // 2
        y = host.height() - self.height() - 24
        self.move(QPoint(x, y))


# ------------------------------------------------------------------ shortcut field
class ShortcutField(QWidget):
    """Records a shortcut. Emits ``edited(text)`` with portable text such as 'Ctrl+Alt+Z' ('' = none)."""

    edited = Signal(str)

    def __init__(self, text: str = "", accessible_name: str = "", clear_tip: str = "", parent=None):
        super().__init__(parent)
        self._edit = QKeySequenceEdit()
        self._edit.setMaximumSequenceLength(1)
        self._edit.setClearButtonEnabled(False)
        self._edit.setMinimumWidth(170)
        if accessible_name:
            self._edit.setAccessibleName(accessible_name)
        self._edit.editingFinished.connect(self._finished)
        self._clear = icon_button("x", clear_tip or "Clear", self._on_clear, 16)
        hbox(self._edit, self._clear, spacing=4, parent=self)
        self.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.set_text(text)

    def set_text(self, text: str) -> None:
        self._edit.blockSignals(True)
        self._edit.setKeySequence(QKeySequence(text.replace("Win", "Meta")) if text else QKeySequence())
        self._edit.blockSignals(False)
        self._placeholder()

    def _placeholder(self) -> None:
        """Qt resets its own (English) placeholder; use ours in the current language."""
        from PySide6.QtWidgets import QLineEdit
        from .. import i18n
        inner = self._edit.findChild(QLineEdit)
        if inner is not None:
            inner.setPlaceholderText(i18n.t("set.hk_placeholder"))

    def text(self) -> str:
        return self._edit.keySequence().toString(QKeySequence.SequenceFormat.PortableText)

    def _finished(self) -> None:
        self.edited.emit(self.text())

    def _on_clear(self) -> None:
        self._edit.clear()
        self._placeholder()
        self.edited.emit("")


class ElidedLabel(QLabel):
    """Single-line label that shows '…' instead of growing the layout."""

    def __init__(self, text: str = "", name: str = ""):
        super().__init__()
        if name:
            self.setObjectName(name)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        self._full = text
        self.setAccessibleName(text)
        self.setToolTip(text)
        self._update()

    def resizeEvent(self, ev) -> None:
        super().resizeEvent(ev)
        self._update()

    def _update(self) -> None:
        fm = QFontMetrics(self.font())
        super().setText(fm.elidedText(self._full, Qt.TextElideMode.ElideRight, max(20, self.width())))
