"""Replay of clips through the default output device.

* Speed changes keep the pitch (WSOLA) and the optional clarity boost is applied first.
* Preparation runs on a worker thread; playback is callback-driven so pause, resume,
  seek and stop are instant.
* While a replay plays, the RingBuffer marks that stretch of the live recording, because
  Windows loopback also hears the replay (the rewind panel shades those regions).
"""

from __future__ import annotations

import enum
import logging
import threading
import time
from typing import Callable, Optional

import numpy as np

from . import dsp
from .audio_backend import AudioSystem
from .clip import Clip
from .ring_buffer import RingBuffer
from .timestretch import time_stretch

log = logging.getLogger(__name__)


class PlayerState(str, enum.Enum):
    IDLE = "idle"
    PREPARING = "preparing"
    PLAYING = "playing"
    PAUSED = "paused"
    FINISHED = "finished"
    ERROR = "error"


class Player:
    def __init__(self, audio: AudioSystem, ring: Optional[RingBuffer] = None,
                 on_state: Optional[Callable[[PlayerState, str], None]] = None):
        self._audio = audio
        self._ring = ring
        self._on_state = on_state
        self._lock = threading.RLock()
        self._state = PlayerState.IDLE
        self._data: Optional[np.ndarray] = None     # prepared float32 (n, 2) at self._out_rate
        self._out_rate = 48000
        self._cursor = 0                              # frames of self._data already played
        self._clip_start = 0.0                        # clip time (s) where the prepared data begins
        self._speed = 1.0
        self._handle = None
        self._generation = 0
        self._marking = False
        self.last_error = ""

    # ------------------------------------------------------------ state
    @property
    def state(self) -> PlayerState:
        return self._state

    @property
    def is_active(self) -> bool:
        return self._state in (PlayerState.PREPARING, PlayerState.PLAYING, PlayerState.PAUSED)

    def position(self) -> float:
        """Current position in the source clip, in seconds."""
        with self._lock:
            if self._data is None:
                return self._clip_start
            return self._clip_start + (self._cursor / self._out_rate) * self._speed

    def _set_state(self, state: PlayerState, message: str = "") -> None:
        self._state = state
        if state in (PlayerState.PLAYING,):
            self._mark(True)
        elif state in (PlayerState.PAUSED, PlayerState.FINISHED, PlayerState.ERROR, PlayerState.IDLE):
            self._mark(False)
        if self._on_state is not None:
            try:
                self._on_state(state, message)
            except Exception:
                log.exception("player state callback failed")

    def _mark(self, on: bool) -> None:
        if self._ring is None or on == self._marking:
            return
        self._marking = on
        if on:
            self._ring.begin_replay_mark()
        else:
            self._ring.end_replay_mark()

    # ------------------------------------------------------------ control
    def play(self, clip: Clip, start: float = 0.0, end: Optional[float] = None,
             speed: float = 1.0, clarity: bool = False) -> None:
        """Start playing ``clip`` from ``start`` to ``end`` (seconds). Returns immediately."""
        self.stop()
        if clip.is_empty:
            self.last_error = "empty"
            self._set_state(PlayerState.ERROR, "empty")
            return
        end = clip.duration if end is None else end
        part = clip.slice(start, end)
        if part.frames < int(0.05 * part.rate):
            self.last_error = "empty"
            self._set_state(PlayerState.ERROR, "empty")
            return
        with self._lock:
            self._generation += 1
            gen = self._generation
            self._clip_start = max(0.0, start)
            self._speed = speed
            self._cursor = 0
            self._data = None
        self._set_state(PlayerState.PREPARING)
        threading.Thread(target=self._prepare_and_start, args=(gen, part, speed, clarity),
                         name="replay-prepare", daemon=True).start()

    def _prepare_and_start(self, gen: int, part: Clip, speed: float, clarity: bool) -> None:
        try:
            audio = part.float_stereo()
            if clarity:
                audio = dsp.clarity_boost(audio, part.rate)
            if abs(speed - 1.0) > 1e-3:
                audio = time_stretch(audio, part.rate, speed)
            dev_index, dev_rate = self._audio.default_output()
            if dev_rate != part.rate:
                audio = dsp.resample(audio, part.rate, dev_rate)
            audio = np.ascontiguousarray(np.clip(audio, -1.0, 1.0), dtype=np.float32)
            # 20 ms fades avoid clicks at the cut points
            fade = min(len(audio) // 4, int(0.02 * dev_rate))
            if fade > 0:
                ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
                audio[:fade] *= ramp
                audio[-fade:] *= ramp[::-1]
            with self._lock:
                if gen != self._generation:
                    return
                self._data = audio
                self._out_rate = dev_rate
                self._cursor = 0
                self._handle = self._audio.open_output(dev_index, dev_rate, 2, self._callback)
            self._set_state(PlayerState.PLAYING)
        except Exception as exc:
            log.warning("Replay failed: %s", exc)
            with self._lock:
                if gen != self._generation:
                    return
                self._data = None
            self.last_error = str(exc) or exc.__class__.__name__
            self._set_state(PlayerState.ERROR, self.last_error)

    def _callback(self, in_data, frame_count, time_info, status_flags):
        with self._lock:
            data = self._data
            if data is None or self._state is PlayerState.PAUSED:
                return (np.zeros((frame_count, 2), np.float32).tobytes(), self._audio.continue_flag)
            a = self._cursor
            b = min(len(data), a + frame_count)
            chunk = data[a:b]
            self._cursor = b
            finished = b >= len(data)
        if len(chunk) < frame_count:
            chunk = np.concatenate((chunk, np.zeros((frame_count - len(chunk), 2), np.float32)))
        if finished:
            threading.Thread(target=self._finish, args=(self._generation,), daemon=True).start()
            return (chunk.tobytes(), self._audio.complete_flag)
        return (chunk.tobytes(), self._audio.continue_flag)

    def _finish(self, gen: int) -> None:
        time.sleep(0.15)   # let the device drain the last buffer
        with self._lock:
            if gen != self._generation:
                return
            handle, self._handle = self._handle, None
        if handle is not None:
            handle.close()
        self._set_state(PlayerState.FINISHED)

    def seek(self, clip_time: float) -> bool:
        """Jump within the prepared range; returns False if outside it."""
        with self._lock:
            if self._data is None:
                return False
            offset = (clip_time - self._clip_start) / self._speed
            frame = int(round(offset * self._out_rate))
            if frame < 0 or frame >= len(self._data):
                return False
            self._cursor = frame
            return True

    def pause(self) -> None:
        if self._state is PlayerState.PLAYING:
            self._set_state(PlayerState.PAUSED)

    def resume(self) -> None:
        if self._state is PlayerState.PAUSED:
            self._set_state(PlayerState.PLAYING)

    def toggle_pause(self) -> None:
        if self._state is PlayerState.PLAYING:
            self.pause()
        elif self._state is PlayerState.PAUSED:
            self.resume()

    def stop(self) -> None:
        with self._lock:
            self._generation += 1
            handle, self._handle = self._handle, None
            self._data = None
            self._cursor = 0
        if handle is not None:
            handle.close()
        if self._state is not PlayerState.IDLE:
            self._set_state(PlayerState.IDLE)
