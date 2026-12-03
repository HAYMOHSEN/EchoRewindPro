"""Talks to the speech-engine worker process (see engine_worker.py)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from multiprocessing.connection import Client
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import dsp
from .engine_worker import KEY_ENV
from .transcriber import QUALITIES, Segment, Transcript, TranscriptionError

log = logging.getLogger(__name__)


def _worker_command(models_dir: Path, address: str) -> list[str]:
    exe = Path(sys.executable)
    if exe.name.lower().startswith("echorewindpro"):
        # Installed build: the launcher maps --engine-worker to this module.
        return [str(exe), "--engine-worker", address, str(models_dir)]
    return [str(exe), "-m", "echorewind.core.engine_worker", address, str(models_dir)]


class EngineClient:
    """Thread-safe façade. One job at a time; ``cancel()`` ends the worker immediately."""

    START_TIMEOUT = 30.0

    def __init__(self, models_dir: Path):
        self.models_dir = Path(models_dir)
        self._lock = threading.RLock()
        self._job_lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._conn = None
        self._loaded: Optional[str] = None
        self._last_used = 0.0
        self._cancelled = False
        self._busy = False

    # ------------------------------------------------------------ availability
    def available_qualities(self) -> list[str]:
        out = []
        vad = self.models_dir / "vad" / "silero_vad.onnx"
        for q, folder in QUALITIES.items():
            d = self.models_dir / folder
            if vad.is_file() and all((d / f).is_file() for f in ("encoder.int8.onnx", "decoder.int8.onnx", "tokens.txt")):
                out.append(q)
        return out

    @property
    def loaded_quality(self) -> Optional[str]:
        return self._loaded if self.is_running else None

    @property
    def is_running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    @property
    def busy(self) -> bool:
        return self._busy

    @property
    def idle_seconds(self) -> float:
        return time.monotonic() - self._last_used if self._last_used else float("inf")

    # ------------------------------------------------------------ process control
    def _start(self) -> None:
        if self.is_running and self._conn is not None:
            return
        self._stop_process()
        if sys.platform == "win32":
            address = rf"\\.\pipe\EchoRewindPro-{os.getpid()}-{uuid.uuid4().hex[:12]}"
        else:
            address = str(Path(tempfile.gettempdir()) / f"echorewind-{os.getpid()}-{uuid.uuid4().hex[:12]}.sock")
        key = secrets.token_bytes(32)
        env = dict(os.environ)
        env[KEY_ENV] = key.hex()
        if not Path(sys.executable).name.lower().startswith("echorewindpro"):
            src = str(Path(__file__).resolve().parents[2])
            env["PYTHONPATH"] = src + os.pathsep + env.get("PYTHONPATH", "")
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.CREATE_NO_WINDOW
        cmd = _worker_command(self.models_dir, address)
        log.info("Starting speech engine")
        self._proc = subprocess.Popen(cmd, env=env, creationflags=flags, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
        deadline = time.monotonic() + self.START_TIMEOUT
        last_exc: Exception | None = None
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                raise TranscriptionError("engine_crashed", f"exit code {self._proc.returncode}")
            if self._cancelled:
                self._stop_process()
                raise TranscriptionError("cancelled")
            try:
                conn = Client(address, family="AF_PIPE" if sys.platform == "win32" else "AF_UNIX", authkey=key)
                msg = conn.recv()
                if msg != ("ready",):
                    raise TranscriptionError("engine", f"unexpected handshake {msg!r}")
                self._conn = conn
                self._loaded = None
                return
            except (FileNotFoundError, ConnectionRefusedError, OSError) as exc:
                last_exc = exc
                time.sleep(0.05)
        self._stop_process()
        raise TranscriptionError("engine", f"speech engine did not start: {last_exc}")

    def _stop_process(self) -> None:
        conn, self._conn = self._conn, None
        proc, self._proc = self._proc, None
        self._loaded = None
        if conn is not None:
            try:
                conn.send(("quit",))
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
        if proc is not None and proc.poll() is None:
            try:
                proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    pass

    def shutdown(self) -> None:
        with self._lock:
            self._stop_process()

    def unload_if_idle(self, idle_after: float) -> bool:
        """End the worker if it has been unused for ``idle_after`` seconds. Returns True if ended."""
        if self._busy or not self.is_running:
            return False
        if self.idle_seconds >= idle_after:
            with self._lock:
                if not self._busy:
                    log.info("Speech engine idle; releasing its memory")
                    self._stop_process()
                    return True
        return False

    def cancel(self) -> None:
        """Stop the current job right away (ends the worker; it restarts on next use)."""
        self._cancelled = True
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
            except Exception:
                pass

    # ------------------------------------------------------------ requests
    def _recv(self):
        try:
            return self._conn.recv()
        except (EOFError, OSError, ConnectionResetError) as exc:
            code = "cancelled" if self._cancelled else "engine_crashed"
            self._stop_process()
            raise TranscriptionError(code, str(exc)) from exc

    def preload(self, quality: str) -> None:
        """Start the worker and load a model (blocking; call from a background thread)."""
        with self._job_lock:
            self._cancelled = False
            with self._lock:
                self._start()
                if self._loaded == quality:
                    return
                self._busy = True
                try:
                    self._conn.send(("load", quality))
                    msg = self._recv()
                    if msg[0] == "error":
                        raise TranscriptionError(msg[2], msg[3])
                    self._loaded = quality
                    self._last_used = time.monotonic()
                except TranscriptionError as exc:
                    if exc.code == "engine_crashed":
                        self._diagnose_crash(quality, exc)
                    raise
                finally:
                    self._busy = False

    def transcribe(self, audio: np.ndarray, rate: int, *, language: str = "auto", quality: str = "fast",
                   translate: bool = False,
                   progress: Optional[Callable[[float, str], None]] = None) -> Transcript:
        x = np.asarray(audio, dtype=np.float32)
        if len(x) < 0.3 * rate:
            raise TranscriptionError("no_audio")
        if quality not in self.available_qualities():
            raise TranscriptionError("no_model", quality)
        a16 = dsp.to_16k_mono(x, rate)
        with self._job_lock:
            self._cancelled = False
            with self._lock:
                self._busy = True
                try:
                    if progress:
                        progress(0.01, "starting")
                    self._start()
                    job = uuid.uuid4().hex
                    self._conn.send(("transcribe", job, a16,
                                     {"language": language, "quality": quality, "translate": translate}))
                    while True:
                        msg = self._recv()
                        kind = msg[0]
                        if kind == "progress" and msg[1] == job:
                            if progress:
                                progress(msg[2], msg[3])
                        elif kind == "result" and msg[1] == job:
                            self._loaded = quality
                            self._last_used = time.monotonic()
                            return _transcript_from_dict(msg[2])
                        elif kind == "error":
                            raise TranscriptionError(msg[2], msg[3])
                except TranscriptionError as exc:
                    if exc.code == "engine_crashed":
                        self._diagnose_crash(quality, exc)
                    raise
                finally:
                    self._busy = False

    # ------------------------------------------------------------ diagnostics
    def _diagnose_crash(self, quality: str, exc: TranscriptionError) -> None:
        """After a crash, check the model files so the user gets a precise message."""
        problem = verify_models(self.models_dir, quality)
        if problem:
            log.error("Model check after engine crash: %s", problem)
            exc.code = "model_damaged"
            exc.detail = problem
        else:
            log.error("Speech engine stopped unexpectedly: %s", exc.detail)


def _transcript_from_dict(d: dict) -> Transcript:
    segs = [Segment(float(s["start"]), float(s["end"]), str(s["text"])) for s in d.get("segments", [])]
    return Transcript(
        segments=segs, language=d.get("language", ""), quality=d.get("quality", ""),
        translated=bool(d.get("translated")), audio_seconds=float(d.get("audio_seconds", 0)),
        speech_seconds=float(d.get("speech_seconds", 0)), elapsed=float(d.get("elapsed", 0)),
        warnings=list(d.get("warnings", [])))


def verify_models(models_dir: Path, quality: str) -> str:
    """Compare model files with models/manifest.json (sizes and SHA-256). '' means OK."""
    manifest = Path(models_dir) / "manifest.json"
    try:
        entries = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    except Exception:
        return ""          # no manifest (development checkout): nothing to compare against
    wanted = [QUALITIES[quality] + "/", "vad/"]
    for rel, info in entries.items():
        if not any(rel.startswith(w) for w in wanted):
            continue
        p = Path(models_dir) / rel
        if not p.is_file():
            return f"missing {rel}"
        if p.stat().st_size != int(info["size"]):
            return f"wrong size {rel}"
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        if h.hexdigest() != info["sha256"]:
            return f"checksum mismatch {rel}"
    return ""
