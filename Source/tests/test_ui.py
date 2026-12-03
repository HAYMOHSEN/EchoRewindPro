"""End-to-end UI tests on the real widgets (offscreen), with a fake audio device and the
real speech engine. Covers the main workflows a user goes through."""

from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import fakes
from echorewind import i18n
from echorewind.core.capture import CaptureState
from echorewind.core.playback import PlayerState
from echorewind.settings import Settings


@pytest.fixture
def app_env(qtbot, tmp_path, monkeypatch, isolated_data):
    fakes.reset_world()
    from echorewind.ui import controller as ctl
    monkeypatch.setattr(ctl, "_demo_module", lambda: fakes)
    monkeypatch.setenv("ECHOREWIND_MODELS", str(Path(__file__).resolve().parents[1] / "models"))
    from echorewind.paths import data_dir
    from echorewind.ui import theme
    from echorewind.ui.main_window import MainWindow
    from echorewind.ui.overlay import Overlay
    from echorewind.ui.rewind_panel import RewindPanel
    from echorewind.ui.tray import Tray

    app = QApplication.instance()
    settings = Settings(data_dir()).load()
    settings.set("onboarding_done", True)
    i18n.set_language("en")
    theme.apply(app, "dark")
    c = ctl.AppController(app, settings)
    c.capture.TICK = 0.02
    quit_calls = []
    c.main_window = MainWindow(c, lambda: quit_calls.append(1), lambda: None)
    c.rewind_panel = RewindPanel(c)
    c.overlay = Overlay(c)
    c.tray = Tray(c, c.main_window.show_and_raise, lambda: quit_calls.append(1))
    qtbot.addWidget(c.main_window)
    c.start()
    c.main_window.show()
    qtbot.waitUntil(lambda: c.capture.status.state is CaptureState.LISTENING, timeout=5000)
    qtbot.waitUntil(lambda: c.ring.buffered_seconds > 0.5, timeout=5000)
    yield c
    c.shutdown()
    c.rewind_panel.hide()
    c.overlay.hide()


def speech(seconds_silence=0.5):
    import wave
    p = Path(__file__).parent / "data" / "en_meeting.wav"
    with wave.open(str(p)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
        rate = w.getframerate()
    from echorewind.core import dsp
    x48 = dsp.resample(x, rate, 48000)
    return np.concatenate([np.zeros(int(48000 * seconds_silence), np.float32), x48])


def test_home_reflects_capture_and_pause(app_env, qtbot):
    c = app_env
    home = c.main_window.home
    assert home.state.text() == "Listening"
    assert "Speakers (Test Audio)" in home.device.text()
    c.toggle_pause()
    qtbot.waitUntil(lambda: home.state.text() == "Paused", timeout=3000)
    assert home.pause_btn.text() == "Resume listening"
    c.toggle_pause()
    qtbot.waitUntil(lambda: home.state.text() == "Listening", timeout=3000)


def test_navigation_and_shortcut_labels(app_env, qtbot):
    w = app_env.main_window
    for i in range(4):
        w.go(i)
        assert w.stack.currentIndex() == i and w.nav_buttons[i].isChecked()
    assert w.home.rewind_key.text() in ("Ctrl+Alt+Z", "")


def test_rewind_transcribe_save_edit_delete_undo(app_env, qtbot, tmp_path):
    c = app_env
    if "fast" not in c.engine.available_qualities():
        pytest.skip("models missing")
    c.ring.clear()
    c.capture.pause()
    qtbot.waitUntil(lambda: c.capture.status.state is CaptureState.PAUSED, timeout=3000)
    sig = speech()
    c.ring.write(np.stack([sig, sig], 1))
    c.open_rewind()
    panel = c.rewind_panel
    assert panel.isVisible() and panel.clip is not None
    assert abs(panel.clip.duration - len(sig) / 48000) < 0.05
    panel.wave.select_last(None)
    panel.transcribe()
    qtbot.waitUntil(lambda: panel._job is None, timeout=180_000)
    assert panel.transcript is not None and not panel.transcript.is_empty, panel.placeholder.text()
    assert "thursday" in panel.transcript.text.lower()
    assert panel.segments.count() >= 2
    panel.include_audio.setChecked(True)
    panel.save_moment()
    assert c.store.count() == 1
    m = c.store.find()[0]
    assert m.has_audio and m.segments and m.duration > 5

    # Moments page: open, edit, export, delete + undo
    c.main_window.open_moment(m.id)
    page = c.main_window.moments
    assert page.current.id == m.id and page.audio_row.isVisible() is True
    page.title_edit.setText("Weekly sync")
    page._save_title()
    page.text.setPlainText("Edited transcript")
    page._flush_pending()
    page._save_text()
    got = c.store.get(m.id)
    assert got.title == "Weekly sync" and got.transcript == "Edited transcript"
    page.delete()
    assert c.store.count() == 0
    page.toast._run_action()            # Undo
    assert c.store.count() == 1


def test_panel_playback_and_speed(app_env, qtbot):
    c = app_env
    c.capture.pause()
    c.ring.clear()
    t = np.arange(48000 * 3) / 48000
    tone = (0.4 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
    c.ring.write(np.stack([tone, tone], 1))
    c.open_rewind()
    panel = c.rewind_panel
    panel.wave.select_last(2.0)
    panel.speed.set_value(1.25)
    panel.toggle_play()
    qtbot.waitUntil(lambda: c.player.state in (PlayerState.PLAYING, PlayerState.FINISHED), timeout=5000)
    qtbot.waitUntil(lambda: c.player.state is PlayerState.FINISHED, timeout=8000)
    # The audio callback posts the final state to the GUI event loop.
    qtbot.waitUntil(lambda: panel.wave._playhead is None, timeout=1000)
    panel.close_panel()
    assert panel.clip is None and not panel.isVisible()


def test_instant_replay_toggle(app_env, qtbot):
    c = app_env
    qtbot.waitUntil(lambda: c.ring.buffered_seconds > 1.0, timeout=5000)
    c.toggle_instant_replay()
    assert c.instant_replay_active
    assert c.overlay.isVisible()
    c.toggle_instant_replay()               # second press stops
    qtbot.waitUntil(lambda: not c.instant_replay_active, timeout=3000)


def test_instant_replay_with_empty_memory(app_env, qtbot):
    c = app_env
    c.capture.pause()
    qtbot.waitUntil(lambda: c.capture.status.state is CaptureState.PAUSED, timeout=3000)
    c.ring.clear()
    c.toggle_instant_replay()
    assert not c.instant_replay_active
    assert c.overlay.title.text() == "Nothing to replay yet"


def test_lock_clears_memory_and_panel_copy(app_env, qtbot):
    c = app_env
    c.open_rewind()
    assert c.rewind_panel.clip is not None
    c.on_lock_or_sleep()
    assert c.ring.buffered_seconds < 0.2
    assert c.rewind_panel.clip is None and not c.rewind_panel.isVisible()
    c.settings.set("clear_on_lock", False)
    qtbot.waitUntil(lambda: c.ring.buffered_seconds > 0.3, timeout=5000)
    c.on_lock_or_sleep()
    assert c.ring.buffered_seconds > 0.3


def test_settings_page_changes_apply(app_env, qtbot):
    c = app_env
    page = c.main_window.settings_page
    c.settings.set("buffer_minutes", 1)
    assert c.ring.capacity_seconds == 60
    c.settings.set("capture_device", "Headphones (USB)")
    qtbot.waitUntil(lambda: c.capture.status.device == "Headphones (USB)", timeout=6000)
    assert page.device.findData("Headphones (USB)") >= 0
    c.settings.set("hotkey_replay", "Ctrl+Alt+Z")          # same as Rewind -> reported as duplicate
    if c.hotkeys.supported:
        assert c.hotkey_errors.get("replay") == "duplicate"


def test_theme_and_language_rebuild(app_env, qtbot):
    c = app_env
    c.settings.set("ui_language", "ar")
    qtbot.waitUntil(lambda: c.main_window.layoutDirection() == Qt.LayoutDirection.RightToLeft, timeout=3000)
    assert c.main_window.nav_buttons[2].text() == "الإعدادات"
    c.settings.set("theme", "light")
    qtbot.wait(200)
    from echorewind.ui import theme
    assert theme.current().name == "light"
    c.settings.set("ui_language", "en")
    qtbot.waitUntil(lambda: c.main_window.nav_buttons[2].text() == "Settings", timeout=3000)


def test_onboarding_flow(app_env, qtbot):
    from echorewind.ui.onboarding import Onboarding
    c = app_env
    c.settings.set("onboarding_done", False)
    ob = Onboarding(c, c.main_window)
    qtbot.addWidget(ob)
    ob.show()
    ob._next()
    ob._next()
    assert ob.stack.currentIndex() == 2 and ob.next.text() == "Start listening"
    ob._next()
    assert c.settings["onboarding_done"]


def test_tray_menu_actions(app_env, qtbot):
    c = app_env
    acts = [a for a in c.tray.menu.actions() if not a.isSeparator()]
    labels = [a.text().split("\t")[0] for a in acts]
    assert labels[0] == "Rewind…" and labels[-1] == "Quit"
    acts[0].trigger()
    assert c.rewind_panel.isVisible()
    c.rewind_panel.close_panel()


def test_about_diagnostics_have_no_private_content(app_env, qtbot):
    from echorewind.diagnostics import diagnostic_report
    c = app_env
    c.store.add("Secret meeting", "confidential words")
    text = diagnostic_report(c)
    assert "Secret" not in text and "confidential" not in text
    assert "Speakers (Test Audio)" not in text          # device names are not included either
    assert "Capture: listening" in text


_KEEP = []          # Qt objects that must outlive the test (in the app they live as long as the process)


def test_single_instance_handover(qtbot, monkeypatch):
    import uuid
    name = "EchoRewindPro-test-" + uuid.uuid4().hex
    monkeypatch.setattr("echorewind.winsys.single_instance._server_name", lambda: name)
    from echorewind.winsys.single_instance import SingleInstance
    first = SingleInstance()
    assert first.listen()
    got = []
    first.message.connect(got.append)
    second = SingleInstance()
    assert second.send_to_running("rewind")
    qtbot.waitUntil(lambda: got == ["rewind"], timeout=3000)
    qtbot.wait(200)
    _KEEP.extend([first, second])

def test_navigation_at_minimum_window_size(app_env, qtbot):
    from PySide6.QtCore import QPoint

    window = app_env.main_window
    window.resize(980, 660)
    for language in ("ar", "en"):
        app_env.settings.set("ui_language", language)
        qtbot.waitUntil(lambda: (window.layoutDirection() == Qt.RightToLeft) == (language == "ar"))
        for index, button in enumerate(window.nav_buttons):
            center = button.mapTo(window, button.rect().center())
            assert window.rect().contains(center)
            qtbot.mouseClick(button, Qt.LeftButton)
            assert window.stack.currentIndex() == index
            assert window.stack.currentWidget().isVisible()
        primary = window.home.rewind_btn
        window.go(0)
        assert primary.isVisibleTo(window)
        assert window.rect().contains(primary.mapTo(window, QPoint(0, 0)))
