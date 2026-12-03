"""Small, dependency-free audio helpers (numpy only)."""

from __future__ import annotations

import numpy as np

INT16_SCALE = 32768.0


def to_float(pcm: np.ndarray) -> np.ndarray:
    """int16 -> float32 in [-1, 1)."""
    return pcm.astype(np.float32) / INT16_SCALE


def to_int16(x: np.ndarray) -> np.ndarray:
    """float -> int16 with clipping (no wrap-around)."""
    y = np.clip(np.asarray(x, dtype=np.float32), -1.0, 32767.0 / INT16_SCALE)
    return np.round(y * INT16_SCALE).astype(np.int16)


def downmix_to_stereo(frames: np.ndarray) -> np.ndarray:
    """Any channel layout -> stereo float32.

    Windows orders surround channels FL, FR, FC, LFE, BL, BR, SL, SR. Dialogue usually
    sits in the centre channel, so it is folded into both sides rather than dropped.
    """
    x = np.asarray(frames, dtype=np.float32)
    if x.ndim == 1:
        x = x[:, None]
    n, ch = x.shape
    if ch == 2:
        return x
    if ch == 1:
        return np.repeat(x, 2, axis=1)
    c = 0.70710677
    left = x[:, 0].copy()
    right = x[:, 1].copy()
    weight = 1.0
    if ch == 4:                      # quad: FL FR BL BR
        pairs, centre = [(2, 3)], None
    elif ch == 5:                    # 5.0: FL FR FC BL BR
        pairs, centre = [(3, 4)], 2
    elif ch >= 6:                    # 5.1 / 7.1: FL FR FC LFE BL BR [SL SR]; LFE left out
        pairs = [(i, i + 1) for i in range(4, ch - 1, 2)]
        centre = 2
    else:                            # 3: FL FR FC
        pairs, centre = [], 2
    if centre is not None:
        left += c * x[:, centre]
        right += c * x[:, centre]
        weight += c * c
    for li, ri in pairs:
        left += c * x[:, li]
        right += c * x[:, ri]
        weight += c * c
    # Power-preserving normalisation keeps dialogue at a natural level; int16 conversion clips safely.
    out = np.stack([left, right], axis=1) / np.sqrt(weight)
    return out.astype(np.float32)


def mono(x: np.ndarray) -> np.ndarray:
    x = np.asarray(x, dtype=np.float32)
    return x if x.ndim == 1 else x.mean(axis=1, dtype=np.float32)


def lowpass_fft(x: np.ndarray, rate: int, cutoff_hz: float) -> np.ndarray:
    """Zero-phase brick-wall low-pass with a short cosine transition (1-D)."""
    n = len(x)
    if n < 8 or cutoff_hz >= rate / 2:
        return x.astype(np.float32, copy=False)
    spec = np.fft.rfft(x.astype(np.float32))
    freqs = np.fft.rfftfreq(n, d=1.0 / rate)
    width = max(50.0, cutoff_hz * 0.06)
    gain = np.clip((cutoff_hz - freqs) / width + 0.5, 0.0, 1.0)
    gain = 0.5 - 0.5 * np.cos(np.pi * gain)
    return np.fft.irfft(spec * gain, n=n).astype(np.float32)


def resample(x: np.ndarray, src_rate: int, dst_rate: int) -> np.ndarray:
    """Band-limited resampling along axis 0 (works for 1-D or 2-D arrays)."""
    if src_rate == dst_rate or len(x) == 0:
        return np.asarray(x, dtype=np.float32)
    arr = np.asarray(x, dtype=np.float32)
    two_d = arr.ndim == 2
    cols = arr if two_d else arr[:, None]
    n_out = max(1, int(round(len(arr) * dst_rate / src_rate)))
    t_out = np.arange(n_out, dtype=np.float64) * (src_rate / dst_rate)
    t_in = np.arange(len(arr), dtype=np.float64)
    out = np.empty((n_out, cols.shape[1]), dtype=np.float32)
    for c in range(cols.shape[1]):
        ch = cols[:, c]
        if dst_rate < src_rate:
            ch = lowpass_fft(ch, src_rate, 0.45 * dst_rate)
        out[:, c] = np.interp(t_out, t_in, ch).astype(np.float32)
    return out if two_d else out[:, 0]


def to_16k_mono(x: np.ndarray, rate: int) -> np.ndarray:
    return resample(mono(x), rate, 16000)


def rms_dbfs(x: np.ndarray) -> float:
    if x.size == 0:
        return -120.0
    r = float(np.sqrt(np.mean(np.square(x, dtype=np.float64))))
    return 20.0 * np.log10(max(r, 1e-6))


def peak_envelope(x_mono: np.ndarray, buckets: int) -> tuple[np.ndarray, np.ndarray]:
    """Min/max per bucket for drawing a waveform."""
    buckets = max(1, int(buckets))
    n = len(x_mono)
    if n == 0:
        z = np.zeros(buckets, dtype=np.float32)
        return z, z
    edges = np.linspace(0, n, buckets + 1).astype(np.int64)
    edges[-1] = n
    mins = np.zeros(buckets, dtype=np.float32)
    maxs = np.zeros(buckets, dtype=np.float32)
    valid = edges[1:] > edges[:-1]
    if valid.any():
        idx = edges[:-1][valid]
        mins[valid] = np.minimum.reduceat(x_mono, idx)
        maxs[valid] = np.maximum.reduceat(x_mono, idx)
    return mins, maxs


def clarity_boost(x: np.ndarray, rate: int) -> np.ndarray:
    """Make quiet or muffled speech easier to follow.

    High-pass at ~90 Hz (rumble), gentle presence lift around 1.5-4 kHz, then level the
    clip to about -20 dBFS RMS with a soft limiter so nothing clips.
    """
    arr = np.asarray(x, dtype=np.float32)
    two_d = arr.ndim == 2
    cols = arr if two_d else arr[:, None]
    n = len(cols)
    if n < 64:
        return arr.copy()
    freqs = np.fft.rfftfreq(n, d=1.0 / rate)
    hp = np.clip((freqs - 60.0) / 60.0, 0.0, 1.0)
    presence = 1.0 + 0.6 * np.exp(-0.5 * ((freqs - 2600.0) / 1100.0) ** 2)   # about +4 dB
    air_cut = np.where(freqs > 9000.0, 0.8, 1.0)
    shape = (hp * presence * air_cut).astype(np.float32)
    out = np.empty_like(cols)
    for c in range(cols.shape[1]):
        out[:, c] = np.fft.irfft(np.fft.rfft(cols[:, c]) * shape, n=n).astype(np.float32)
    level = rms_dbfs(out)
    if level > -60.0:
        gain = 10 ** ((-20.0 - level) / 20.0)
        gain = min(gain, 10 ** (24 / 20))      # never more than +24 dB
        out *= gain
    out = soft_limit(out)
    return out if two_d else out[:, 0]


def soft_limit(x: np.ndarray, threshold: float = 0.89) -> np.ndarray:
    """Transparent below the threshold, smooth tanh knee above it, ceiling 1.0."""
    y = np.asarray(x, dtype=np.float32).copy()
    over = np.abs(y) > threshold
    if over.any():
        head = 1.0 - threshold
        s = np.sign(y[over])
        y[over] = s * (threshold + head * np.tanh((np.abs(y[over]) - threshold) / head))
    return y
