"""Text helpers: transcript clean-up and search normalisation (Arabic-aware)."""

from __future__ import annotations

import re
import unicodedata

_TASHKEEL = re.compile(r"[ؐ-ًؚ-ٰٟۖ-ۭـ]")
_SPACES = re.compile(r"\s+")

# Phrases speech models are known to invent on silence or music, usually subtitle credits.
# They are only removed when they make up a whole chunk on their own.
_HALLUCINATIONS = {
    "ترجمة نانسي قنقر",
    "نانسي قنقر",
    "اشتركوا في القناة",
    "اشترك في القناة",
    "subtitles by the amara.org community",
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
}


def normalize_for_search(text: str) -> str:
    """Lower-case, strip Arabic diacritics/tatweel and unify common letter variants."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = _TASHKEEL.sub("", t)
    t = (t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ٱ", "ا")
          .replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي"))
    t = t.casefold()
    return _SPACES.sub(" ", t).strip()


def _is_hallucination(text: str) -> bool:
    core = re.sub(r"[\s\.\!\،\,\?؟…]+$", "", text.strip()).strip().casefold()
    core = re.sub(r"^[\s\.\!\،\,]+", "", core)
    return core in _HALLUCINATIONS


def collapse_repetitions(text: str, min_repeats: int = 4) -> tuple[str, bool]:
    """Collapse a phrase repeated back-to-back many times (a known speech-model failure).

    Returns (text, changed). A phrase of 1-8 words repeated ``min_repeats`` or more times in
    a row is kept once, followed by an ellipsis.
    """
    words = text.split()
    if len(words) < min_repeats:
        return text, False
    changed = False
    i = 0
    out: list[str] = []
    while i < len(words):
        collapsed = False
        for n in range(1, 9):
            if i + n * min_repeats > len(words):
                break
            unit = words[i:i + n]
            reps = 1
            while words[i + reps * n:i + (reps + 1) * n] == unit:
                reps += 1
            if reps >= min_repeats:
                out.extend(unit)
                out.append("…")
                i += reps * n
                changed = collapsed = True
                break
        if not collapsed:
            out.append(words[i])
            i += 1
    return " ".join(out), changed


def clean_segment(text: str) -> tuple[str, list[str]]:
    """Tidy one recognised chunk. Returns (text, warnings)."""
    warnings: list[str] = []
    t = _SPACES.sub(" ", (text or "").replace("​", "")).strip()
    if not t:
        return "", warnings
    if _is_hallucination(t):
        return "", ["filtered"]
    t, rep = collapse_repetitions(t)
    if rep:
        warnings.append("repetition")
    return t, warnings


def format_timestamp(seconds: float, srt: bool = False) -> str:
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    if srt:
        ms = int(round((s - int(s)) * 1000))
        if ms == 1000:
            ms = 999
        return f"{h:02d}:{m:02d}:{int(s):02d},{ms:03d}"
    if h:
        return f"{h}:{m:02d}:{int(s):02d}"
    return f"{m}:{int(s):02d}"


def is_rtl_text(text: str) -> bool:
    """True when most letters are right-to-left (Arabic, Persian, Urdu, Hebrew)."""
    rtl = ltr = 0
    for ch in text[:400]:
        bidi = unicodedata.bidirectional(ch)
        if bidi in ("R", "AL"):
            rtl += 1
        elif bidi == "L":
            ltr += 1
    return rtl > ltr
