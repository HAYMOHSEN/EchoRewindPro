# Speech model licences

| Folder | Model | Source | Licence |
|---|---|---|---|
| `whisper-base/` | Whisper base (multilingual), int8 ONNX encoder/decoder + tokens | Converted by the sherpa-onnx project (k2-fsa) from OpenAI Whisper; release `asr-models/sherpa-onnx-whisper-base` | MIT (OpenAI Whisper weights) |
| `whisper-small/` | Whisper small (multilingual), int8 ONNX | `asr-models/sherpa-onnx-whisper-small` | MIT |
| `vad/silero_vad.onnx` | Silero VAD | `asr-models/silero_vad.onnx` | MIT |

Download them with `python tools/fetch_models.py` (checksums are verified).
