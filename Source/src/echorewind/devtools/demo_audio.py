"""Developer-only stand-in for PortAudio, used to run the UI on machines without Windows
loopback audio (automated UI tests and the screenshot generator).

It is *not* part of release builds: the build script leaves the devtools package out,
and it is only activated when the ECHOREWIND_DEMO_AUDIO environment variable names WAV
files. The "loopback device" plays those files in real time, in a loop, through the
same capture code path the real device uses.
"""

from __future__ import annotations

import threading
import time
import types
import wave
from pathlib import Path

import numpy as np

paFloat32 = 1
paWASAPI = 13
paContinue = 0
paComplete = 1


def _load(paths: list[Path], rate: int = 48000) -> np.ndarray:
    from ..core import dsp
    parts = []
    for p in paths:
        with wave.open(str(p)) as w:
            sr, ch = w.getframerate(), w.getnchannels()
            x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
            x = x.reshape(-1, ch)
        x = dsp.downmix_to_stereo(x)
        if sr != rate:
            x = dsp.resample(x, sr, rate)
        parts.append(x)
        parts.append(np.zeros((int(rate * 1.2), 2), np.float32))
    return np.concatenate(parts) if parts else np.zeros((rate, 2), np.float32)


class _Stream:
    def __init__(self, owner, rate, channels, input, output, callback, fpb):
        self.owner, self.rate, self.channels = owner, rate, channels
        self.input, self.output, self.callback, self.fpb = input, output, callback, fpb or 960
        self._active = True
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        period = self.fpb / self.rate
        next_t = time.monotonic()
        while self._active:
            if self.input:
                data = self.owner.next_chunk(self.fpb)
                self.callback(data.astype(np.float32).tobytes(), self.fpb, {}, 0)
            if self.output:
                _, flag = self.callback(None, self.fpb, {}, 0)
                if flag == paComplete:
                    self._active = False
                    break
            next_t += period
            time.sleep(max(0.0, next_t - time.monotonic()))

    def is_active(self):
        return self._active

    def stop_stream(self):
        self._active = False

    def close(self):
        self._active = False


class _PyAudio:
    def __init__(self, owner):
        self.owner = owner

    def terminate(self):
        pass

    def get_host_api_info_by_type(self, t):
        return {"index": 0, "defaultOutputDevice": 1, "deviceCount": 2}

    def get_device_info_by_index(self, idx):
        if idx == 1:
            return {"index": 1, "name": "Speakers (High Definition Audio Device)", "maxInputChannels": 0, "maxOutputChannels": 2,
                    "defaultSampleRate": 48000.0, "isLoopbackDevice": False}
        return dict(self.owner.loopback)

    def get_default_output_device_info(self):
        return self.get_device_info_by_index(1)

    def get_loopback_device_info_generator(self):
        yield dict(self.owner.loopback)

    def get_default_wasapi_loopback(self):
        return dict(self.owner.loopback)

    def open(self, format, channels, rate, input=False, output=False, input_device_index=None,
             output_device_index=None, frames_per_buffer=960, stream_callback=None, **kw):
        return _Stream(self.owner, rate, channels, input, output, stream_callback, frames_per_buffer)


class _Owner:
    def __init__(self, paths: list[Path]):
        self.audio = _load(paths)
        self.pos = 0
        self.lock = threading.Lock()
        self.loopback = {"index": 2, "name": "Speakers (High Definition Audio Device) [Loopback]", "maxInputChannels": 2,
                         "defaultSampleRate": 48000.0, "isLoopbackDevice": True}

    def next_chunk(self, n: int) -> np.ndarray:
        with self.lock:
            out = np.empty((n, 2), np.float32)
            filled = 0
            while filled < n:
                take = min(n - filled, len(self.audio) - self.pos)
                out[filled:filled + take] = self.audio[self.pos:self.pos + take]
                filled += take
                self.pos = (self.pos + take) % len(self.audio)
            return out

    def prefill(self, ring, seconds: float) -> None:
        """Put the last ``seconds`` of the demo programme into the buffer at once."""
        frames = int(seconds * 48000)
        reps = int(np.ceil(frames / len(self.audio))) + 1
        data = np.tile(self.audio, (reps, 1))[:frames]
        self.pos = frames % len(self.audio)
        ring.write(data)


def module(spec: str):
    paths = [Path(p) for p in spec.split(";") if p.strip()]
    owner = _Owner(paths)
    mod = types.SimpleNamespace(PyAudio=lambda: _PyAudio(owner), paFloat32=paFloat32, paWASAPI=paWASAPI,
                                paContinue=paContinue, paComplete=paComplete, owner=owner)
    return mod
