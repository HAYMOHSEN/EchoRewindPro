# EchoRewind Pro 2.0

**Rewind anything your PC just played.** EchoRewind Pro keeps the last 1–10 minutes of your PC's sound in memory. Press **Ctrl+Alt+Z** from any app to replay any part of it — slower if you like, without the voice changing — or read it as timed text produced on your PC. Save the moments that matter; everything else is overwritten automatically.

Publisher: Jotech · Platform: Windows 10 (1809+) and Windows 11, x64 · Languages: English, Arabic (full right-to-left UI)

---

## Features

| Area | What it does |
|---|---|
| Capture | Continuous WASAPI loopback capture of the default (or chosen) output device into a RAM-only ring buffer (1, 2, 3, 5 or 10 minutes; 33 MB for 3 min). Follows the default device when it changes, reopens after unplug/driver resets, downmixes 5.1/7.1 (dialogue centre channel kept). |
| Rewind panel | Floating window opened by a global shortcut: snapshot waveform with time ruler, drag-to-select, quick ranges (10 s – 2 min, All), click to seek, keyboard control. Shades parts that contain your own replays (Windows loopback hears them too). |
| Replay | Pitch-preserving speed 0.75×/1×/1.25×/1.5× (WSOLA), Clarity boost (high-pass, presence lift, levelling, soft limiter), pause/seek, 20 ms fades. Instant replay shortcut with a non-focus-stealing overlay. |
| Transcription | Offline Whisper models (Fast = base, Accurate = small, int8 ONNX) via sherpa-onnx with Silero VAD chunking, automatic language or one of 16 fixed languages, timed segments, click a line to hear it, English translation with Accurate. Runs in a separate low-priority process: crash isolation, instant cancel, memory returned after 5 idle minutes. Guards against known model failure modes (repetition loops, subtitle-credit hallucinations, early stop). |
| Saved moments | SQLite store: title, transcript, segments, language, optional audio (mono 24 kHz, compressed). Arabic-aware search (diacritics and letter variants ignored), inline editing with autosave, delete with Undo, daily backups (5 kept), automatic repair/restore, migration of version-1 notes. Export TXT, Markdown, SRT, WAV. |
| Privacy | Audio only in RAM; memory cleared on lock/sleep (default) and on quit; pause and "clear now"; no network code, no account, no telemetry; logs contain no audio or text. |
| Windows integration | Global shortcuts (4 actions, editable, conflict and duplicate detection), tray menu, single instance with hand-over, Start with Windows via the MSIX StartupTask (Run key when portable), dark title bar, execution alias `EchoRewindPro.exe`. |
| UI | Custom PySide6 design system (light/dark, follows Windows), bundled IBM Plex Sans Arabic, Lucide icons, onboarding tour, toasts, accessible names and visible focus, English/Arabic with live switching. |
| Support | `EchoRewindPro.exe --selftest` checks runtime, Qt, fonts, database, model checksums, speech engine, loopback capture, shortcuts and package identity, and writes a report. "Copy diagnostic info" (no private content). Rotating logs + crash log. |

## Technologies

Python 3.12 (embedded CPython for Windows), PySide6 / Qt 6.10 (LGPL), NumPy, PyAudioWPatch (PortAudio + WASAPI loopback), sherpa-onnx + ONNX Runtime, Whisper base/small int8 ONNX, Silero VAD, Python/WinRT (StartupTask), SQLite. A 46 KB C launcher (MinGW-w64) starts the bundled runtime. The release pipeline uses Windows SDK MakeAppx and checks its output with `tools/verify_msix.py`.

## Architecture

```
EchoRewindPro.exe (C launcher) ─► python312.dll (isolated by python312._pth) ─► echorewind (app/)
                                                                               │
  UI thread (Qt) ── AppController ─┬─ RingBuffer (RAM, int16 stereo, 10 ms peak envelope)
     MainWindow / RewindPanel      ├─ LoopbackCapture (supervisor thread + PortAudio callback)
     Overlay / Tray / Onboarding   ├─ Player (PortAudio output, WSOLA, clarity)
                                   ├─ EngineClient ── named pipe ──► engine worker process
                                   │                                (EchoRewindPro.exe --engine-worker,
                                   │                                 sherpa-onnx + Whisper + VAD)
                                   ├─ MomentStore (SQLite, backups)
                                   └─ GlobalHotkeys / StartupTask / session lock & sleep events
```

Background threads never touch widgets: they emit "raw" signals that Qt queues to the UI thread, where the controller re-emits public signals.

Source layout (`Source/`):

| Path | Contents |
|---|---|
| `src/echorewind/core/` | ring buffer, capture, audio backend, playback, time-stretch, DSP, transcription engine + worker + client, saved moments, exporters, text clean-up |
| `src/echorewind/ui/` | theme, icons, widgets, waveforms, main window and pages, rewind panel, overlay, tray, onboarding, controller |
| `src/echorewind/winsys/` | global shortcuts, start-up task, single instance, Windows helpers |
| `src/echorewind/resources/` | fonts, icons, brand SVGs/ICO, licences, privacy policy, self-test sample |
| `packaging/` | launcher C source + prebuilt `bin/EchoRewindPro.exe`, MSIX manifest template |
| `tools/` | build, pack, verify, assets, screenshots, notices, checks |
| `scripts/` | Windows helpers: `Build-Store.ps1`, `Install-ForTesting.ps1`, `Run-Portable.ps1` |
| `tests/` | Tests for DSP/buffer, capture/playback (fake PortAudio), real transcription, store/settings/exports, i18n/shortcuts, UI workflows |

## Installation

- **Users:** install from the Microsoft Store (after publication).
- **Testing before submission:** `Package/Install-ForTesting.ps1` (Developer Mode) installs the exact Store package on your PC; `Package/Run-Portable.ps1` runs it without installing.

## Development

```powershell
py -3.12 -m venv .venv ; .venv\Scripts\activate
pip install -r requirements-dev.txt
python tools\fetch_models.py           # 512 MB of speech models, checksums verified
$env:PYTHONPATH="src" ; python -m echorewind
python -m pytest -q tests
```

## Build and packaging

From Windows PowerShell use an isolated 64-bit Python 3.12 environment and the Windows SDK x64 MakeAppx tool. In this folder, run:

```powershell
$buildPython = (Resolve-Path .venv/Scripts/python.exe).Path
.\scripts\Build-Store.ps1 -IdentityName Jotech.EchoRewindPro -Python $buildPython
```

The script downloads and verifies the required models and runtime, runs tests and checks the generated MSIX. The default output folder is Package beside Source. Run `EchoRewindPro.exe --selftest` from the registered build to test its native runtime. See the owner handover for release-specific test results.

## Troubleshooting

| Symptom | What to do |
|---|---|
| "No sound device" | Connect speakers/headphones; EchoRewind retries automatically. Check Settings › Listening › Sound to capture. |
| Waveform flat while sound plays | The sound may play on another output (e.g. a headset's hands-free endpoint). Pick it in Sound to capture. |
| Shortcut shows "Another app already uses this shortcut" | Choose another combination in Settings › Keyboard shortcuts. |
| Transcription error "model files are damaged" | Settings › Apps › EchoRewind Pro › Advanced options › Repair. |
| Anything else | Help & about › Copy diagnostic info, then email haymohsen@gmail.com. Logs: `%LOCALAPPDATA%\EchoRewindPro\logs` (packaged apps: the package's LocalCache folder; use Help & about › Open log folder). |
