"""An immutable piece of captured audio, cut from the memory buffer."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from . import dsp


@dataclass(frozen=True)
class Clip:
    pcm: np.ndarray                     # int16, shape (n, 2)
    rate: int
    captured_at: float = field(default_factory=time.time)   # wall-clock time of the clip's end
    replay_ranges: tuple[tuple[float, float], ...] = ()      # seconds within the clip containing our own replays

    @property
    def frames(self) -> int:
        return int(self.pcm.shape[0])

    @property
    def duration(self) -> float:
        return self.frames / float(self.rate) if self.rate else 0.0

    @property
    def is_empty(self) -> bool:
        return self.frames == 0

    def float_stereo(self) -> np.ndarray:
        return dsp.to_float(self.pcm)

    def float_mono(self) -> np.ndarray:
        return dsp.mono(self.float_stereo())

    def slice(self, start_s: float, end_s: float) -> "Clip":
        """Sub-clip between two times (seconds from the clip start), clamped to bounds."""
        start_s = max(0.0, min(start_s, self.duration))
        end_s = max(start_s, min(end_s, self.duration))
        a = int(round(start_s * self.rate))
        b = int(round(end_s * self.rate))
        ranges = []
        for r0, r1 in self.replay_ranges:
            lo, hi = max(r0, start_s), min(r1, end_s)
            if hi > lo:
                ranges.append((lo - start_s, hi - start_s))
        return Clip(
            pcm=self.pcm[a:b].copy(),
            rate=self.rate,
            captured_at=self.captured_at - (self.duration - end_s),
            replay_ranges=tuple(ranges),
        )

    def last(self, seconds: float) -> "Clip":
        return self.slice(max(0.0, self.duration - seconds), self.duration)

    def overlaps_replay(self, start_s: float = 0.0, end_s: float | None = None) -> bool:
        end_s = self.duration if end_s is None else end_s
        return any(min(r1, end_s) > max(r0, start_s) for r0, r1 in self.replay_ranges)

    def is_silent(self, threshold_dbfs: float = -60.0) -> bool:
        return self.is_empty or dsp.rms_dbfs(self.float_mono()) < threshold_dbfs
