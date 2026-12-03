"""Generates the EchoRewind Pro logo SVGs (resources/brand/*.svg). Pure geometry, no dependencies."""
import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "echorewind" / "resources" / "brand"
TEAL, TEAL2, AMBER = "#33D6C0", "#1FB5A6", "#F6B847"


def arc_mark(cx=128.0, cy=128.0, r=74.0, stroke=17.0, color=TEAL, head=True):
    a0, sweep = 148.0, 300.0                      # start angle (math, degrees), clockwise sweep on screen
    def pt(deg):
        rad = math.radians(deg)
        return cx + r * math.cos(rad), cy - r * math.sin(rad)
    x0, y0 = pt(a0)
    x1, y1 = pt(a0 - sweep)
    parts = [f'<path d="M{x0:.1f} {y0:.1f} A{r} {r} 0 1 1 {x1:.1f} {y1:.1f}" fill="none" stroke="{color}" '
             f'stroke-width="{stroke}" stroke-linecap="round"/>']
    if head:
        rad = math.radians(a0)
        d = (-math.sin(rad), math.cos(rad))            # CCW tangent (math coords)
        ds = (d[0], -d[1])                              # screen coords
        n = (-ds[1], ds[0])
        tip = (x0 + 26 * ds[0], y0 + 26 * ds[1])
        b = (x0 - 4 * ds[0], y0 - 4 * ds[1])
        p1 = (b[0] + 21 * n[0], b[1] + 21 * n[1])
        p2 = (b[0] - 21 * n[0], b[1] - 21 * n[1])
        parts.append(f'<path d="M{tip[0]:.1f} {tip[1]:.1f} L{p1[0]:.1f} {p1[1]:.1f} L{p2[0]:.1f} {p2[1]:.1f} Z" '
                     f'fill="{color}" stroke="{color}" stroke-width="5" stroke-linejoin="round"/>')
    return parts


def bars(cx=128.0, cy=128.0, heights=(28, 50, 72, 50, 28), gap=16.0, w=10.0, small=False):
    out = []
    n = len(heights)
    for i, h in enumerate(heights):
        x = cx + (i - (n - 1) / 2) * gap - w / 2
        color = AMBER if i == n // 2 else TEAL
        out.append(f'<rect x="{x:.1f}" y="{cy - h / 2:.1f}" width="{w}" height="{h}" rx="{w / 2}" fill="{color}"/>')
    return out


def svg(body, size=256, bg=True, dark=True):
    defs = ('<defs><linearGradient id="bg" x1="0" y1="0" x2="0" y2="1">'
            '<stop offset="0" stop-color="#16304A"/><stop offset="1" stop-color="#0B1727"/></linearGradient></defs>')
    back = '<rect x="8" y="8" width="240" height="240" rx="58" fill="url(#bg)"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 256 256">'
            f'{defs}{back}{"".join(body)}</svg>')


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    full = arc_mark() + bars()
    (OUT / "logo.svg").write_text(svg(full), encoding="utf-8")
    # Small sizes: thicker strokes, three bars
    small = arc_mark(r=78, stroke=24) + bars(heights=(46, 84, 46), gap=26, w=16)
    (OUT / "logo-small.svg").write_text(svg(small), encoding="utf-8")
    # Mark without the tile (for light/dark backgrounds and in-app header)
    (OUT / "mark.svg").write_text(svg(full, bg=False), encoding="utf-8")
    dark_mark = arc_mark(color="#0E8F80") + [b.replace(TEAL, "#0E8F80").replace(AMBER, "#D98A12") for b in bars()]
    (OUT / "mark-onlight.svg").write_text(svg(dark_mark, bg=False), encoding="utf-8")
    print("written", sorted(p.name for p in OUT.glob("*.svg")))


if __name__ == "__main__":
    main()
