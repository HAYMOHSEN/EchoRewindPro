"""Speech-engine worker process.

The speech models run in a separate, low-priority process so that:
* a damaged model file or a native crash can never take the app down with it,
* "Cancel" is instant (the worker is simply ended),
* the several hundred MB the model needs are returned to Windows when it is idle.

Protocol (pickled tuples over an authenticated local pipe):
  parent -> worker: ("load", quality) | ("transcribe", job, audio16k, options) | ("quit",)
  worker -> parent: ("ready",) | ("loaded", quality, seconds) | ("progress", job, frac, stage)
                    | ("result", job, dict) | ("error", job, code, detail)
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import asdict
from multiprocessing.connection import Listener
from pathlib import Path

KEY_ENV = "ECHOREWIND_ENGINE_KEY"


def serve(address: str, authkey: bytes, models_dir: Path) -> int:
    family = "AF_PIPE" if sys.platform == "win32" else "AF_UNIX"
    with Listener(address, family=family, authkey=authkey) as listener:
        conn = listener.accept()
    with conn:
        conn.send(("ready",))
        if sys.platform == "win32":
            try:   # keep the PC responsive while transcribing
                import ctypes
                ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x4000)
            except Exception:
                pass
        from .transcriber import TranscriptionEngine, TranscriptionError
        engine = TranscriptionEngine(models_dir)
        while True:
            try:
                msg = conn.recv()
            except (EOFError, OSError):
                return 0                       # parent went away
            kind = msg[0]
            if kind == "quit":
                return 0
            if kind == "load":
                t0 = time.monotonic()
                try:
                    engine.load(msg[1])
                    conn.send(("loaded", msg[1], time.monotonic() - t0))
                except TranscriptionError as exc:
                    conn.send(("error", None, exc.code, exc.detail))
            elif kind == "transcribe":
                _, job, audio, opts = msg

                def progress(frac, stage, _job=job):
                    try:
                        conn.send(("progress", _job, frac, stage))
                    except Exception:
                        pass

                try:
                    tr = engine.transcribe(audio, 16000, language=opts.get("language", "auto"),
                                           quality=opts.get("quality", "fast"),
                                           translate=bool(opts.get("translate", False)), progress=progress)
                    data = asdict(tr)
                    conn.send(("result", job, data))
                except TranscriptionError as exc:
                    conn.send(("error", job, exc.code, exc.detail))
                except Exception as exc:  # pragma: no cover - unexpected
                    conn.send(("error", job, "engine", f"{exc.__class__.__name__}: {exc}"))


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print("usage: engine_worker <address> <models-dir>", file=sys.stderr)
        return 2
    key = os.environ.pop(KEY_ENV, "")
    if not key:
        return 2
    return serve(argv[1], bytes.fromhex(key), Path(argv[2]))


if __name__ == "__main__":
    sys.exit(main(sys.argv))
