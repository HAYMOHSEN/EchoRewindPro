"""Pitch-preserving speed change (WSOLA).

Version 1 changed the playback sample rate, which made slowed-down speech sound deep and
sped-up speech sound squeaky. WSOLA keeps voices natural: it overlaps short windows of
the original audio, choosing each window position so the waveform continues smoothly.
"""

from __future__ import annotations

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view


def time_stretch(x: np.ndarray, rate: int, speed: float) -> np.ndarray:
    """Return audio that plays ``speed`` times faster (0.5-2.0) at the same pitch.

    ``x`` is float32, shape (n,) or (n, channels).
    """
    arr = np.asarray(x, dtype=np.float32)
    if not 0.5 <= speed <= 2.0:
        raise ValueError("speed must be between 0.5 and 2.0")
    if abs(speed - 1.0) < 1e-3 or len(arr) == 0:
        return arr.copy()
    two_d = arr.ndim == 2
    cols = arr if two_d else arr[:, None]
    n, ch = cols.shape

    frame = max(64, int(0.030 * rate))          # 30 ms analysis window
    frame -= frame % 2
    hop_out = frame // 2                        # 50 % overlap; Hann windows sum to 1
    hop_in = hop_out * speed
    tol = max(8, int(0.010 * rate))             # search +-10 ms for the best continuation
    if n < frame + 2 * tol + hop_out:
        # Too short to stretch meaningfully; fall back to plain resampling of the time axis.
        n_out = max(1, int(round(n / speed)))
        t = np.linspace(0, n - 1, n_out)
        out = np.stack([np.interp(t, np.arange(n), cols[:, c]) for c in range(ch)], axis=1)
        return (out if two_d else out[:, 0]).astype(np.float32)

    window = (0.5 - 0.5 * np.cos(2 * np.pi * np.arange(frame) / frame)).astype(np.float32)

    # Search on a decimated mono copy (about 8 kHz) to keep the search cheap.
    dec = max(1, rate // 8000)
    mono = cols.mean(axis=1)
    if dec > 1:
        usable = (len(mono) // dec) * dec
        mono_ds = mono[:usable].reshape(-1, dec).mean(axis=1)
    else:
        mono_ds = mono
    frame_ds = max(8, frame // dec)

    n_out = int(np.ceil(n / speed))
    out = np.zeros((n_out + frame, ch), dtype=np.float32)
    norm = np.zeros(n_out + frame, dtype=np.float32)

    k = 0
    prev_in = 0
    max_start = n - frame
    while True:
        out_pos = k * hop_out
        nominal = int(round(k * hop_in))
        if nominal > max_start or out_pos >= n_out:
            break
        if k == 0:
            in_pos = 0
        else:
            # The ideal next window continues the previous one by hop_out samples.
            natural = prev_in + hop_out
            lo = max(0, nominal - tol)
            hi = min(max_start, nominal + tol)
            if natural + frame <= n and hi > lo:
                t0 = natural // dec
                target = mono_ds[t0:t0 + frame_ds]
                c0 = lo // dec
                c1 = min(len(mono_ds) - frame_ds, hi // dec)
                if len(target) == frame_ds and c1 > c0:
                    cand = sliding_window_view(mono_ds[c0:c1 + frame_ds], frame_ds)[: c1 - c0 + 1]
                    num = cand @ target
                    den = np.sqrt(np.einsum("ij,ij->i", cand, cand)) + 1e-9
                    best = int(np.argmax(num / den))
                    in_pos = min(max_start, max(0, (c0 + best) * dec))
                else:
                    in_pos = min(max_start, nominal)
            else:
                in_pos = min(max_start, nominal)
        seg = cols[in_pos:in_pos + frame]
        out[out_pos:out_pos + frame] += seg * window[:, None]
        norm[out_pos:out_pos + frame] += window
        prev_in = in_pos
        k += 1

    norm = np.where(norm < 1e-3, 1.0, norm)
    out /= norm[:, None]
    out = out[:n_out]
    return out if two_d else out[:, 0]
