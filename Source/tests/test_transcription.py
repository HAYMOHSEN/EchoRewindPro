"""Real speech-to-text tests with the bundled models (skipped if models are absent).

The speech samples in tests/data were synthesised offline for this project (English and
Jordanian-Arabic voices), so they contain no real person's voice.
"""

import threading
import wave

import numpy as np
import pytest

from echorewind.core.textclean import clean_segment, collapse_repetitions, normalize_for_search
from echorewind.core.transcriber import TranscriptionEngine, TranscriptionError, merge_regions


def load(path):
    with wave.open(str(path)) as w:
        rate = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    return x, rate


@pytest.fixture(scope="module")
def engine():
    import os
    from pathlib import Path
    d = Path(os.environ.get("ECHOREWIND_MODELS", Path(__file__).resolve().parents[1] / "models"))
    if not (d / "whisper-base" / "encoder.int8.onnx").exists():
        pytest.skip("models missing")
    return TranscriptionEngine(d)


def words(text):
    return set(normalize_for_search(text).replace(",", " ").replace(".", " ").split())


def test_english_meeting(engine, speech_dir):
    x, rate = load(speech_dir / "en_meeting.wav")
    stereo = np.stack([x, x], 1)
    progress = []
    tr = engine.transcribe(stereo, rate, language="auto", quality="fast",
                           progress=lambda f, s: progress.append((f, s)))
    assert tr.language == "en"
    w = words(tr.text)
    for expected in ["report", "tuesday", "sunday", "budget", "thursday", "afternoon"]:
        assert expected in w, tr.text
    assert tr.segments and tr.segments[0].start < 1.0
    assert all(s.end > s.start for s in tr.segments)
    assert progress[-1][0] == 1.0


def test_arabic_meeting_with_forced_language(engine, speech_dir):
    x, rate = load(speech_dir / "ar_meeting.wav")
    tr = engine.transcribe(x, rate, language="ar", quality="fast")
    assert tr.language == "ar"
    t = normalize_for_search(tr.text)
    assert "الجميع" in t and "المشروع" in t and "الاحد" in t, tr.text


def test_speech_with_long_silence_and_48k_stereo(engine, speech_dir):
    """A 75 s recording: speech, 30 s of near-silence with a hum, speech again."""
    en, r1 = load(speech_dir / "en_meeting.wav")
    from echorewind.core import dsp
    en48 = dsp.resample(en, r1, 48000)
    t = np.arange(48000 * 30) / 48000
    hum = (0.003 * np.sin(2 * np.pi * 50 * t)).astype(np.float32)
    seq = np.concatenate([en48, hum, en48, np.zeros(48000 * 10, np.float32)])
    stereo = np.stack([seq, seq * 0.9], 1)
    tr = engine.transcribe(stereo, 48000, quality="fast")
    assert tr.audio_seconds == pytest.approx(len(seq) / 48000)
    assert tr.speech_seconds < 35                     # the hum and silence were skipped
    starts = [s.start for s in tr.segments]
    assert min(starts) < 2 and max(starts) > 40      # second block is placed after the gap
    assert normalize_for_search(tr.text).count("thursday") == 2


def test_silence_and_too_short(engine):
    tr = engine.transcribe(np.zeros(48000 * 3, np.float32), 48000)
    assert tr.is_empty and "silence" in tr.warnings
    with pytest.raises(TranscriptionError) as e:
        engine.transcribe(np.zeros(1000, np.float32), 48000)
    assert e.value.code == "no_audio"


def test_noise_only_has_no_speech(engine):
    rng = np.random.default_rng(3)
    noise = (0.05 * rng.standard_normal(48000 * 4)).astype(np.float32)
    tr = engine.transcribe(noise, 48000)
    assert tr.is_empty


def test_cancel(engine, speech_dir):
    x, rate = load(speech_dir / "en_meeting.wav")
    ev = threading.Event()
    ev.set()
    with pytest.raises(TranscriptionError) as e:
        engine.transcribe(x, rate, cancel=ev)
    assert e.value.code == "cancelled"


def test_missing_model_reports_clearly(tmp_path):
    eng = TranscriptionEngine(tmp_path)
    assert eng.available_qualities() == []
    with pytest.raises(TranscriptionError) as e:
        eng.transcribe(np.ones(48000, np.float32) * 0.1, 48000)
    assert e.value.code == "no_model"


def test_corrupt_model_is_isolated_in_worker_process(tmp_path):
    """sherpa-onnx exits the process on an unreadable model; the worker absorbs that."""
    import hashlib, json
    from echorewind.core.engine_client import EngineClient
    (tmp_path / "whisper-base").mkdir()
    files = {}
    for f in ("encoder.int8.onnx", "decoder.int8.onnx", "tokens.txt"):
        data = b"not a model"
        (tmp_path / "whisper-base" / f).write_bytes(data)
        files["whisper-base/" + f] = {"size": 999, "sha256": hashlib.sha256(b"original").hexdigest()}
    (tmp_path / "vad").mkdir()
    (tmp_path / "vad" / "silero_vad.onnx").write_bytes(b"x")
    (tmp_path / "manifest.json").write_text(json.dumps({"files": files}))
    client = EngineClient(tmp_path)
    try:
        with pytest.raises(TranscriptionError) as e:
            client.transcribe(np.ones(48000, np.float32) * 0.1, 48000)
        assert e.value.code == "model_damaged"          # crash diagnosed, test process still alive
        assert "whisper-base" in e.value.detail
        assert not client.is_running
    finally:
        client.shutdown()


def test_unload_and_reload(engine, speech_dir):
    engine.load("fast")
    assert engine.loaded_quality == "fast"
    engine.unload()
    assert engine.loaded_quality is None
    x, rate = load(speech_dir / "en_meeting.wav")
    assert not engine.transcribe(x, rate).is_empty


def test_accurate_model_translates_arabic(engine, speech_dir):
    if "accurate" not in engine.available_qualities():
        pytest.skip("accurate model not present")
    x, rate = load(speech_dir / "ar_meeting.wav")
    tr = engine.transcribe(x, rate, language="ar", quality="accurate", translate=True)
    assert tr.translated
    text = tr.text.lower()
    assert any(w in text for w in ("meeting", "project", "plan")), tr.text
    assert sum(c.isascii() for c in text) > 0.9 * len(text)


def test_merge_regions_limits_chunk_length():
    sr = 16000
    raw = [(0, 5 * sr), (int(5.3 * sr), 20 * sr), (int(20.2 * sr), 40 * sr), (50 * sr, 51 * sr)]
    out = merge_regions(raw, 60 * sr, 28.0)
    assert all(b - a <= 28 * sr for a, b in out)
    covered = sum(b - a for a, b in out)
    assert covered >= 41 * sr
    assert out == sorted(out)


def test_repetition_collapse_and_hallucination_filter():
    text, changed = collapse_repetitions("we need the community of the community of the community of the community of the people")
    assert changed and text.count("community") == 1
    assert clean_segment("ترجمة نانسي قنقر")[0] == ""
    assert clean_segment(" Thanks for watching! ")[0] == ""
    assert clean_segment("Thanks for watching the demo with me")[0] != ""
    assert normalize_for_search("الإجتماعُ القادمة") == "الاجتماع القادمه"


@pytest.fixture(scope="module")
def client():
    import os
    from pathlib import Path
    from echorewind.core.engine_client import EngineClient
    d = Path(os.environ.get("ECHOREWIND_MODELS", Path(__file__).resolve().parents[1] / "models"))
    if not (d / "whisper-base" / "encoder.int8.onnx").exists():
        pytest.skip("models missing")
    c = EngineClient(d)
    yield c
    c.shutdown()


def test_worker_transcribes_and_reports_progress(client, speech_dir):
    x, rate = load(speech_dir / "en_meeting.wav")
    seen = []
    tr = client.transcribe(np.stack([x, x], 1), rate, progress=lambda f, s: seen.append(s))
    assert "thursday" in normalize_for_search(tr.text)
    assert "transcribing" in seen and seen[-1] == "done"
    assert client.loaded_quality == "fast" and client.is_running


def test_worker_cancel_is_immediate_and_recovers(client, speech_dir):
    import time
    x, rate = load(speech_dir / "en_meeting.wav")
    long = np.tile(x, 4)
    result = {}

    def run():
        try:
            client.transcribe(long, rate, quality="fast")
        except TranscriptionError as exc:
            result["code"] = exc.code

    t = threading.Thread(target=run)
    t.start()
    time.sleep(1.5)
    t0 = time.monotonic()
    client.cancel()
    t.join(10)
    assert result.get("code") == "cancelled"
    assert time.monotonic() - t0 < 3
    tr = client.transcribe(x, rate)                 # next job starts a fresh worker
    assert not tr.is_empty


def test_worker_idle_unload(client, speech_dir):
    x, rate = load(speech_dir / "en_meeting.wav")
    client.transcribe(x[: rate * 3], rate)
    assert client.is_running
    assert not client.unload_if_idle(3600)
    assert client.unload_if_idle(0)
    assert not client.is_running


def test_worker_preload(client):
    client.preload("fast")
    assert client.loaded_quality == "fast"
