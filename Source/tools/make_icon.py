"""Renders the logo SVGs into a multi-resolution Windows .ico (Qt for rendering, Pillow for ICO)."""
import io
import sys
from pathlib import Path

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

BRAND = Path(__file__).resolve().parents[1] / "src" / "echorewind" / "resources" / "brand"


def render(svg: Path, size: int) -> Image.Image:
    r = QSvgRenderer(str(svg))
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p)
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return Image.open(io.BytesIO(bytes(buf.data()))).convert("RGBA")


def main(out: Path) -> None:
    globals()["_app"] = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    frames = [render(BRAND / ("logo-small.svg" if s <= 32 else "logo.svg"), s) for s in sizes]
    big = frames[-1]
    big.save(out, format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[:-1])
    print("icon written", out, out.stat().st_size)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
