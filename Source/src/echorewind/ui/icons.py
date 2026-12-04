"""Line icons (Lucide, ISC licence) tinted to the current theme, plus the app logo."""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..paths import resources_dir
from . import theme


@lru_cache(maxsize=128)
def _svg_text(name: str) -> str:
    path = resources_dir() / "icons" / f"{name}.svg"
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"></svg>'


def _render(svg: str, size: int, dpr: float = 2.0) -> QPixmap:
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    px = int(round(size * dpr))
    img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    pm = QPixmap.fromImage(img)
    pm.setDevicePixelRatio(dpr)
    return pm


@lru_cache(maxsize=512)
def pixmap(name: str, color: str | None = None, size: int = 18, stroke: float = 2.0) -> QPixmap:
    svg = _svg_text(name).replace("currentColor", color or theme.current().text)
    if stroke != 2.0:
        svg = svg.replace('stroke-width="2"', f'stroke-width="{stroke}"')
    return _render(svg, size)


def icon(name: str, color: str | None = None, size: int = 18) -> QIcon:
    ic = QIcon()
    pm = pixmap(name, color, size)
    ic.addPixmap(pm, QIcon.Mode.Normal)
    ic.addPixmap(pixmap(name, theme.current().text3, size), QIcon.Mode.Disabled)
    return ic


@lru_cache(maxsize=32)
def logo_pixmap(size: int, small: bool = False, variant: str = "tile") -> QPixmap:
    name = {"tile": "logo-small.svg" if small else "logo.svg", "mark": "mark.svg",
            "mark-light": "mark-onlight.svg"}[variant]
    svg = (resources_dir() / "brand" / name).read_text(encoding="utf-8")
    return _render(svg, size)


def app_icon() -> QIcon:
    ic = QIcon()
    ico = resources_dir() / "brand" / "app.ico"
    if ico.exists():
        ic = QIcon(str(ico))
    for s in (16, 20, 24, 32):
        ic.addPixmap(logo_pixmap(s, small=True))
    for s in (40, 48, 64, 128, 256):
        ic.addPixmap(logo_pixmap(s))
    return ic


def clear_cache() -> None:
    pixmap.cache_clear()


def tinted(name: str, color: QColor | str, size: int = 18) -> QIcon:
    return icon(name, color if isinstance(color, str) else color.name(), size)


def size(n: int) -> QSize:
    return QSize(n, n)
