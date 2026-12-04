"""Captures real screenshots of the running app for the Store listing.

Runs the actual application (same code as the release) on a virtual display, with the
developer demo sound source playing synthesised speech (tests/data/demo_*.wav). Every
image is a capture of a live window; transcripts are produced by the real speech engine.

Usage:
  python tools/make_screenshots.py --out <dir> --lang en|ar --theme dark|light [--scale 1.5]
Requires: an X display (e.g. Xvfb), the speech models in ./models.
"""

from __future__ import annotations

import argparse
import tempfile
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="en")
    ap.add_argument("--pages-only", action="store_true", help="Capture the four main pages")
    ap.add_argument("--theme", default="dark")
    ap.add_argument("--scale", default="1.3333")
    ap.add_argument("--data", default=None)
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if args.data:
        data = Path(args.data)
        data.mkdir(parents=True, exist_ok=False)
    else:
        data = Path(tempfile.mkdtemp(prefix="er-shots-"))
    demo = ROOT / "tests" / "data" / ("demo_lecture_ar.wav" if args.lang == "ar" else "demo_meeting_en.wav")
    os.environ["ECHOREWIND_DATA"] = str(data)
    os.environ["ECHOREWIND_MODELS"] = str(ROOT / "models")
    os.environ["ECHOREWIND_DEMO_AUDIO"] = str(demo)
    os.environ["QT_SCALE_FACTOR"] = args.scale
    (data / "settings.json").write_text(json.dumps({
        "ui_language": args.lang, "theme": args.theme, "onboarding_done": True, "tray_hint_shown": True,
        "transcription_language": "auto", "transcription_quality": "fast",
    }), encoding="utf-8")

    from PySide6.QtCore import QEventLoop, QTimer, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QRadialGradient
    from PySide6.QtWidgets import QApplication

    import echorewind.app as appmod
    from echorewind.ui import controller as ctl, theme

    scenes: list[str] = []

    def wait(ms: int) -> None:
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def wait_for(cond, timeout=120.0) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cond():
                return True
            wait(100)
        return False

    def backdrop(size, image: QImage, pos) -> QImage:
        """Neutral gradient 'desktop' behind floating windows (no fake app chrome)."""
        p = theme.current()
        canvas = QImage(size[0], size[1], QImage.Format.Format_ARGB32)
        painter = QPainter(canvas)
        g = QLinearGradient(0, 0, size[0], size[1])
        if p.name == "dark":
            g.setColorAt(0, QColor("#101826")); g.setColorAt(1, QColor("#1B2B3F"))
        else:
            g.setColorAt(0, QColor("#DDE6F0")); g.setColorAt(1, QColor("#F4F7FB"))
        painter.fillRect(canvas.rect(), g)
        glow = QRadialGradient(size[0] * 0.72, size[1] * 0.18, size[0] * 0.45)
        c = QColor(p.accent); c.setAlphaF(0.18)
        glow.setColorAt(0, c); glow.setColorAt(1, QColor(0, 0, 0, 0))
        painter.fillRect(canvas.rect(), glow)
        painter.drawImage(pos[0], pos[1], image)
        painter.end()
        return canvas

    def save(img: QImage, name: str) -> None:
        path = out / f"{name}.png"
        if not img.save(str(path)):
            raise OSError(f"Could not save {path}")
        scenes.append(name)
        print("saved", path, img.width(), "x", img.height(), flush=True)

    def grab(widget) -> QImage:
        img = widget.grab().toImage()
        img.setDevicePixelRatio(1.0)
        return img

    def staged(img: QImage, name: str) -> None:
        """Floating window centred on the neutral backdrop, 1920x1080."""
        target_h = 1000
        if img.height() > target_h:
            img = img.scaledToHeight(target_h, Qt.TransformationMode.SmoothTransformation)
        save(backdrop((1920, 1080), img, ((1920 - img.width()) // 2, (1080 - img.height()) // 2)), name)

    orig_start = ctl.AppController.start

    def start(self):
        orig_start(self)
        self.audio._module().owner.prefill(self.ring, 170)
        QTimer.singleShot(500, lambda: run(self))

    def seed_moments(c):
        if args.lang == "ar":
            items = [
                ("محاضرة الدوائر المغناطيسية", "تذكروا أن الواجب الثالث يُسلَّم يوم الأحد القادم قبل الساعة الثانية عشرة ظهرًا، والاختبار القصير سيكون يوم الثلاثاء.", "ar", 14.2),
                ("موعد مراجعة الميزانية", "نُقلت مراجعة الميزانية إلى صباح يوم الجمعة، وأرسلوا التقديرات قبل مساء الأربعاء.", "ar", 21.0),
                ("ملاحظة من اجتماع القسم", "ورشة العمل مؤكدة يوم الثاني عشر في القاعة الثالثة الساعة العاشرة والنصف.", "ar", 9.5),
            ]
        else:
            items = [
                ("Budget review moved", "The budget review moved to Friday morning. Please send your cost estimates to Maya by Wednesday evening.", "en", 18.4),
                ("Customer workshop details", "The customer workshop is confirmed for the twelfth, in room three, starting at ten thirty.", "en", 9.1),
                ("Lecture: homework deadline", "Homework three is due next Sunday before noon, and the short quiz is on Tuesday.", "en", 12.7),
            ]
        for title, text, lang, dur in items:
            c.store.add(title, text, [{"start": 0.0, "end": dur, "text": text}], language=lang, duration=dur, quality="fast")
        c.momentsChanged.emit()

    def run(c):
        app = QApplication.instance()
        w = c.main_window
        pfx = f"{args.lang}"
        try:
            w.resize(1440, 810)
            w.show(); w.raise_()
            seed_moments(c)
            w.go(0)
            wait(2500)
            save(grab(w), f"{pfx}_01_home")

            if args.pages_only:
                for index, name in ((1, "06_moments"), (2, "07_settings"), (3, "09_about")):
                    w.go(index)
                    wait(400)
                    save(grab(w), f"{pfx}_{name}")
                return

            # Rewind panel with a transcript
            c.open_rewind()
            panel = c.rewind_panel
            panel.resize(1120, 790)
            panel.move(150, 10)
            wait(600)
            secs = 30
            panel.wave.select_last(secs)
            panel.transcribe()
            if not wait_for(lambda: panel._job is None, 180) or not panel.transcript or panel.transcript.is_empty:
                raise RuntimeError("Fast transcription did not produce text")
            wait(700)
            img = grab(panel)
            staged(img, f"{pfx}_02_rewind_transcript")

            # Playback with slower speed: start playing the selection and capture mid-play
            panel.speed.set_value(0.75)
            panel.clarity.setChecked(True)
            panel.toggle_play()
            wait(2200)
            staged(grab(panel), f"{pfx}_03_replay")
            panel.stop_play()

            # Accurate model (+ translation for Arabic)
            panel.quality.set_value("accurate")
            panel._sync_translate()
            panel.wave.select_last(25)
            panel.transcribe()
            if not wait_for(lambda: panel._job is None, 300) or not panel.transcript or panel.transcript.is_empty:
                raise RuntimeError("Accurate transcription did not produce text")
            wait(700)
            staged(grab(panel), f"{pfx}_04_accurate")
            panel.save_moment()
            wait(400)
            panel.close_panel()

            # Instant replay overlay, shown over the app window it floats above
            w.go(0)
            wait(600)
            behind = grab(w)
            c.toggle_instant_replay()
            wait(1500)
            ov = grab(c.overlay)
            frame = QImage(behind)
            pp = QPainter(frame)
            pp.fillRect(frame.rect(), QColor(0, 0, 0, 70))
            pp.drawImage((frame.width() - ov.width()) // 2, frame.height() - ov.height() - 70, ov)
            pp.end()
            save(frame, f"{pfx}_05_instant_replay")
            c.player.stop()
            wait(500)

            w.go(1)
            wait(900)
            save(grab(w), f"{pfx}_06_moments")
            w.go(2)
            wait(900)
            save(grab(w), f"{pfx}_07_settings")
            sp = w.settings_page
            area = sp.findChild(__import__("PySide6.QtWidgets", fromlist=["QScrollArea"]).QScrollArea)
            if area is not None:
                area.verticalScrollBar().setValue(int(area.verticalScrollBar().maximum() * 0.42))
                wait(500)
                save(grab(w), f"{pfx}_08_settings_shortcuts")
            w.go(3)
            wait(900)
            save(grab(w), f"{pfx}_09_about")
            from echorewind.ui.onboarding import Onboarding
            ob = Onboarding(c, w)
            ob.show()
            ob.stack.setCurrentIndex(1)
            ob._update()
            wait(700)
            staged(grab(ob), f"{pfx}_10_onboarding_privacy")
            ob.close()
        except Exception:
            import traceback
            traceback.print_exc()
        finally:
            (out / f"scenes_{pfx}.json").write_text(json.dumps(scenes, indent=1), encoding="utf-8")
            QTimer.singleShot(200, app.quit)

    ctl.AppController.start = start
    result = appmod.main(["EchoRewindPro"])
    return result or int(len(scenes) != (4 if args.pages_only else 10))


if __name__ == "__main__":
    sys.exit(main())
