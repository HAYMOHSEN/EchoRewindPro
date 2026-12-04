# Speech models (not stored in the source tree)

`python tools/fetch_models.py` downloads them here (512 MB) and checks each file's SHA-256:

| File | Purpose |
|---|---|
| `whisper-base/encoder.int8.onnx`, `decoder.int8.onnx`, `tokens.txt` | Fast transcription |
| `whisper-small/encoder.int8.onnx`, `decoder.int8.onnx`, `tokens.txt` | Accurate transcription and translation |
| `vad/silero_vad.onnx` | Speech detection (splits audio into speech regions) |

Licences: see `LICENSES.md` (Whisper: MIT; Silero VAD: MIT).
