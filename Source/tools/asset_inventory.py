"""Writes StoreAssets/ASSET_INVENTORY.md (+ .json) after opening and checking every image."""
import json
import sys
from pathlib import Path

from PIL import Image

RULES = {
    # file prefix/name: (purpose, Store requirement, expected size or None)
    "ManifestAssets/Square44x44Logo.png": ("Taskbar / Start list icon", "Package manifest (required)", (44, 44)),
    "ManifestAssets/Square71x71Logo.png": ("Small Start tile", "Package manifest", (71, 71)),
    "ManifestAssets/Square150x150Logo.png": ("Medium Start tile", "Package manifest (required)", (150, 150)),
    "ManifestAssets/Wide310x150Logo.png": ("Wide Start tile", "Package manifest", (310, 150)),
    "ManifestAssets/Square310x310Logo.png": ("Large Start tile", "Package manifest", (310, 310)),
    "ManifestAssets/StoreLogo.png": ("Package logo", "Package manifest (required)", (50, 50)),
    "ManifestAssets/SplashScreen.png": ("Splash screen", "Package manifest", (620, 300)),
    "Icons/StoreAppTileIcon_300x300.png": ("Store listing app tile icon (1:1)", "Partner Center > Store logos (recommended)", (300, 300)),
    "Promotional/BoxArt_1x1_2160x2160.png": ("1:1 box art", "Partner Center > Store logos (optional)", (2160, 2160)),
    "Promotional/PosterArt_2x3_1440x2160_en.png": ("2:3 poster art, English", "Partner Center > Store logos (optional)", (1440, 2160)),
    "Promotional/PosterArt_2x3_1440x2160_ar.png": ("2:3 poster art, Arabic", "Partner Center > Store logos (optional)", (1440, 2160)),
    "Promotional/SuperHeroArt_16x9_3840x2160.png": ("16:9 super hero art (no text)", "Partner Center > Additional art (recommended)", (3840, 2160)),
    "Promotional/SuperHeroArt_16x9_1920x1080.png": ("16:9 super hero art (no text)", "Partner Center > Additional art (alternative size)", (1920, 1080)),
    "Promotional/FeatureGraphic_1200x630_en.png": ("Feature graphic, English", "Website / social media", (1200, 630)),
    "Promotional/FeatureGraphic_1200x630_ar.png": ("Feature graphic, Arabic", "Website / social media", (1200, 630)),
}


def describe(rel: str):
    if rel in RULES:
        return RULES[rel]
    if rel.startswith("Screenshots/"):
        return ("Store screenshot of the running app", "Partner Center > Screenshots (desktop, 1366x768 or larger)", (1920, 1080))
    if rel.startswith("Icons/AppIcon_"):
        n = int(rel.split("_")[1].split("x")[0])
        return (f"App icon {n} px", "Brand / website", (n, n))
    if rel.endswith(".ico"):
        return ("Windows icon, 9 sizes 16-256 px", "Embedded in EchoRewindPro.exe", None)
    if rel.startswith("Logos/"):
        return ("Logo / wordmark", "Brand / website", None)
    return ("", "", None)


def main(root: Path) -> int:
    rows, bad = [], []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in (".png", ".ico"):
            continue
        rel = p.relative_to(root).as_posix()
        purpose, req, expect = describe(rel)
        try:
            with Image.open(p) as im:
                im.verify()
            with Image.open(p) as im:
                size, fmt, mode = im.size, im.format, im.mode
        except Exception as exc:
            bad.append(f"{rel}: {exc}")
            continue
        ok = expect is None or tuple(size) == tuple(expect)
        if not ok:
            bad.append(f"{rel}: {size} expected {expect}")
        rows.append({"file": rel, "width": size[0], "height": size[1], "format": fmt, "mode": mode,
                     "bytes": p.stat().st_size, "purpose": purpose, "requirement": req,
                     "ready": "Yes" if ok else "No"})
    (root / "ASSET_INVENTORY.json").write_text(json.dumps(rows, indent=2), encoding="utf-8")
    lines = ["# EchoRewind Pro — Store asset inventory", "",
             "Every file below was opened and checked by `tools/asset_inventory.py` (decodes, size matches its use).",
             "Screenshots are captures of the running app (see Documentation/QA_REPORT.md, section Screenshots).", "",
             "| File | Size (px) | Format | Purpose | Store requirement / use | Ready |", "|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| `{r['file']}` | {r['width']}×{r['height']} | {r['format']} | {r['purpose']} | {r['requirement']} | {r['ready']} |")
    lines += ["", f"Total: {len(rows)} images. Problems: {len(bad)}."]
    lines += [f"- {b}" for b in bad]
    (root / "ASSET_INVENTORY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(rows)} images checked, {len(bad)} problems")
    for b in bad:
        print("PROBLEM:", b)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
