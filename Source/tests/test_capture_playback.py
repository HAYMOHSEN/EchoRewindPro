import time

import numpy as np
import pytest

import fakes
from echorewind.core.audio_backend import AudioSystem
from echorewind.core.capture import CaptureState, LoopbackCapture
from echorewind.core.clip import Clip
from echorewind.core.playback import Player, PlayerState
from echorewind.core.ring_buffer import RingBuffer


def wait_for(cond, timeout=6.0, step=0.02):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(step)
    return False


@pytest.fixture
def world():
    return fakes.reset_world()


@pytest.fixture
def audio(world):
    return AudioSystem(module=fakes)


def make_capture(audio, ring, statuses=None):
    cap = LoopbackCapture(ring, audio, on_status=(statuses.append if statuses is not None else None))
    cap.TICK = 0.02
    return cap


def test_captures_default_device(world, audio):
    ring = RingBuffer(30, 48000)
    statuses = []
    cap = make_capture(audio, ring, statuses)
    cap.start()
    try:
        assert wait_for(lambda: ring.buffered_seconds > 0.5)
        st = cap.status
        assert st.state is CaptureState.LISTENING and st.device == "Speakers (Test Audio)"
        assert st.rate == 48000
        clip = ring.snapshot(0.2)
        assert np.abs(clip.float_mono()).max() > 0.2     # the fake device's tone arrived
    finally:
        cap.stop()
    assert cap.status.state is CaptureState.STOPPED


def test_surround_device_is_downmixed(world, audio):
    world.default_out = 4
    ring = RingBuffer(30, 48000)
    cap = make_capture(audio, ring)
    cap.start()
    try:
        assert wait_for(lambda: ring.buffered_seconds > 0.3)
        assert cap.status.channels == 6
    finally:
        cap.stop()


def test_retries_until_device_opens(world, audio):
    world.fail_open = 2
    ring = RingBuffer(30, 48000)
    statuses = []
    cap = make_capture(audio, ring, statuses)
    cap.start()
    try:
        assert wait_for(lambda: cap.status.state is CaptureState.LISTENING, timeout=10)
        assert any(s.state is CaptureState.UNAVAILABLE for s in statuses)
    finally:
        cap.stop()


def test_no_wasapi_reports_unavailable_without_crashing(world, audio):
    world.wasapi_missing = True
    ring = RingBuffer(30, 48000)
    cap = make_capture(audio, ring)
    cap.start()
    try:
        assert wait_for(lambda: cap.status.state is CaptureState.UNAVAILABLE)
        assert ring.buffered_seconds == 0
    finally:
        cap.stop()


def test_reopens_after_unplug(world, audio):
    ring = RingBuffer(30, 48000)
    cap = make_capture(audio, ring)
    cap.start()
    try:
        assert wait_for(lambda: cap.status.state is CaptureState.LISTENING)
        opens = world.opens
        world.kill_streams = True
        time.sleep(0.2)
        world.kill_streams = False
        assert wait_for(lambda: world.opens > opens and cap.status.state is CaptureState.LISTENING, timeout=8)
    finally:
        cap.stop()


def test_follows_default_device_after_silence(world, audio):
    ring = RingBuffer(30, 48000)
    cap = make_capture(audio, ring)
    cap.SILENCE_BEFORE_DEVICE_CHECK = 0.2
    cap.DEVICE_CHECK_INTERVAL = 0.2
    cap.start()
    try:
        assert wait_for(lambda: cap.status.device == "Speakers (Test Audio)")
        world.silent = True
        world.default_out = 2                      # headphones plugged in
        assert wait_for(lambda: cap.status.device == "Headphones (USB)", timeout=8)
        assert ring.rate == 44100                  # buffer converted to the new device rate
        world.silent = False
        assert wait_for(lambda: ring.seconds_since_write < 0.2)
    finally:
        cap.stop()


def test_preferred_device_and_pause(world, audio):
    ring = RingBuffer(30, 48000)
    cap = make_capture(audio, ring)
    cap.start()
    try:
        cap.set_preferred_device("Home Theater (HDMI)")
        assert wait_for(lambda: cap.status.device == "Home Theater (HDMI)")
        cap.pause()
        assert wait_for(lambda: cap.status.state is CaptureState.PAUSED)
        n = ring.total_frames
        time.sleep(0.2)
        assert ring.total_frames == n               # nothing recorded while paused
        cap.resume()
        assert wait_for(lambda: ring.total_frames > n)
        names = [d.name for d in cap.list_devices()]
        assert names == ["Speakers (Test Audio)", "Headphones (USB)", "Home Theater (HDMI)"]
    finally:
        cap.stop()


def tone_clip(seconds=1.0, rate=48000):
    t = np.arange(int(seconds * rate)) / rate
    s = (0.5 * np.sin(2 * np.pi * 330 * t)).astype(np.float32)
    pcm = (np.stack([s, s], 1) * 32767).astype(np.int16)
    return Clip(pcm, rate)


def test_player_plays_whole_clip_and_marks_replay(world, audio):
    ring = RingBuffer(30, 48000)
    states = []
    player = Player(audio, ring, on_state=lambda s, m: states.append(s))
    clip = tone_clip(0.5)
    ring.write(np.zeros((480, 2), np.float32))
    player.play(clip)
    assert wait_for(lambda: player.state is PlayerState.PLAYING, timeout=8)
    ring.write(np.zeros((4800, 2), np.float32))          # live capture continues during the replay
    assert wait_for(lambda: player.state is PlayerState.FINISHED, timeout=8)
    played = np.concatenate(world.played)
    assert len(played) >= clip.frames
    assert np.abs(played).max() > 0.3
    assert PlayerState.PREPARING in states and PlayerState.PLAYING in states
    ring.write(np.zeros((480, 2), np.float32))
    ranges = ring.snapshot().replay_ranges        # live buffer knows a replay happened
    assert len(ranges) == 1 and ranges[0] == pytest.approx((0.01, 0.11), abs=1e-6)


def test_player_speed_changes_length_not_pitch(world, audio):
    player = Player(audio)
    clip = tone_clip(1.0)
    player.play(clip, speed=0.75)
    assert wait_for(lambda: player.state is PlayerState.FINISHED, timeout=10)
    played = np.concatenate(world.played)
    nonzero = np.flatnonzero(np.abs(played[:, 0]) > 1e-4)
    duration = (nonzero[-1] - nonzero[0]) / 48000
    assert duration == pytest.approx(1.0 / 0.75, abs=0.06)


def test_player_stop_pause_seek(world, audio):
    player = Player(audio)
    clip = tone_clip(3.0)
    player.play(clip, start=1.0)
    assert wait_for(lambda: player.state is PlayerState.PLAYING)
    player.pause()
    assert player.state is PlayerState.PAUSED
    pos = player.position()
    time.sleep(0.1)
    assert player.position() == pytest.approx(pos)
    assert player.seek(2.0)
    assert player.position() == pytest.approx(2.0, abs=0.01)
    assert not player.seek(0.5)                   # before the prepared range
    player.resume()
    player.stop()
    assert player.state is PlayerState.IDLE


def test_player_handles_empty_and_device_errors(world, audio):
    player = Player(audio)
    player.play(Clip(np.zeros((0, 2), np.int16), 48000))
    assert player.state is PlayerState.ERROR
    world.fail_open = 1
    player.play(tone_clip(0.5))
    assert wait_for(lambda: player.state is PlayerState.ERROR)
    assert "unavailable" in player.last_error.lower()
