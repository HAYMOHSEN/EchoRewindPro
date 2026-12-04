"""``EchoRewindPro.exe --selftest``: one-command check of an installed build.

Checks the runtime, Qt, fonts, data folder, saved-moments database, speech models
(checksums), the speech-engine worker on a bundled sample, Windows audio loopback,
global shortcuts and the start-up task. Writes logs/selftest.json and selftest.txt,
shows a summary window (unless --quiet), and exits 0 only if every critical check passed.
"""

from __future__ import annotations

import json
import platform
import sys
import tempfile
import time
import traceback
import wave
from pathlib import Path

import numpy as np

from . import APP_NAME, __version__


class Report:
    def __init__(self):
        self.items: list[dict] = []

    def check(self, name: str, critical: bool = True):
        report = self

        class _Ctx:
            def __enter__(self_inner):
                self_inner.t0 = time.monotonic()
                self_inner.detail = ""
                return self_inner

            def __exit__(self_inner, exc_type, exc, tb):
                ok = exc_type is None
                detail = self_inner.detail if ok else f"{exc_type.__name__}: {exc}"
                if not ok:
                    detail += "\n" + "".join(traceback.format_exception(exc_type, exc, tb))[-1500:]
                report.items.append({"check": name, "ok": ok, "critical": critical, "detail": detail,
                                     "seconds": round(time.monotonic() - self_inner.t0, 2)})
                return True       # keep going after a failure

        return _Ctx()

    @property
    def passed(self) -> bool:
        return all(i["ok"] for i in self.items if i["critical"])


def run_selftest(argv: list[str]) -> int:
    from .paths import logs_dir, models_dir, resources_dir
    rep = Report()
    quiet = "--quiet" in argv

    with rep.check("Python runtime") as c:
        c.detail = f"{platform.python_version()} {platform.architecture()[0]} on {platform.platform()}"

    with rep.check("Packages import") as c:
        import numpy
        from PySide6 import QtCore, QtGui, QtNetwork, QtSvg, QtWidgets
        mods = [f"numpy {numpy.__version__}", f"Qt {QtCore.qVersion()}",
                f"{len([QtGui, QtNetwork, QtSvg, QtWidgets])} Qt modules"]
        if sys.platform == "win32":
            import pyaudiowpatch
            mods.append(f"PortAudio {pyaudiowpatch.get_portaudio_version_text()}")
        c.detail = ", ".join(mods)

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication(argv[:1])

    with rep.check("Qt platform, fonts and icons") as c:
        from .ui import icons, theme
        family = theme.load_fonts()
        from PySide6.QtGui import QFontDatabase
        assert family in QFontDatabase.families(), "bundled font not registered"
        pm = icons.logo_pixmap(64)
        assert not pm.isNull()
        c.detail = f"platform={app.platformName()}, font={family}"

    with rep.check("Data folder is writable") as c:
        from .paths import data_dir
        d = data_dir()
        probe = d / ".selftest"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        c.detail = str(d)

    with rep.check("Saved-moments database") as c:
        from .core.moments import MomentStore
        with tempfile.TemporaryDirectory() as tmp:
            st = MomentStore(Path(tmp) / "t.db")
            mid = st.add("Self-test", "مرحبا hello", audio=np.zeros(4800, np.float32), audio_rate=48000)
            assert st.find("مرحبا")[0].id == mid and st.audio(mid) is not None
            st.close()
        import sqlite3
        c.detail = f"SQLite {sqlite3.sqlite_version}"

    with rep.check("Speech model files (checksums)") as c:
        from .core.engine_client import verify_models
        problems = [p for q in ("fast", "accurate") if (p := verify_models(models_dir(), q))]
        manifest = models_dir() / "manifest.json"
        assert manifest.exists(), f"missing {manifest}"
        assert not problems, "; ".join(problems)
        c.detail = f"{models_dir()} OK"

    with rep.check("Speech engine (sample transcription)") as c:
        from .core.engine_client import EngineClient
        sample = resources_dir() / "selftest" / "sample-en.wav"
        with wave.open(str(sample)) as w:
            rate = w.getframerate()
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        client = EngineClient(models_dir())
        try:
            t0 = time.monotonic()
            tr = client.transcribe(x, rate, language="auto", quality="fast")
            text = tr.text.lower()
            assert "thursday" in text and "report" in text, f"unexpected text: {tr.text!r}"
            c.detail = f"{time.monotonic() - t0:.1f}s, language={tr.language}: {tr.text[:80]}"
        finally:
            client.shutdown()

    if sys.platform == "win32":
        with rep.check("System sound capture (WASAPI loopback)") as c:
            from .core.audio_backend import AudioSystem
            from .core.capture import CaptureState, LoopbackCapture
            from .core.ring_buffer import RingBuffer
            audio = AudioSystem()
            devices = audio.output_devices()
            assert devices, "no loopback-capable output devices"
            ring = RingBuffer(10)
            cap = LoopbackCapture(ring, audio)
            cap.start()
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline and cap.status.state is not CaptureState.LISTENING:
                time.sleep(0.05)
            state = cap.status
            time.sleep(1.0)
            frames = cap.frames_received
            cap.stop()
            audio.shutdown()
            assert state.state is CaptureState.LISTENING, f"capture state {state.state.value}: {state.detail}"
            c.detail = (f"{len(devices)} output(s); listening at {state.rate} Hz/{state.channels} ch; "
                        f"{frames} frames in 1 s (0 is normal if nothing was playing)")

        with rep.check("Playback device", critical=False) as c:
            from .core.audio_backend import AudioSystem
            audio = AudioSystem()
            idx, rate = audio.default_output()
            audio.shutdown()
            c.detail = f"default output index {idx} at {rate} Hz"

        with rep.check("Global shortcuts") as c:
            from .winsys.hotkeys import GlobalHotkeys
            hk = GlobalHotkeys(app)
            hk.register("selftest", "Ctrl+Alt+Shift+F12")
            hk.unregister_all()
            c.detail = "RegisterHotKey works"

        with rep.check("Package identity and start-up task", critical=False) as c:
            from .winsys import autostart
            from .winsys.winutil import is_packaged
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=1) as pool:
                state = pool.submit(autostart.get_state).result()
            c.detail = f"packaged={is_packaged()}, startup task state={state}"
            if is_packaged() and state == autostart.UNAVAILABLE:
                raise RuntimeError(c.detail)

    result = {"app": APP_NAME, "version": __version__, "passed": rep.passed, "checks": rep.items,
              "time": time.strftime("%Y-%m-%d %H:%M:%S")}
    out = logs_dir()
    (out / "selftest.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    lines = [f"{APP_NAME} {__version__} self-test: {'PASSED' if rep.passed else 'FAILED'}", ""]
    for i in rep.items:
        mark = "OK  " if i["ok"] else ("FAIL" if i["critical"] else "WARN")
        lines.append(f"[{mark}] {i['check']} ({i['seconds']} s)")
        if i["detail"]:
            lines.append("       " + i["detail"].splitlines()[0][:200])
    text = "\n".join(lines)
    (out / "selftest.txt").write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        try:
            print(text)
        except Exception:
            pass
    if not quiet and app.platformName() not in ("offscreen", "minimal"):
        box = QMessageBox()
        box.setWindowTitle(f"{APP_NAME} self-test")
        box.setIcon(QMessageBox.Icon.Information if rep.passed else QMessageBox.Icon.Warning)
        box.setText(text.replace("\n", "<br>") + f"<br><br>Report: {out / 'selftest.txt'}")
        box.setTextFormat(Qt.TextFormat.RichText)
        box.exec()
    return 0 if rep.passed else 1
