import json
import os
import sqlite3
import time
import wave

import numpy as np
import pytest

from echorewind.core import exporters
from echorewind.core.moments import MomentStore, decode_audio, encode_audio
from echorewind.settings import SPECS, Settings


# ------------------------------------------------------------------ settings
def test_settings_defaults_and_roundtrip(tmp_path):
    s = Settings(tmp_path).load()
    assert s["buffer_minutes"] == 3 and s["hotkey_rewind"] == "Ctrl+Alt+Z"
    assert s.set("buffer_minutes", 5)
    assert s.set("replay_speed", 0.75)
    s2 = Settings(tmp_path).load()
    assert s2["buffer_minutes"] == 5 and s2["replay_speed"] == 0.75


def test_settings_reject_invalid_values(tmp_path):
    s = Settings(tmp_path).load()
    assert not s.set("buffer_minutes", 4)
    assert not s.set("buffer_minutes", "3")
    assert not s.set("theme", "neon")
    assert not s.set("clear_on_lock", 1)
    assert not s.set("default_rewind_seconds", True)
    assert s["buffer_minutes"] == 3


def test_settings_survive_corrupt_file(tmp_path):
    s = Settings(tmp_path).load()
    s.set("theme", "dark")
    s.set("buffer_minutes", 10)          # second save leaves a good .bak behind
    (tmp_path / "settings.json").write_text("{ not json", encoding="utf-8")
    s2 = Settings(tmp_path).load()
    assert s2.load_problem == "settings_restored"
    assert s2["theme"] == "dark"
    assert list(tmp_path.glob("settings.json.corrupt-*"))


def test_settings_ignore_unknown_and_wrong_types(tmp_path):
    (tmp_path / "settings.json").write_text(json.dumps(
        {"buffer_minutes": 999, "theme": 3, "unknown": True, "ui_language": "ar"}), encoding="utf-8")
    s = Settings(tmp_path).load()
    assert s["buffer_minutes"] == 3 and s["theme"] == "system" and s["ui_language"] == "ar"


def test_settings_import_version1(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({
        "buffer_seconds": 300, "default_rewind_seconds": 60, "whisper_model": "base",
        "whisper_language": "ar", "hotkey_mods": "CTRL+ALT", "hotkey_key": "R"}), encoding="utf-8")
    s = Settings(tmp_path).load()
    assert s["buffer_minutes"] == 5
    assert s["default_rewind_seconds"] == 60
    assert s["transcription_language"] == "ar"
    assert s["hotkey_rewind"] == "Ctrl+Alt+R"


def test_settings_observer(tmp_path):
    s = Settings(tmp_path).load()
    seen = []
    s.subscribe(lambda k, v: seen.append((k, v)))
    s.set("theme", "light")
    s.set("theme", "light")             # unchanged -> no second notification
    assert seen == [("theme", "light")]


def test_every_spec_default_is_valid():
    for key, spec in SPECS.items():
        assert spec.validate(spec.default) == spec.default, key


# ------------------------------------------------------------------ moments
def test_moments_crud_and_search(tmp_path):
    st = MomentStore(tmp_path / "m.db")
    a = st.add("Team meeting", "Report due on Tuesday at 10", [{"start": 0, "end": 2, "text": "Report due"}],
               language="en", duration=30, quality="fast")
    b = st.add("اجتماع القسم", "موعدُ التسليم يوم الثلاثاء", language="ar", duration=15)
    assert st.count() == 2
    assert [m.id for m in st.find("tuesday")] == [a]
    assert [m.id for m in st.find("موعد")] == [b]          # diacritics ignored
    assert [m.id for m in st.find("الاجتماع")] == []
    assert [m.id for m in st.find("اجتماع")] == [b]
    assert st.find("100%_") == []                           # LIKE wildcards are escaped
    st.update(a, title="Weekly sync", transcript="Moved to Thursday")
    m = st.get(a)
    assert m.title == "Weekly sync" and st.find("thursday")[0].id == a
    assert m.segments == [{"start": 0.0, "end": 2.0, "text": "Report due"}]
    st.delete(a)
    assert st.get(a) is None and st.count() == 1
    st.undelete(a)
    assert st.get(a) is not None
    st.close()


def test_moments_audio_roundtrip(tmp_path):
    st = MomentStore(tmp_path / "m.db")
    t = np.arange(48000) / 48000
    stereo = np.stack([np.sin(2 * np.pi * 200 * t)] * 2, 1).astype(np.float32) * 0.5
    mid = st.add("With audio", "text", audio=stereo, audio_rate=48000)
    got = st.audio(mid)
    assert got is not None
    audio, rate = got
    assert rate == 24000 and abs(len(audio) - 24000) < 5
    assert st.get(mid).has_audio
    assert st.audio(st.add("no audio", "x")) is None
    st.close()


def test_moments_limits_and_empty_title(tmp_path):
    st = MomentStore(tmp_path / "m.db")
    mid = st.add("   ", "x" * 300_000)
    m = st.get(mid)
    assert m.title == "Saved moment" and len(m.transcript) == 200_000
    st.close()


def test_moments_migrates_version1_notes(tmp_path):
    db = tmp_path / "echorewind.db"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE pinned_notes (id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,"
              " duration_sec INTEGER NOT NULL, title TEXT NOT NULL, transcript TEXT NOT NULL)")
    c.execute("INSERT INTO pinned_notes(created_at,duration_sec,title,transcript) VALUES (?,?,?,?)",
              ("2026-10-01 09:30:00", 30, "مقطع صوتي (30 ثانية)", "[اللغة المكتشفة: ar]\nموعد التسليم يوم الثلاثاء"))
    c.commit()
    c.close()
    st = MomentStore(db)
    items = st.find()
    assert len(items) == 1
    assert items[0].transcript == "موعد التسليم يوم الثلاثاء" and items[0].duration == 30
    st.close()
    st2 = MomentStore(db)                 # migration runs once
    assert st2.count() == 1
    st2.close()


def test_moments_recovers_from_corruption_using_backup(tmp_path):
    db = tmp_path / "m.db"
    st = MomentStore(db, backup_dir=tmp_path / "bk")
    st.add("keep me", "important")
    assert st.backup_if_due() is not None
    assert st.backup_if_due() is None              # not due again within a day
    st.close()
    db.write_bytes(b"this is not a database" * 100)
    for extra in ("-wal", "-shm"):
        p = tmp_path / ("m.db" + extra)
        if p.exists():
            p.unlink()
    st2 = MomentStore(db, backup_dir=tmp_path / "bk")
    assert st2.recovery_note and st2.recovery_note.startswith("restored:")
    assert st2.find()[0].title == "keep me"
    assert list(tmp_path.glob("m.db.damaged-*"))
    st2.close()


def test_moments_recovers_without_backup(tmp_path):
    db = tmp_path / "m.db"
    db.write_bytes(b"garbage" * 50)
    st = MomentStore(db, backup_dir=tmp_path / "none")
    assert st.recovery_note == "reset" and st.count() == 0
    st.add("works", "again")
    assert st.count() == 1
    st.close()


def test_backup_rotation(tmp_path):
    st = MomentStore(tmp_path / "m.db", backup_dir=tmp_path / "bk")
    st.add("a", "b")
    for i in range(7):
        st.backup_now(keep=5)
        time.sleep(1.05)
    assert len(list((tmp_path / "bk").glob("moments-*.db"))) == 5
    st.close()


def test_delete_all(tmp_path):
    st = MomentStore(tmp_path / "m.db")
    for i in range(3):
        st.add(f"t{i}", "x", audio=np.zeros(4800, np.float32), audio_rate=48000)
    assert st.delete_all() == 3 and st.count() == 0
    st.close()


# ------------------------------------------------------------------ exporters
def test_wav_export_and_atomicity(tmp_path):
    audio = (0.5 * np.sin(np.linspace(0, 100, 48000))).astype(np.float32)
    path = exporters.write_wav(tmp_path / "clip.wav", np.stack([audio, audio], 1), 48000)
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()) == (2, 2, 48000, 48000)
    assert not list(tmp_path.glob("*.part"))
    with pytest.raises(exporters.ExportError):
        exporters.write_wav(tmp_path / "missing" / "x.wav", audio, 48000)
    with pytest.raises(exporters.ExportError):
        exporters.write_wav(tmp_path / "e.wav", np.zeros(0, np.float32), 48000)


@pytest.mark.skipif(os.name == "nt" or os.geteuid() == 0, reason="permission test needs a non-root POSIX user")
def test_export_permission_error(tmp_path):
    ro = tmp_path / "ro"
    ro.mkdir()
    ro.chmod(0o500)
    with pytest.raises(exporters.ExportError) as e:
        exporters.write_text(ro / "a.txt", "x")
    assert str(e.value) == "permission"


def test_text_exports(tmp_path):
    segs = [{"start": 0, "end": 2.5, "text": "Hello"}, {"start": 61.2, "end": 63, "text": "مرحبا"}, {"start": 70, "end": 71, "text": " "}]
    srt = exporters.segments_to_srt(segs)
    assert "1\n00:00:00,000 --> 00:00:02,500\nHello" in srt
    assert "00:01:01,200 --> 00:01:03,000\nمرحبا" in srt and "3\n" not in srt
    timed = exporters.segments_to_timed_text(segs)
    assert timed.splitlines() == ["[0:00] Hello", "[1:01] مرحبا"]
    p = exporters.write_text(tmp_path / "t.txt", "مرحبا")
    assert p.read_bytes().startswith(b"\xef\xbb\xbf")
    md = exporters.moment_markdown("T", "today", 75, "ar", "نص", segs)
    assert "# T" in md and "1:15" in md and "**1:01** مرحبا" in md


def test_safe_filename():
    assert exporters.safe_filename('a<b>:c"/\\|?*') == "a_b__c______"
    assert exporters.safe_filename("CON") == "EchoRewind"
    assert exporters.safe_filename("   ") == "EchoRewind"
    assert exporters.safe_filename("اجتماع: الثلاثاء") == "اجتماع_ الثلاثاء"


def test_audio_codec_limits():
    blob = encode_audio(np.zeros((48000 * 2, 2), np.float32), 48000)
    assert len(decode_audio(blob)) == 48000


def test_export_preserves_neighboring_files(tmp_path):
    from echorewind.core.exporters import write_text, write_wav
    import numpy as np
    for name in ("ملخص.txt", "voice clip.wav"):
        target = tmp_path / name
        neighbor = tmp_path / (name + ".part")
        neighbor.write_bytes(b"keep mine")
        if target.suffix == ".wav":
            write_wav(target, np.ones(64), 16000)
        else:
            write_text(target, "ملخص")
        assert target.stat().st_size > 0
        assert neighbor.read_bytes() == b"keep mine"


def test_migration_error_preserves_original(tmp_path, monkeypatch):
    import sqlite3
    from echorewind.core.moments import MomentStore
    path = tmp_path / "user.db"
    store = MomentStore(path)
    moment = store.add("original", "keep this")
    store.close()
    def locked(self):
        raise sqlite3.OperationalError("database is locked")
    with monkeypatch.context() as patch:
        patch.setattr(MomentStore, "_migrate", locked)
        with pytest.raises(sqlite3.OperationalError):
            MomentStore(path)
    assert not list(tmp_path.glob("*.damaged-*"))
    store = MomentStore(path)
    assert store.get(moment).transcript == "keep this"
    store.close()
