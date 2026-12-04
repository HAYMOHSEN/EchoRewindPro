import threading

import numpy as np
import pytest

from echorewind.core import dsp
from echorewind.core.clip import Clip
from echorewind.core.ring_buffer import RingBuffer
from echorewind.core.timestretch import time_stretch


def ramp(n, ch=2):
    t = np.linspace(-0.9, 0.9, n, dtype=np.float32)
    return np.repeat(t[:, None], ch, axis=1)


def test_wraparound_keeps_latest_audio():
    rb = RingBuffer(seconds=10, rate=1000)
    x = ramp(12_000)
    for i in range(0, len(x), 700):
        rb.write(x[i:i + 700])
    assert rb.buffered_seconds == pytest.approx(10.0)
    clip = rb.snapshot(3)
    assert clip.frames == 3000 and clip.rate == 1000
    expected = dsp.to_int16(x[-3000:])
    assert np.array_equal(clip.pcm, expected)


def test_snapshot_is_a_copy():
    rb = RingBuffer(seconds=10, rate=1000)
    rb.write(ramp(2000))
    clip = rb.snapshot()
    before = clip.pcm.copy()
    rb.write(np.zeros((5000, 2), np.float32))
    assert np.array_equal(clip.pcm, before)


def test_empty_snapshot_and_clear():
    rb = RingBuffer(seconds=10, rate=1000)
    assert rb.snapshot(5).is_empty
    rb.write(ramp(500))
    rb.clear()
    assert rb.snapshot().is_empty and rb.buffered_seconds == 0


def test_write_larger_than_capacity():
    rb = RingBuffer(seconds=10, rate=1000)
    x = ramp(25_000)
    rb.write(x)
    clip = rb.snapshot()
    assert clip.frames == 10_000
    assert np.array_equal(clip.pcm, dsp.to_int16(x[-10_000:]))
    assert rb.total_frames == 25_000


def test_mono_and_surround_input_become_stereo():
    rb = RingBuffer(seconds=10, rate=1000)
    rb.write(np.full(100, 0.5, np.float32))
    assert rb.snapshot().pcm.shape == (100, 2)
    surround = np.zeros((100, 6), np.float32)
    surround[:, 2] = 0.8                       # dialogue in the centre channel
    out = dsp.downmix_to_stereo(surround)
    assert out.shape == (100, 2) and np.all(out[:, 0] > 0.3) and np.allclose(out[:, 0], out[:, 1])


def test_clipping_never_wraps():
    pcm = dsp.to_int16(np.array([2.0, -2.0, 1.0, -1.0], np.float32))
    assert pcm.tolist() == [32767, -32768, 32767, -32768]


def test_resize_keeps_recent_audio():
    rb = RingBuffer(seconds=30, rate=1000)
    x = ramp(20_000)
    rb.write(x)
    rb.resize(10)
    clip = rb.snapshot()
    assert clip.frames == 10_000
    assert np.array_equal(clip.pcm, dsp.to_int16(x[-10_000:]))


def test_reconfigure_rate_preserves_duration():
    rb = RingBuffer(seconds=20, rate=48000)
    t = np.arange(48000 * 2) / 48000
    sig = (0.5 * np.sin(2 * np.pi * 300 * t)).astype(np.float32)
    rb.write(np.stack([sig, sig], 1))
    rb.reconfigure(44100)
    assert rb.rate == 44100
    assert rb.buffered_seconds == pytest.approx(2.0, abs=0.01)


def test_peaks_track_level():
    rb = RingBuffer(seconds=10, rate=1000)
    rb.write(np.zeros((1000, 2), np.float32))
    loud = np.full((500, 2), 0.8, np.float32)
    rb.write(loud)
    peaks = rb.recent_peaks(2.0)
    assert len(peaks) == 200
    assert peaks[-10:].min() == pytest.approx(0.8, abs=1e-3)
    assert peaks[100:140].max() == 0.0


def test_replay_marks_map_into_clip_time():
    rb = RingBuffer(seconds=10, rate=1000)
    rb.write(np.zeros((2000, 2), np.float32))
    rb.begin_replay_mark()
    rb.write(np.zeros((1000, 2), np.float32))
    rb.end_replay_mark()
    rb.write(np.zeros((1000, 2), np.float32))
    clip = rb.snapshot()
    assert clip.replay_ranges == ((2.0, 3.0),)
    assert clip.overlaps_replay(2.5, 2.6) and not clip.overlaps_replay(0, 1.9)
    sub = clip.slice(1.0, 4.0)
    assert sub.replay_ranges == ((1.0, 2.0),)


def test_concurrent_writes_and_reads():
    rb = RingBuffer(seconds=10, rate=8000)
    stop = threading.Event()
    errors = []

    def writer():
        x = ramp(160)
        while not stop.is_set():
            rb.write(x)

    def reader():
        try:
            for _ in range(300):
                c = rb.snapshot(2)
                assert c.pcm.shape[1] == 2
                rb.recent_peaks(5)
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    w = threading.Thread(target=writer)
    w.start()
    reader()
    stop.set()
    w.join()
    assert not errors


def test_clip_slice_bounds():
    clip = Clip(np.zeros((1000, 2), np.int16), 100)
    assert clip.duration == 10
    assert clip.slice(-5, 3).duration == 3
    assert clip.slice(8, 50).duration == 2
    assert clip.slice(6, 2).is_empty
    assert clip.last(4).duration == 4


def test_resample_and_16k():
    t = np.arange(48000) / 48000
    sig = np.sin(2 * np.pi * 1000 * t).astype(np.float32)
    out = dsp.to_16k_mono(np.stack([sig, sig], 1), 48000)
    assert len(out) == 16000
    spec = np.abs(np.fft.rfft(out))
    assert abs(np.argmax(spec) - 1000) <= 1          # 1 kHz tone stays at 1 kHz
    noise = np.random.default_rng(1).standard_normal(48000).astype(np.float32)
    down = dsp.resample(noise, 48000, 16000)
    s = np.abs(np.fft.rfft(down))
    assert s[7900:8000].mean() < s[1000:2000].mean() * 0.5   # anti-aliasing low-pass applied


def test_clarity_boost_levels_quiet_speech_without_clipping():
    rng = np.random.default_rng(2)
    quiet = (0.01 * rng.standard_normal((48000, 2))).astype(np.float32)
    out = dsp.clarity_boost(quiet, 48000)
    assert dsp.rms_dbfs(out) > dsp.rms_dbfs(quiet) + 10
    assert np.max(np.abs(out)) <= 1.0
    loud = np.clip(0.9 * rng.standard_normal((48000, 2)), -1, 1).astype(np.float32)
    assert np.max(np.abs(dsp.clarity_boost(loud, 48000))) <= 1.0


@pytest.mark.parametrize("speed", [0.75, 1.25, 1.5])
def test_time_stretch_keeps_pitch_and_changes_length(speed):
    rate = 16000
    t = np.arange(rate * 2) / rate
    tone = (0.5 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)
    out = time_stretch(np.stack([tone, tone], 1), rate, speed)
    assert abs(len(out) - len(tone) / speed) < rate * 0.02
    mid = out[len(out) // 4: 3 * len(out) // 4, 0]
    spec = np.abs(np.fft.rfft(mid * np.hanning(len(mid))))
    freq = np.argmax(spec) * rate / len(mid)
    assert abs(freq - 440) < 6                       # pitch unchanged
    assert np.max(np.abs(out)) < 0.75                # no build-up from overlap-add


def test_time_stretch_short_and_invalid():
    assert len(time_stretch(np.zeros(100, np.float32), 16000, 0.75)) == 133
    with pytest.raises(ValueError):
        time_stretch(np.zeros(1000, np.float32), 16000, 3.0)
    x = np.ones(500, np.float32)
    assert np.array_equal(time_stretch(x, 16000, 1.0), x)


def test_peak_envelope():
    x = np.array([0, 1, -1, 0.5, -0.5, 0.2], np.float32)
    mins, maxs = dsp.peak_envelope(x, 3)
    assert maxs.tolist() == pytest.approx([1.0, 0.5, 0.2])
    assert mins.tolist() == pytest.approx([0.0, -1.0, -0.5])
    mins, maxs = dsp.peak_envelope(np.zeros(0, np.float32), 4)
    assert len(mins) == 4
    mins, maxs = dsp.peak_envelope(np.array([0.3], np.float32), 10)   # fewer samples than buckets
    assert maxs.max() == pytest.approx(0.3)
