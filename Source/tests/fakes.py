"""A fake PyAudioWPatch module that behaves like PortAudio's callback API.

Input streams pull audio from a "device" signal generator on a background thread;
output streams pull from the callback and record what was played.
"""

from __future__ import annotations

import threading
import time

import numpy as np

paFloat32 = 1
paWASAPI = 13
paContinue = 0
paComplete = 1


class FakeDeviceWorld:
    """Shared state the tests manipulate: devices, default device, failures, signal."""

    def __init__(self):
        self.devices = [
            {"index": 3, "name": "Speakers (Test Audio) [Loopback]", "maxInputChannels": 2,
             "defaultSampleRate": 48000.0, "isLoopbackDevice": True, "out": 1},
            {"index": 5, "name": "Headphones (USB) [Loopback]", "maxInputChannels": 2,
             "defaultSampleRate": 44100.0, "isLoopbackDevice": True, "out": 2},
            {"index": 7, "name": "Home Theater (HDMI) [Loopback]", "maxInputChannels": 6,
             "defaultSampleRate": 48000.0, "isLoopbackDevice": True, "out": 4},
        ]
        self.outputs = {1: "Speakers (Test Audio)", 2: "Headphones (USB)", 4: "Home Theater (HDMI)"}
        self.default_out = 1
        self.silent = False
        self.fail_open = 0            # number of upcoming opens that should fail
        self.kill_streams = False     # make active input streams stop (unplug)
        self.wasapi_missing = False
        self.played: list[np.ndarray] = []
        self.opens = 0
        self.terminates = 0
        self.freq = 440.0


WORLD = FakeDeviceWorld()


def reset_world() -> FakeDeviceWorld:
    global WORLD
    WORLD = FakeDeviceWorld()
    return WORLD


class _Stream:
    def __init__(self, world, rate, channels, input, output, callback, frames_per_buffer):
        self.world = world
        self.rate = rate
        self.channels = channels
        self.input = input
        self.output = output
        self.callback = callback
        self.fpb = frames_per_buffer or 512
        self._active = True
        self._closed = False
        self._t = 0
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        period = self.fpb / self.rate
        while self._active and not self._closed:
            if self.input:
                if self.world.kill_streams:
                    self._active = False
                    break
                if not self.world.silent:
                    n = self.fpb
                    t = (np.arange(n) + self._t) / self.rate
                    sig = (0.3 * np.sin(2 * np.pi * self.world.freq * t)).astype(np.float32)
                    frames = np.repeat(sig[:, None], self.channels, axis=1)
                    self._t += n
                    self.callback(frames.tobytes(), n, {}, 0)
            if self.output:
                data, flag = self.callback(None, self.fpb, {}, 0)
                arr = np.frombuffer(data, dtype=np.float32).reshape(-1, self.channels)
                self.world.played.append(arr.copy())
                if flag == paComplete:
                    self._active = False
                    break
            time.sleep(period / 4)   # run faster than real time to keep tests quick

    def is_active(self):
        return self._active and not self._closed

    def stop_stream(self):
        self._active = False

    def close(self):
        self._closed = True
        self._active = False


class PyAudio:
    def __init__(self):
        self.world = WORLD
        if self.world.wasapi_missing:
            pass

    def terminate(self):
        self.world.terminates += 1

    def get_host_api_info_by_type(self, t):
        if self.world.wasapi_missing:
            raise OSError("WASAPI not available")
        return {"index": 0, "defaultOutputDevice": self.world.default_out, "deviceCount": 10}

    def get_device_info_by_index(self, idx):
        for d in self.world.devices:
            if d["index"] == idx:
                return dict(d)
        if idx in self.world.outputs:
            return {"index": idx, "name": self.world.outputs[idx], "maxInputChannels": 0,
                    "maxOutputChannels": 2, "defaultSampleRate": 48000.0, "isLoopbackDevice": False}
        raise OSError("bad index")

    def get_default_output_device_info(self):
        return self.get_device_info_by_index(self.world.default_out)

    def get_loopback_device_info_generator(self):
        if self.world.wasapi_missing:
            return
        for d in self.world.devices:
            yield dict(d)

    def get_default_wasapi_loopback(self):
        if self.world.wasapi_missing:
            raise OSError("WASAPI not available")
        for d in self.world.devices:
            if d["out"] == self.world.default_out:
                return dict(d)
        raise LookupError("none")

    def open(self, format, channels, rate, input=False, output=False, input_device_index=None,
             output_device_index=None, frames_per_buffer=512, stream_callback=None, **kw):
        if self.world.fail_open > 0:
            self.world.fail_open -= 1
            raise OSError("Device unavailable [Errno -9996]")
        if input:
            dev = self.get_device_info_by_index(input_device_index)
            if channels > dev["maxInputChannels"]:
                raise OSError("Invalid number of channels [Errno -9998]")
        self.world.opens += 1
        return _Stream(self.world, rate, channels, input, output, stream_callback, frames_per_buffer)
