"""Export helpers. Every write goes to a temporary file first and is then moved into place,
so an interrupted export never leaves a half-written file under the chosen name."""

from __future__ import annotations

from contextlib import contextmanager
import os
import tempfile
import wave
from pathlib import Path
from typing import Iterable

import numpy as np

from . import dsp
from .textclean import format_timestamp

MAX_WAV_SECONDS = 60 * 60


class ExportError(RuntimeError):
    pass


@contextmanager
def _atomic_output(path: Path):
    if not path.parent.is_dir():
        raise ExportError("folder_missing")
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as fh:
            tmp = Path(fh.name)
            yield fh
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        tmp = None
    except PermissionError as exc:
        raise ExportError("permission") from exc
    except OSError as exc:
        raise ExportError("disk_full" if exc.errno == 28 else str(exc)) from exc
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)


def write_wav(path: Path, audio: np.ndarray, rate: int) -> Path:
    """16-bit PCM WAV, mono or stereo."""
    x = np.asarray(audio, dtype=np.float32)
    if x.size == 0:
        raise ExportError("empty")
    if len(x) > MAX_WAV_SECONDS * rate:
        raise ExportError("too_long")
    pcm = dsp.to_int16(x)
    channels = 1 if pcm.ndim == 1 else pcm.shape[1]
    path = Path(path)
    with _atomic_output(path) as fh:
        with wave.open(fh, "wb") as wf:
            wf.setnchannels(channels)
            wf.setsampwidth(2)
            wf.setframerate(int(rate))
            wf.writeframes(pcm.astype("<i2").tobytes())
    return path


def segments_to_srt(segments: Iterable[dict]) -> str:
    lines = []
    n = 0
    for seg in segments:
        text = str(seg.get("text", "")).strip()
        if not text:
            continue
        n += 1
        start = float(seg.get("start", 0))
        end = max(start + 0.5, float(seg.get("end", start + 1)))
        lines += [str(n), f"{format_timestamp(start, True)} --> {format_timestamp(end, True)}", text, ""]
    return "\n".join(lines)


def segments_to_timed_text(segments: Iterable[dict]) -> str:
    return "\n".join(f"[{format_timestamp(float(s.get('start', 0)))}] {str(s.get('text', '')).strip()}"
                     for s in segments if str(s.get("text", "")).strip())


def write_text(path: Path, text: str) -> Path:
    # UTF-8 with BOM so Notepad and spreadsheet apps detect Arabic correctly
    with _atomic_output(Path(path)) as fh:
        fh.write(text.encode("utf-8-sig"))
    return Path(path)


def moment_markdown(title: str, when: str, duration: float, language: str, transcript: str,
                    segments: list[dict]) -> str:
    out = [f"# {title}", "", f"- Saved: {when}", f"- Length: {format_timestamp(duration)}"]
    if language:
        out.append(f"- Language: {language}")
    out += ["", "## Transcript", "", transcript.strip() or "_(empty)_", ""]
    if segments:
        out += ["## Timeline", ""]
        out += [f"- **{format_timestamp(float(s.get('start', 0)))}** {str(s.get('text', '')).strip()}" for s in segments]
        out.append("")
    return "\n".join(out)


def safe_filename(name: str, fallback: str = "EchoRewind") -> str:
    bad = '<>:"/\\|?*\n\r\t'
    cleaned = "".join("_" if c in bad or ord(c) < 32 else c for c in (name or "")).strip(" .")
    reserved = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}
    if not cleaned or cleaned.upper() in reserved:
        cleaned = fallback
    return cleaned[:80]
