"""Offline speech-to-text: Whisper (int8 ONNX) through sherpa-onnx, with Silero VAD.

Everything runs on the CPU from model files shipped inside the app; nothing is
downloaded and no audio leaves the PC.

Pipeline: clip -> 16 kHz mono -> voice-activity detection -> speech chunks of at most
~28 s -> Whisper -> clean-up (repetition loops, known filler hallucinations) -> timed
segments.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from . import dsp
from .textclean import clean_segment

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000

QUALITIES = {
    # quality id -> model folder
    "fast": "whisper-base",
    "accurate": "whisper-small",
}


class TranscriptionError(RuntimeError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code          # stable id the UI translates: no_model, no_audio, cancelled, engine
        self.detail = detail


@dataclass
class Segment:
    start: float
    end: float
    text: str


@dataclass
class Transcript:
    segments: list[Segment] = field(default_factory=list)
    language: str = ""
    quality: str = "fast"
    translated: bool = False
    audio_seconds: float = 0.0
    speech_seconds: float = 0.0
    elapsed: float = 0.0
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.segments).strip()

    @property
    def is_empty(self) -> bool:
        return not self.text


def _default_threads() -> int:
    n = os.cpu_count() or 2
    return min(8, max(1, n - 1 if n <= 4 else n // 2 + 1))


class TranscriptionEngine:
    """Loads models lazily, keeps at most one recogniser in memory, thread-safe."""

    def __init__(self, models_dir: Path, threads: Optional[int] = None):
        self._dir = Path(models_dir)
        self._threads = threads or _default_threads()
        self._lock = threading.Lock()          # one transcription at a time
        self._load_lock = threading.Lock()
        self._recognizer = None
        self._loaded_quality: Optional[str] = None
        self._task = "transcribe"
        self._last_used = 0.0
        self._sherpa = None

    # ------------------------------------------------------------ models
    def model_files(self, quality: str) -> dict[str, Path]:
        folder = self._dir / QUALITIES[quality]
        return {
            "encoder": folder / "encoder.int8.onnx",
            "decoder": folder / "decoder.int8.onnx",
            "tokens": folder / "tokens.txt",
        }

    def vad_file(self) -> Path:
        return self._dir / "vad" / "silero_vad.onnx"

    def is_available(self, quality: str) -> bool:
        files = self.model_files(quality)
        return all(p.is_file() and p.stat().st_size > 0 for p in files.values()) and self.vad_file().is_file()

    def available_qualities(self) -> list[str]:
        return [q for q in QUALITIES if self.is_available(q)]

    @property
    def loaded_quality(self) -> Optional[str]:
        return self._loaded_quality

    @property
    def idle_seconds(self) -> float:
        return time.monotonic() - self._last_used if self._last_used else float("inf")

    def _module(self):
        if self._sherpa is None:
            try:
                import sherpa_onnx  # type: ignore
            except Exception as exc:
                raise TranscriptionError("engine", f"Speech engine missing: {exc}") from exc
            self._sherpa = sherpa_onnx
        return self._sherpa

    def load(self, quality: str, task: str = "transcribe") -> None:
        """Load (or switch to) a model. Safe to call from any thread; cheap if already loaded.

        Whisper's task (transcribe or translate-to-English) is fixed when the recogniser is
        created, so switching task reloads it.
        """
        if quality not in QUALITIES:
            raise TranscriptionError("no_model", quality)
        with self._load_lock:
            if self._loaded_quality == quality and self._task == task and self._recognizer is not None:
                return
            if not self.is_available(quality):
                raise TranscriptionError("no_model", str(self._dir / QUALITIES[quality]))
            so = self._module()
            files = self.model_files(quality)
            t0 = time.monotonic()
            self._recognizer = None
            self._loaded_quality = None
            try:
                rec = so.OfflineRecognizer.from_whisper(
                    encoder=str(files["encoder"]),
                    decoder=str(files["decoder"]),
                    tokens=str(files["tokens"]),
                    language="",
                    task=task,
                    num_threads=self._threads,
                    enable_segment_timestamps=True,
                )
            except Exception as exc:
                raise TranscriptionError("engine", f"Could not load the speech model: {exc}") from exc
            self._recognizer = rec
            self._loaded_quality = quality
            self._task = task
            self._last_used = time.monotonic()
            log.info("Loaded %s model in %.1fs (%d threads)", quality, time.monotonic() - t0, self._threads)

    def unload(self) -> None:
        with self._load_lock:
            if self._recognizer is not None:
                log.info("Unloading speech model to free memory")
            self._recognizer = None
            self._loaded_quality = None

    # ------------------------------------------------------------ VAD
    def speech_regions(self, audio16k: np.ndarray, max_chunk: float = 28.0) -> list[tuple[int, int]]:
        """Return [start, end) sample ranges that contain speech, merged into <= max_chunk pieces."""
        so = self._module()
        cfg = so.VadModelConfig()
        cfg.silero_vad.model = str(self.vad_file())
        cfg.silero_vad.threshold = 0.45
        cfg.silero_vad.min_silence_duration = 0.35
        cfg.silero_vad.min_speech_duration = 0.20
        cfg.silero_vad.max_speech_duration = max_chunk
        cfg.silero_vad.window_size = 512
        cfg.sample_rate = SAMPLE_RATE
        cfg.num_threads = 1
        vad = so.VoiceActivityDetector(cfg, buffer_size_in_seconds=max(60.0, len(audio16k) / SAMPLE_RATE + 5))
        win = 512
        raw: list[tuple[int, int]] = []
        for i in range(0, len(audio16k), win):
            vad.accept_waveform(audio16k[i:i + win])
            while not vad.empty():
                seg = vad.front
                raw.append((int(seg.start), int(seg.start) + len(seg.samples)))
                vad.pop()
        vad.flush()
        while not vad.empty():
            seg = vad.front
            raw.append((int(seg.start), int(seg.start) + len(seg.samples)))
            vad.pop()
        return merge_regions(raw, len(audio16k), max_chunk)

    def _decode(self, chunk: np.ndarray, language: str) -> tuple[list[tuple[float, float, str]], str]:
        rec = self._recognizer
        stream = rec.create_stream()
        if language and language != "auto":
            stream.set_option("language", language)
        stream.set_option("max_tokens_per_second", "25")
        # A little silence before and after helps Whisper start and finish cleanly.
        lead = np.zeros(int(0.2 * SAMPLE_RATE), np.float32)
        tail = np.zeros(SAMPLE_RATE // 2, np.float32)
        stream.accept_waveform(SAMPLE_RATE, np.concatenate((lead, chunk, tail)))
        try:
            rec.decode_stream(stream)
        except Exception as exc:
            raise TranscriptionError("engine", str(exc)) from exc
        res = stream.result
        lang = (_safe_attr(res, "lang", "") or "").strip("<|>")
        pieces = []
        for start, dur, text in _pieces(res, len(chunk) / SAMPLE_RATE + 0.2):
            start = max(0.0, float(start) - 0.2)       # remove the lead-in offset
            pieces.append((start, float(dur), text))
        return pieces, lang

    # ------------------------------------------------------------ main entry
    def transcribe(self, audio: np.ndarray, rate: int, *, language: str = "auto", quality: str = "fast",
                   translate: bool = False, progress: Optional[Callable[[float, str], None]] = None,
                   cancel: Optional[threading.Event] = None) -> Transcript:
        """Transcribe mono or stereo float audio. Raises TranscriptionError."""
        def report(frac: float, stage: str) -> None:
            if progress is not None:
                try:
                    progress(max(0.0, min(1.0, frac)), stage)
                except Exception:
                    pass

        def check_cancel() -> None:
            if cancel is not None and cancel.is_set():
                raise TranscriptionError("cancelled")

        x = np.asarray(audio, dtype=np.float32)
        duration = len(x) / float(rate) if rate else 0.0
        if duration < 0.3:
            raise TranscriptionError("no_audio")
        with self._lock:
            t0 = time.monotonic()
            report(0.02, "loading")
            self.load(quality, "translate" if translate else "transcribe")
            check_cancel()
            report(0.08, "preparing")
            a16 = dsp.to_16k_mono(x, rate)
            peak = float(np.max(np.abs(a16))) if a16.size else 0.0
            result = Transcript(quality=quality, audio_seconds=duration, translated=translate)
            if peak < 1e-4:
                result.warnings.append("silence")
                result.elapsed = time.monotonic() - t0
                return result
            # Very quiet recordings: lift the level so VAD and the model hear them.
            if peak < 0.25:
                a16 = a16 * min(20.0, 0.5 / peak)
            regions = self.speech_regions(a16)
            check_cancel()
            if not regions:
                result.warnings.append("no_speech")
                result.elapsed = time.monotonic() - t0
                return result
            result.speech_seconds = sum(b - a for a, b in regions) / SAMPLE_RATE
            total = sum(b - a for a, b in regions)
            done = 0
            languages: list[str] = []
            for a, b in regions:
                check_cancel()
                report(0.1 + 0.88 * done / total, "transcribing")
                pos = a
                passes = 0
                # Whisper sometimes ends a chunk early. If timed segments stop well before the
                # end of the speech, decode the remainder as well (at most twice per chunk).
                while pos < b and passes < 3:
                    passes += 1
                    pieces, lang = self._decode(a16[pos:b], language)
                    if lang:
                        languages.append(lang)
                    covered = 0.0
                    for start, dur, text in pieces:
                        covered = max(covered, float(start) + float(dur))
                        clean, warns = clean_segment(text)
                        for w in warns:
                            if w not in result.warnings:
                                result.warnings.append(w)
                        if not clean:
                            continue
                        s0 = pos / SAMPLE_RATE + float(start)
                        s1 = min(b / SAMPLE_RATE, s0 + max(0.2, float(dur)))
                        result.segments.append(Segment(round(s0, 2), round(s1, 2), clean))
                    remaining = (b - pos) / SAMPLE_RATE - covered
                    if not pieces or covered <= 0.5 or remaining < 1.5:
                        break
                    pos = pos + int(max(0.5, covered - 0.2) * SAMPLE_RATE)
                    check_cancel()
                done += b - a
            if languages:
                result.language = max(set(languages), key=languages.count)
            elif language != "auto":
                result.language = language
            if not result.segments and "no_speech" not in result.warnings:
                result.warnings.append("no_speech")
            result.elapsed = time.monotonic() - t0
            self._last_used = time.monotonic()
            report(1.0, "done")
            log.info("Transcribed %.1fs audio (%.1fs speech) in %.1fs [%s, %s]", duration,
                     result.speech_seconds, result.elapsed, quality, result.language or "?")
            return result


def _pieces(res, chunk_seconds: float) -> list[tuple[float, float, str]]:
    """(start, duration, text) for each segment of a chunk result.

    The last segment may have text but no timestamp (the model stopped before emitting
    one), so texts drive the loop and missing times are filled in.
    """
    texts = list(_safe_attr(res, "segment_texts", []) or [])
    starts = list(_safe_attr(res, "segment_timestamps", []) or [])
    durs = list(_safe_attr(res, "segment_durations", []) or [])
    if not texts:
        return [(0.0, chunk_seconds, _result_text(res))]
    out = []
    prev_end = 0.0
    for i, text in enumerate(texts):
        start = float(starts[i]) if i < len(starts) else prev_end
        dur = float(durs[i]) if i < len(durs) else max(0.2, chunk_seconds - start)
        start = min(max(0.0, start), chunk_seconds)
        out.append((start, dur, text))
        prev_end = start + dur
    return out


def _safe_attr(obj, name: str, default):
    """Result fields are decoded from UTF-8 on access; a token cut in the middle of a
    multi-byte character would raise, so fall back instead of failing the whole clip."""
    try:
        return getattr(obj, name, default)
    except UnicodeDecodeError:
        return default


def _result_text(res) -> str:
    try:
        return res.text
    except UnicodeDecodeError:
        try:
            raw = b"".join(t.encode("utf-8", "surrogateescape") if isinstance(t, str) else bytes(t)
                           for t in res.tokens)
            return raw.decode("utf-8", "ignore")
        except Exception:
            return ""


def merge_regions(raw: list[tuple[int, int]], length: int, max_chunk: float,
                  pad: float = 0.15, join_gap: float = 0.6) -> list[tuple[int, int]]:
    """Pad VAD regions slightly, join close ones, and keep each piece under max_chunk seconds."""
    if not raw:
        return []
    p = int(pad * SAMPLE_RATE)
    gap = int(join_gap * SAMPLE_RATE)
    limit = int(max_chunk * SAMPLE_RATE)
    regions = sorted((max(0, a - p), min(length, b + p)) for a, b in raw if b > a)
    merged: list[list[int]] = []
    for a, b in regions:
        if merged and a - merged[-1][1] <= gap and b - merged[-1][0] <= limit:
            merged[-1][1] = max(merged[-1][1], b)
        elif merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], min(b, merged[-1][0] + limit))
            if b > merged[-1][1]:
                merged.append([merged[-1][1], b])
        else:
            merged.append([a, b])
    out: list[tuple[int, int]] = []
    for a, b in merged:
        while b - a > limit:
            out.append((a, a + limit))
            a += limit
        if b - a > int(0.1 * SAMPLE_RATE):
            out.append((a, b))
    return out
