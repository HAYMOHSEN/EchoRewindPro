"""Thin wrapper around PortAudio (PyAudioWPatch) for WASAPI loopback capture and playback.

All PortAudio access goes through one ``AudioSystem`` so device lists can be refreshed
safely (PortAudio only re-scans devices after a full terminate/initialise, which must
never happen while a stream is open).
"""

from __future__ import annotations

import logging
import sys
import threading
from dataclasses import dataclass
from typing import Callable, Optional

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DeviceInfo:
    index: int
    name: str           # output device name as Windows shows it (without "[Loopback]")
    channels: int
    rate: int
    is_default: bool


class AudioUnavailable(RuntimeError):
    """Raised when no usable audio API or device exists."""


class Stream:
    """Interface of an open stream (implemented by PortAudio streams and test fakes)."""

    def is_active(self) -> bool: ...
    def close(self) -> None: ...


class AudioSystem:
    """Owns the PortAudio instance. Thread-safe."""

    def __init__(self, module=None):
        self._lock = threading.RLock()
        self._mod = module
        self._pa = None
        self._open_streams = 0
        self.last_error: str = ""

    # ------------------------------------------------------------ lifecycle
    def _module(self):
        if self._mod is None:
            if sys.platform != "win32":
                raise AudioUnavailable("System-sound capture needs Windows (WASAPI).")
            try:
                import pyaudiowpatch  # type: ignore
            except Exception as exc:  # pragma: no cover - only on broken installs
                raise AudioUnavailable(f"Audio library missing: {exc}") from exc
            self._mod = pyaudiowpatch
        return self._mod

    def _instance(self):
        with self._lock:
            if self._pa is None:
                self._pa = self._module().PyAudio()
            return self._pa

    def refresh(self) -> bool:
        """Re-scan devices. Only possible when no stream is open; returns True if done."""
        with self._lock:
            if self._open_streams > 0 or self._pa is None:
                return self._pa is None
            try:
                self._pa.terminate()
            except Exception:
                pass
            self._pa = None
            return True

    def shutdown(self) -> None:
        with self._lock:
            if self._pa is not None:
                try:
                    self._pa.terminate()
                except Exception:
                    pass
                self._pa = None

    # ------------------------------------------------------------ devices
    def output_devices(self) -> list[DeviceInfo]:
        """Loopback-capable outputs (one entry per speaker/headphone device)."""
        with self._lock:
            mod = self._module()
            pa = self._instance()
            try:
                default = pa.get_default_wasapi_loopback()
                default_index = int(default["index"])
            except Exception:
                default_index = -1
            out = []
            for dev in pa.get_loopback_device_info_generator():
                out.append(self._info(dev, default_index))
            if not out and default_index < 0:
                # Make sure the API exists at all (raises if WASAPI is missing)
                pa.get_host_api_info_by_type(mod.paWASAPI)
            return out

    @staticmethod
    def _clean_name(name: str) -> str:
        name = str(name)
        suffix = "[Loopback]"
        if name.endswith(suffix):
            name = name[: -len(suffix)].rstrip()
        return name

    def _info(self, dev: dict, default_index: int) -> DeviceInfo:
        return DeviceInfo(
            index=int(dev["index"]),
            name=self._clean_name(dev.get("name", "")),
            channels=max(1, int(dev.get("maxInputChannels") or 2)),
            rate=int(float(dev.get("defaultSampleRate") or 48000)),
            is_default=int(dev["index"]) == default_index,
        )

    def resolve_loopback(self, preferred_name: str = "") -> DeviceInfo:
        """The loopback device to capture: the preferred one if present, else the default."""
        devices = self.output_devices()
        if preferred_name:
            for d in devices:
                if d.name == preferred_name:
                    return d
        for d in devices:
            if d.is_default:
                return d
        if devices:
            return devices[0]
        raise AudioUnavailable("No speakers or headphones were found.")

    def default_output(self) -> tuple[Optional[int], int]:
        """(device index, sample rate) of the default WASAPI output for playback."""
        with self._lock:
            mod = self._module()
            pa = self._instance()
            try:
                api = pa.get_host_api_info_by_type(mod.paWASAPI)
                idx = int(api["defaultOutputDevice"])
                info = pa.get_device_info_by_index(idx)
                return idx, int(float(info.get("defaultSampleRate") or 48000))
            except Exception:
                info = pa.get_default_output_device_info()
                return int(info["index"]), int(float(info.get("defaultSampleRate") or 48000))

    # ------------------------------------------------------------ streams
    def open_input(self, device: DeviceInfo, channels: int, callback: Callable) -> "_Handle":
        with self._lock:
            mod = self._module()
            pa = self._instance()
            stream = pa.open(
                format=mod.paFloat32,
                channels=channels,
                rate=device.rate,
                input=True,
                input_device_index=device.index,
                frames_per_buffer=max(256, device.rate // 50),
                stream_callback=callback,
            )
            self._open_streams += 1
            return _Handle(self, stream)

    def open_output(self, device_index: Optional[int], rate: int, channels: int, callback: Callable) -> "_Handle":
        with self._lock:
            mod = self._module()
            pa = self._instance()
            stream = pa.open(
                format=mod.paFloat32,
                channels=channels,
                rate=rate,
                output=True,
                output_device_index=device_index,
                frames_per_buffer=max(256, rate // 50),
                stream_callback=callback,
            )
            self._open_streams += 1
            return _Handle(self, stream)

    def _closed(self) -> None:
        with self._lock:
            self._open_streams = max(0, self._open_streams - 1)

    @property
    def continue_flag(self):
        return self._module().paContinue

    @property
    def complete_flag(self):
        return self._module().paComplete


class _Handle:
    def __init__(self, system: AudioSystem, stream):
        self._system = system
        self._stream = stream
        self._closed = False

    def is_active(self) -> bool:
        try:
            return bool(self._stream.is_active())
        except Exception:
            return False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._stream.is_active():
                self._stream.stop_stream()
        except Exception:
            pass
        try:
            self._stream.close()
        except Exception:
            pass
        self._system._closed()
