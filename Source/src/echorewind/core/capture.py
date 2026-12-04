"""Continuous capture of whatever the PC is playing (WASAPI loopback) into the RingBuffer.

A supervisor thread keeps the capture alive:

* opens the loopback stream of the chosen output device (or the Windows default),
* reopens it if it stops (device unplugged, driver reset, sleep/resume),
* while nothing is playing, periodically checks whether the default device changed
  (for example headphones were plugged in) and follows it,
* backs off politely when no device is available instead of spinning.

Audio arrives on PortAudio's callback thread and goes straight into the RingBuffer.
"""

from __future__ import annotations

import enum
import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from . import dsp
from .audio_backend import AudioSystem, AudioUnavailable, DeviceInfo
from .ring_buffer import RingBuffer

log = logging.getLogger(__name__)


class CaptureState(str, enum.Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    LISTENING = "listening"
    PAUSED = "paused"
    RECONNECTING = "reconnecting"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class CaptureStatus:
    state: CaptureState
    device: str = ""
    rate: int = 0
    channels: int = 0
    detail: str = ""


class LoopbackCapture:
    SILENCE_BEFORE_DEVICE_CHECK = 3.0     # seconds without audio before we look for a new default device
    DEVICE_CHECK_INTERVAL = 8.0
    TICK = 0.25

    def __init__(self, ring: RingBuffer, audio: AudioSystem,
                 on_status: Optional[Callable[[CaptureStatus], None]] = None):
        self._ring = ring
        self._audio = audio
        self._on_status = on_status
        self._preferred = ""
        self._paused = False
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._wake = threading.Event()
        self._stream = None
        self._device: Optional[DeviceInfo] = None
        self._channels = 0
        self._status = CaptureStatus(CaptureState.STOPPED)
        self._status_lock = threading.Lock()
        self._last_device_check = 0.0
        self._failures = 0
        self._next_attempt = 0.0
        self._opened_at = 0.0
        self.frames_received = 0

    # ------------------------------------------------------------ public
    @property
    def status(self) -> CaptureStatus:
        with self._status_lock:
            return self._status

    @property
    def paused(self) -> bool:
        return self._paused

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._set_status(CaptureStatus(CaptureState.STARTING))
        self._thread = threading.Thread(target=self._supervise, name="loopback-capture", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        self._running = False
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)
            self._thread = None
        self._close_stream()
        self._set_status(CaptureStatus(CaptureState.STOPPED))

    def pause(self) -> None:
        self._paused = True
        self._wake.set()

    def resume(self) -> None:
        self._paused = False
        self._next_attempt = 0.0
        self._wake.set()

    def set_preferred_device(self, name: str) -> None:
        """'' follows the Windows default output device."""
        if name == self._preferred:
            return
        self._preferred = name or ""
        self._force_reopen = True
        self._next_attempt = 0.0
        self._wake.set()

    def list_devices(self) -> list[DeviceInfo]:
        return self._audio.output_devices()

    # ------------------------------------------------------------ internals
    _force_reopen = False

    def _set_status(self, status: CaptureStatus) -> None:
        with self._status_lock:
            changed = status != self._status
            self._status = status
        if changed and self._on_status is not None:
            try:
                self._on_status(status)
            except Exception:
                log.exception("status callback failed")

    def _callback(self, in_data, frame_count, time_info, status_flags):
        try:
            if in_data and self._channels:
                arr = np.frombuffer(in_data, dtype=np.float32)
                usable = (arr.size // self._channels) * self._channels
                if usable:
                    frames = arr[:usable].reshape(-1, self._channels)
                    if self._channels != 2:
                        frames = dsp.downmix_to_stereo(frames)
                    self._ring.write(frames)
                    self.frames_received += len(frames)
        except Exception:  # never let an exception escape into PortAudio
            log.exception("capture callback error")
        return (None, self._audio.continue_flag)

    def _close_stream(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

    def _open(self) -> None:
        if self._audio.refresh():
            log.debug("device list refreshed")
        device = self._audio.resolve_loopback(self._preferred)
        if device.rate != self._ring.rate:
            self._ring.reconfigure(device.rate)
        last_exc: Exception | None = None
        # The shared-mode mix format's channel count always works; 2 is a fallback.
        for channels in dict.fromkeys((device.channels, 2)):
            try:
                self._channels = channels
                self._stream = self._audio.open_input(device, channels, self._callback)
                self._device = device
                self._opened_at = time.monotonic()
                self._last_device_check = time.monotonic()
                log.info("Capturing '%s' (%d Hz, %d ch)", device.name, device.rate, channels)
                return
            except Exception as exc:
                last_exc = exc
                log.warning("Opening loopback with %d channels failed: %s", channels, exc)
        self._channels = 0
        raise last_exc or AudioUnavailable("Could not open the audio device.")

    def _default_changed(self) -> bool:
        """True if (while idle) the Windows default output is now a different device."""
        if self._preferred or self._device is None:
            return False
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.close()
        try:
            self._audio.refresh()
            current = self._audio.resolve_loopback("")
        except Exception:
            current = None
        if current is not None and current.name == self._device.name and current.rate == self._device.rate:
            # Same device: reopen it (cheap) and carry on.
            self._stream = self._audio.open_input(self._device, self._channels or current.channels, self._callback)
            return False
        log.info("Default output changed: %s -> %s", self._device.name, current.name if current else None)
        return True

    def _supervise(self) -> None:
        while self._running:
            try:
                self._tick()
            except Exception:
                log.exception("capture supervisor error")
                self._close_stream()
            self._wake.wait(self.TICK)
            self._wake.clear()
        self._close_stream()

    def _tick(self) -> None:
        now = time.monotonic()
        if self._paused:
            if self._stream is not None:
                self._close_stream()
            self._set_status(CaptureStatus(CaptureState.PAUSED, self._device.name if self._device else ""))
            return

        if self._force_reopen:
            self._force_reopen = False
            self._close_stream()

        if self._stream is None:
            if now < self._next_attempt:
                return
            if self._failures:
                self._set_status(CaptureStatus(CaptureState.RECONNECTING, self._device.name if self._device else "",
                                               detail=self.status.detail))
            try:
                self._open()
                self._failures = 0
                self._set_status(CaptureStatus(CaptureState.LISTENING, self._device.name,
                                               self._device.rate, self._channels))
            except Exception as exc:
                self._failures += 1
                delay = min(10.0, 1.0 * (2 ** min(self._failures - 1, 4)))
                self._next_attempt = now + delay
                detail = str(exc) or exc.__class__.__name__
                self._set_status(CaptureStatus(CaptureState.UNAVAILABLE, detail=detail))
                if self._failures in (1, 5) or self._failures % 30 == 0:
                    log.warning("Capture unavailable (attempt %d): %s", self._failures, detail)
            return

        if not self._stream.is_active():
            log.info("Capture stream stopped; reopening")
            self._close_stream()
            self._failures = max(self._failures, 1)
            self._next_attempt = now + 0.5
            self._set_status(CaptureStatus(CaptureState.RECONNECTING, self._device.name if self._device else ""))
            return

        silent_for = self._ring.seconds_since_write
        since_open = now - self._opened_at
        if (silent_for >= self.SILENCE_BEFORE_DEVICE_CHECK and since_open >= self.SILENCE_BEFORE_DEVICE_CHECK
                and now - self._last_device_check >= self.DEVICE_CHECK_INTERVAL):
            self._last_device_check = now
            if self._default_changed():
                self._close_stream()
                self._next_attempt = 0.0
                return
        if self._device is not None:
            self._set_status(CaptureStatus(CaptureState.LISTENING, self._device.name, self._device.rate, self._channels))
