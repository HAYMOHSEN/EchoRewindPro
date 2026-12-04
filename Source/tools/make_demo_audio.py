"""Developer tool: synthesise the demo 'meeting' and 'lecture' recordings used for UI tests,
self-tests and Store screenshots (offline TTS; no real person's voice).
Needs an older sherpa-onnx (<1.13, which still bundles the espeak front-end) and Piper voices.
Usage: python make_demo_audio.py <voices_dir> <out_dir>
"""
import sys
import wave
from pathlib import Path

import numpy as np
import sherpa_onnx

EN = [
    ("vits-piper-en_GB-alan-medium", "Good morning everyone. Let's start with the launch timeline, because a few dates have moved since last week."),
    ("vits-piper-en_US-lessac-medium", "The beta build goes to the review team on Monday. Final approval is now due on Thursday at four p.m., not Wednesday."),
    ("vits-piper-en_GB-alan-medium", "Thanks. And the budget review?"),
    ("vits-piper-en_US-lessac-medium", "The budget review moved to Friday morning. Please send your cost estimates to Maya by Wednesday evening, so she can merge them before the call."),
    ("vits-piper-en_GB-alan-medium", "Got it. One more thing: the customer workshop is confirmed for the twelfth, in room three, starting at ten thirty."),
]
AR = [
    ("vits-piper-ar_JO-kareem-medium", "السلام عليكم جميعًا. في محاضرة اليوم نتحدث عن الدوائر المغناطيسية وكيفية حساب الممانعة المغناطيسية."),
    ("vits-piper-ar_JO-kareem-medium", "تذكروا أن الواجب الثالث يُسلَّم يوم الأحد القادم قبل الساعة الثانية عشرة ظهرًا، والاختبار القصير سيكون يوم الثلاثاء."),
    ("vits-piper-ar_JO-kareem-medium", "إذا كان لديكم أي سؤال، راسلوني عبر البريد الإلكتروني أو تعالوا إلى المكتب في الساعات المكتبية."),
]


def tts(voices: Path, voice: str, text: str):
    d = voices / voice
    onnx = next(d.glob("*.onnx"))
    cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
        vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=str(onnx), tokens=str(d / "tokens.txt"),
                                                   data_dir=str(d / "espeak-ng-data")), num_threads=2))
    a = sherpa_onnx.OfflineTts(cfg).generate(text, sid=0, speed=1.0)
    return np.array(a.samples, np.float32), a.sample_rate


def build(voices: Path, script, out: Path):
    parts, rate = [], 22050
    for voice, text in script:
        x, rate = tts(voices, voice, text)
        parts += [x * 0.8, np.zeros(int(rate * 0.6), np.float32)]
    y = np.concatenate(parts)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype(np.int16).tobytes())
    print(out, round(len(y) / rate, 1), "s")


if __name__ == "__main__":
    voices, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    build(voices, EN, out / "demo_meeting_en.wav")
    build(voices, AR, out / "demo_lecture_ar.wav")
