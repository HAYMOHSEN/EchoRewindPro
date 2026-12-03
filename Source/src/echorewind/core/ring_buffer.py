"""Memory-only circular audio buffer.

The most recent minutes of system sound are kept here and nowhere else: nothing in this
module touches the disk. Audio is stored as 16-bit stereo (half the memory of float32,
indistinguishable for speech), and a 10 ms peak envelope is kept alongside it so the
live waveform can be drawn without scanning the audio.
"""

from __future__ import annotations

import threading
import time
from collections import deque

import numpy as np

from . import dsp
from .clip import Clip

CHANNELS = 2


class RingBuffer:
    def __init__(self, seconds: float, rate: int = 48000):
        if rate < 1000 or rate > 384000:
            raise ValueError("unsupported sample rate")
        self._lock = threading.Lock()
        self._rate = int(rate)
        self._seconds = max(10.0, float(seconds))
        self._alloc()
        self._replays: deque[list[int]] = deque(maxlen=256)    # [start_total, end_total or -1]
        self._level_db = -120.0
        self._last_write = 0.0                                # time.monotonic() of the last write

    # ----------------------------------------------------------- internal
    def _alloc(self) -> None:
        self._capacity = int(round(self._seconds * self._rate))
        self._buf = np.zeros((self._capacity, CHANNELS), dtype=np.int16)
        self._block = max(1, self._rate // 100)               # 10 ms
        self._peaks = np.zeros(self._capacity // self._block + 1, dtype=np.float32)
        self._pos = 0              # next write index
        self._total = 0            # frames ever written (monotonic counter)
        self._partial_peak = 0.0
        self._partial_count = 0

    # ----------------------------------------------------------- properties
    @property
    def rate(self) -> int:
        return self._rate

    @property
    def capacity_seconds(self) -> float:
        return self._capacity / self._rate

    @property
    def buffered_seconds(self) -> float:
        with self._lock:
            return min(self._total, self._capacity) / self._rate

    @property
    def total_frames(self) -> int:
        with self._lock:
            return self._total

    @property
    def ram_bytes(self) -> int:
        return int(self._buf.nbytes + self._peaks.nbytes)

    @property
    def level_db(self) -> float:
        with self._lock:
            return self._level_db

    @property
    def seconds_since_write(self) -> float:
        with self._lock:
            if self._last_write == 0.0:
                return float("inf")
            return time.monotonic() - self._last_write

    # ----------------------------------------------------------- writing
    def write(self, frames: np.ndarray) -> None:
        """Append float32 audio of shape (n, 2) (or (n,) mono) recorded at ``rate``."""
        x = np.asarray(frames, dtype=np.float32)
        if x.size == 0:
            return
        if x.ndim == 1 or x.shape[1] != CHANNELS:
            x = dsp.downmix_to_stereo(x)
        pcm = dsp.to_int16(x)
        n = len(pcm)
        absx = np.abs(x).max(axis=1)
        level = dsp.rms_dbfs(x)
        with self._lock:
            if n >= self._capacity:
                pcm = pcm[-self._capacity:]
                absx = absx[-self._capacity:]
                skipped = n - self._capacity
                self._advance_peaks(np.zeros(0, np.float32))   # keep block alignment simple
                self._buf[:] = pcm
                self._pos = 0
                self._total += skipped
                self._write_peaks(absx)
                self._total += self._capacity
            else:
                end = self._pos + n
                if end <= self._capacity:
                    self._buf[self._pos:end] = pcm
                else:
                    first = self._capacity - self._pos
                    self._buf[self._pos:] = pcm[:first]
                    self._buf[: n - first] = pcm[first:]
                self._pos = end % self._capacity
                self._write_peaks(absx)
                self._total += n
            self._level_db = level
            self._last_write = time.monotonic()

    def _advance_peaks(self, _unused) -> None:
        self._partial_peak = 0.0
        self._partial_count = 0

    def _write_peaks(self, absx: np.ndarray) -> None:
        """Fold per-frame peaks into 10 ms blocks indexed by absolute block number."""
        i = 0
        n = len(absx)
        total = self._total
        while i < n:
            take = min(self._block - self._partial_count, n - i)
            self._partial_peak = max(self._partial_peak, float(absx[i:i + take].max()))
            self._partial_count += take
            i += take
            if self._partial_count >= self._block:
                block_index = (total + i - 1) // self._block
                self._peaks[block_index % len(self._peaks)] = self._partial_peak
                self._partial_peak = 0.0
                self._partial_count = 0

    # ----------------------------------------------------------- replay marks
    def begin_replay_mark(self) -> None:
        with self._lock:
            self._replays.append([self._total, -1])

    def end_replay_mark(self) -> None:
        with self._lock:
            if self._replays and self._replays[-1][1] == -1:
                self._replays[-1][1] = self._total

    # ----------------------------------------------------------- reading
    def snapshot(self, seconds: float | None = None) -> Clip:
        """Copy the most recent ``seconds`` (default: everything) into an immutable Clip."""
        with self._lock:
            available = min(self._total, self._capacity)
            want = available if seconds is None else min(available, int(round(max(0.0, seconds) * self._rate)))
            if want <= 0:
                return Clip(np.zeros((0, CHANNELS), np.int16), self._rate)
            start = (self._pos - want) % self._capacity
            if start < self._pos:
                data = self._buf[start:self._pos].copy()
            else:
                data = np.concatenate((self._buf[start:], self._buf[: self._pos]))
            clip_start_total = self._total - want
            ranges = []
            for r0, r1 in self._replays:
                r1 = self._total if r1 == -1 else r1
                lo, hi = max(r0, clip_start_total), min(r1, self._total)
                if hi > lo:
                    ranges.append(((lo - clip_start_total) / self._rate, (hi - clip_start_total) / self._rate))
            return Clip(pcm=data, rate=self._rate, captured_at=time.time(), replay_ranges=tuple(ranges))

    def recent_peaks(self, seconds: float) -> np.ndarray:
        """Peak values (0..1) for the last ``seconds``, one per 10 ms, oldest first.

        Positions with no audio yet are zero.
        """
        with self._lock:
            count = int(seconds * 100)
            out = np.zeros(count, dtype=np.float32)
            complete_blocks = self._total // self._block
            have = min(complete_blocks, count, len(self._peaks) - 1)
            if have <= 0:
                return out
            idx = (np.arange(complete_blocks - have, complete_blocks)) % len(self._peaks)
            out[count - have:] = self._peaks[idx]
            return out

    # ----------------------------------------------------------- management
    def clear(self) -> None:
        with self._lock:
            self._buf.fill(0)
            self._peaks.fill(0)
            self._pos = 0
            self._total = 0
            self._partial_peak = 0.0
            self._partial_count = 0
            self._replays.clear()
            self._level_db = -120.0

    def resize(self, seconds: float) -> None:
        """Change the length, keeping the most recent audio that still fits."""
        seconds = max(10.0, float(seconds))
        keep = self.snapshot(seconds)
        with self._lock:
            self._seconds = seconds
            self._alloc()
            self._replays.clear()
        if not keep.is_empty:
            self.write(keep.float_stereo())

    def reconfigure(self, rate: int) -> None:
        """Switch sample rate (e.g. the user changed output device), converting what is kept."""
        rate = int(rate)
        if rate == self._rate:
            return
        keep = self.snapshot()
        with self._lock:
            self._rate = rate
            self._alloc()
            self._replays.clear()
        if not keep.is_empty:
            self.write(dsp.resample(keep.float_stereo(), keep.rate, rate))
