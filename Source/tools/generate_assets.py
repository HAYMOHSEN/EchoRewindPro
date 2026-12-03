"""Generates every image asset from the vector logo (no hand-edited bitmaps).

  --manifest-assets DIR   package tiles referenced by AppxManifest.xml (unscaled names; no PRI needed)
  --store DIR             Store/brand assets: icons, logos, tile icon, box/poster/hero art, feature graphics
Both may be given. Rendering uses Qt (QPainter + QSvgRenderer) and the bundled IBM Plex Sans Arabic font.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
BRAND = ROOT / "src" / "echorewind" / "resources" / "brand"

from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QGuiApplication, QImage, QLinearGradient, QPainter,  # noqa: E402
                           QRadialGradient)
from PySide6.QtSvg import QSvgRenderer  # noqa: E402

NAVY_TOP, NAVY_BOTTOM = QColor("#16304A"), QColor("#0B1727")
TEAL, AMBER, INK, PAPER = QColor("#33D6C0"), QColor("#F6B847"), QColor("#0B1727"), QColor("#F4F7FB")
FAMILY = "IBM Plex Sans Arabic"


def _app():
    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    for f in (ROOT / "src" / "echorewind" / "resources" / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))
    return app


def canvas(w: int, h: int, transparent: bool = True) -> tuple[QImage, QPainter]:
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent if transparent else QColor("#000"))
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    return img, p


def draw_svg(p: QPainter, name: str, rect: QRectF) -> None:
    QSvgRenderer(str(BRAND / name)).render(p, rect)


def save(img: QImage, path: Path, inventory: list, purpose: str, requirement: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    out = img.convertToFormat(QImage.Format.Format_ARGB32)
    assert out.save(str(path), "PNG"), path
    inventory.append({"file": str(path), "width": out.width(), "height": out.height(), "format": "PNG",
                      "purpose": purpose, "requirement": requirement})


def font(px: int, weight: QFont.Weight = QFont.Weight.DemiBold) -> QFont:
    f = QFont(FAMILY)
    f.setPixelSize(px)
    f.setWeight(weight)
    return f


def navy_background(p: QPainter, w: int, h: int, glow: bool = True) -> None:
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, NAVY_TOP)
    g.setColorAt(1, NAVY_BOTTOM)
    p.fillRect(QRectF(0, 0, w, h), g)
    if glow:
        rg = QRadialGradient(QPointF(w * 0.78, h * 0.15), max(w, h) * 0.6)
        c = QColor(TEAL)
        c.setAlphaF(0.20)
        rg.setColorAt(0, c)
        rg.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, 0, w, h), rg)


def waveform_strip(p: QPainter, rect: QRectF, bars: int = 64, seed: int = 7, highlight=(0.62, 0.86)) -> None:
    """Decorative waveform made of the app's own bar style (teal, amber for the rewound part)."""
    import math
    import random
    rnd = random.Random(seed)
    bw = rect.width() / (bars * 1.6)
    for i in range(bars):
        t = i / (bars - 1)
        env = 0.35 + 0.65 * abs(math.sin(t * math.pi * 3.1 + 0.6)) * (0.6 + 0.4 * rnd.random())
        h = rect.height() * env
        x = rect.left() + i * bw * 1.6
        c = AMBER if highlight[0] <= t <= highlight[1] else TEAL
        col = QColor(c)
        if not (highlight[0] <= t <= highlight[1]):
            col.setAlphaF(0.55 + 0.45 * t)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawRoundedRect(QRectF(x, rect.center().y() - h / 2, bw, h), bw / 2, bw / 2)


# ------------------------------------------------------------------ manifest tiles
def manifest_assets(out: Path, inv: list) -> None:
    def square(size: int, name: str, scale: float, small: bool = False) -> None:
        img, p = canvas(size, size)
        s = size * scale
        draw_svg(p, "logo-small.svg" if small else "logo.svg", QRectF((size - s) / 2, (size - s) / 2, s, s))
        p.end()
        save(img, out / name, inv, f"Package tile {size}x{size}", "AppxManifest (required)")

    square(44, "Square44x44Logo.png", 1.0, small=True)
    square(50, "StoreLogo.png", 1.0, small=True)
    square(71, "Square71x71Logo.png", 0.78, small=True)
    square(150, "Square150x150Logo.png", 0.62)
    square(310, "Square310x310Logo.png", 0.62)
    img, p = canvas(310, 150)
    draw_svg(p, "logo.svg", QRectF((310 - 96) / 2, (150 - 96) / 2 - 8, 96, 96))
    p.end()
    save(img, out / "Wide310x150Logo.png", inv, "Wide tile 310x150", "AppxManifest (required)")
    img, p = canvas(620, 300, transparent=False)
    navy_background(p, 620, 300, glow=False)
    draw_svg(p, "logo.svg", QRectF((620 - 150) / 2, (300 - 150) / 2, 150, 150))
    p.end()
    save(img, out / "SplashScreen.png", inv, "Splash screen 620x300", "AppxManifest")


# ------------------------------------------------------------------ store & brand
def wordmark(p: QPainter, x: float, y: float, h: float, color: QColor, sub: QColor | None = None) -> None:
    draw_svg(p, "logo.svg", QRectF(x, y, h, h))
    p.setPen(color)
    p.setFont(font(int(h * 0.42), QFont.Weight.DemiBold))
    p.drawText(QRectF(x + h * 1.18, y, h * 6, h * 0.62), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
               "EchoRewind Pro")
    if sub is not None:
        p.setPen(sub)
        p.setFont(font(int(h * 0.2), QFont.Weight.Normal))
        p.drawText(QRectF(x + h * 1.2, y + h * 0.64, h * 6, h * 0.3), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop,
                   "by Jotech")


def store_assets(out: Path, inv: list) -> None:
    icons = out / "Icons"
    logos = out / "Logos"
    promo = out / "Promotional"
    # Icon PNG set + ICO
    for s in (16, 24, 32, 48, 64, 128, 256, 512, 1024):
        img, p = canvas(s, s)
        draw_svg(p, "logo-small.svg" if s <= 32 else "logo.svg", QRectF(0, 0, s, s))
        p.end()
        save(img, icons / f"AppIcon_{s}x{s}.png", inv, f"App icon {s}px", "Brand / website")
    import shutil
    shutil.copy2(BRAND / "app.ico", icons / "EchoRewindPro.ico")
    inv.append({"file": str(icons / "EchoRewindPro.ico"), "width": 256, "height": 256, "format": "ICO (16-256 px, 9 sizes)",
                "purpose": "Windows icon (exe, shortcuts)", "requirement": "Embedded in EchoRewindPro.exe"})

    # Store 1:1 app tile icon 300x300 (Partner Center > Store logos)
    img, p = canvas(300, 300)
    draw_svg(p, "logo.svg", QRectF(0, 0, 300, 300))
    p.end()
    save(img, icons / "StoreAppTileIcon_300x300.png", inv, "Store listing 1:1 app tile icon", "Partner Center: Store logos (recommended)")

    # Transparent marks + wordmarks for light and dark backgrounds
    for name, svg in (("Mark_Transparent_1024.png", "mark.svg"), ("Mark_OnLight_1024.png", "mark-onlight.svg"),
                      ("Logo_Tile_1024.png", "logo.svg")):
        img, p = canvas(1024, 1024)
        draw_svg(p, svg, QRectF(0, 0, 1024, 1024))
        p.end()
        save(img, logos / name, inv, "Logo (" + name.split("_")[1] + ")", "Brand")
    for name, bg, fg, sub in (("Wordmark_OnDark_1600x400.png", NAVY_BOTTOM, QColor("#F2F6FB"), QColor("#A3AFC0")),
                              ("Wordmark_OnLight_1600x400.png", PAPER, QColor("#111827"), QColor("#4B5668"))):
        img, p = canvas(1600, 400, transparent=False)
        p.fillRect(QRectF(0, 0, 1600, 400), bg)
        wordmark(p, 110, 90, 220, fg, sub)
        p.end()
        save(img, logos / name, inv, "Wordmark", "Brand / website")
    for name, fg, sub in (("Wordmark_Transparent_Dark-text_1600x400.png", QColor("#111827"), QColor("#4B5668")),
                          ("Wordmark_Transparent_Light-text_1600x400.png", QColor("#F2F6FB"), QColor("#A3AFC0"))):
        img, p = canvas(1600, 400)
        wordmark(p, 110, 90, 220, fg, sub)
        p.end()
        save(img, logos / name, inv, "Wordmark, transparent", "Brand / website")

    # 1:1 box art 2160x2160 (logo only, no text)
    img, p = canvas(2160, 2160, transparent=False)
    navy_background(p, 2160, 2160)
    draw_svg(p, "logo.svg", QRectF(580, 470, 1000, 1000))
    waveform_strip(p, QRectF(380, 1640, 1400, 220), bars=56)
    p.end()
    save(img, promo / "BoxArt_1x1_2160x2160.png", inv, "1:1 box art", "Partner Center: Store logos (optional for apps)")

    # 2:3 poster art 1440x2160, EN and AR titles
    for lang, title, tag in (("en", "EchoRewind Pro", "Rewind anything your PC just played"),
                             ("ar", "EchoRewind Pro", "أعِد أيّ صوت شغّله جهازك للتوّ")):
        img, p = canvas(1440, 2160, transparent=False)
        navy_background(p, 1440, 2160)
        draw_svg(p, "logo.svg", QRectF(370, 380, 700, 700))
        p.setPen(QColor("#F2F6FB"))
        p.setFont(font(118))
        p.drawText(QRectF(0, 1180, 1440, 170), Qt.AlignmentFlag.AlignCenter, title)
        p.setPen(QColor("#A3AFC0"))
        p.setFont(font(58, QFont.Weight.Normal))
        p.drawText(QRectF(120, 1360, 1200, 200), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, tag)
        waveform_strip(p, QRectF(220, 1700, 1000, 190), bars=48)
        p.end()
        save(img, promo / f"PosterArt_2x3_1440x2160_{lang}.png", inv, f"2:3 poster art ({lang})",
             "Partner Center: Store logos (optional for apps)")

    # 16:9 super hero art 3840x2160 - no text, as Microsoft requires
    img, p = canvas(3840, 2160, transparent=False)
    navy_background(p, 3840, 2160)
    waveform_strip(p, QRectF(420, 760, 3000, 640), bars=120, seed=11, highlight=(0.58, 0.82))
    p.end()
    save(img, promo / "SuperHeroArt_16x9_3840x2160.png", inv, "16:9 super hero art (no text)",
         "Partner Center: Additional art (recommended)")
    small = img.scaled(1920, 1080, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    save(small, promo / "SuperHeroArt_16x9_1920x1080.png", inv, "16:9 super hero art (no text)",
         "Partner Center: Additional art (alternative size)")

    # Feature graphics 1200x630 for website / social posts (EN, AR)
    for lang, line1, line2 in (("en", "Missed what was said?", "Rewind it. Replay it slower. Read it."),
                               ("ar", "فاتك ما قيل؟", "أعِده. استمع إليه أبطأ. اقرأه.")):
        img, p = canvas(1200, 630, transparent=False)
        navy_background(p, 1200, 630)
        rtl = lang == "ar"
        align = (Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignAbsolute
        x0 = 80
        draw_svg(p, "logo.svg", QRectF(1200 - 80 - 110 if rtl else x0, 70, 110, 110))
        p.setPen(QColor("#F2F6FB"))
        p.setFont(font(64))
        p.drawText(QRectF(x0, 210, 1040, 90), align | Qt.AlignmentFlag.AlignVCenter, line1)
        p.setPen(QColor("#A3AFC0"))
        p.setFont(font(36, QFont.Weight.Normal))
        p.drawText(QRectF(x0, 300, 1040, 70), align | Qt.AlignmentFlag.AlignVCenter, line2)
        waveform_strip(p, QRectF(x0, 430, 1040, 110), bars=70)
        p.setPen(QColor("#738097"))
        p.setFont(font(24, QFont.Weight.Medium))
        p.drawText(QRectF(x0, 560, 1040, 40), align | Qt.AlignmentFlag.AlignVCenter, "EchoRewind Pro · Jotech")
        p.end()
        save(img, promo / f"FeatureGraphic_1200x630_{lang}.png", inv, f"Feature graphic ({lang})", "Website / social media")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest-assets")
    ap.add_argument("--store")
    ap.add_argument("--inventory")
    args = ap.parse_args()
    _app()
    inv: list = []
    if args.manifest_assets:
        manifest_assets(Path(args.manifest_assets), inv)
    if args.store:
        store_assets(Path(args.store), inv)
    if args.inventory:
        Path(args.inventory).write_text(json.dumps(inv, indent=2), encoding="utf-8")
    print(f"generated {len(inv)} images")
    return 0


if __name__ == "__main__":
    sys.exit(main())
