# Windows qualification and remaining gates

## Scope

EchoRewind Pro 2.0.0.0, Windows Desktop x64. Tested on Windows 11 25H2 build 26200.9974, using Windows SDK 10.0.28000.0, Python 3.12.10 for source tests and embedded CPython 3.12.12 for the package. The supplied tree had no Git history, installer or model binaries. A complete snapshot preceded the edits. Tests and screenshots from the original delivery were treated as historical.

## Changes

- Text and WAV exports use an exclusively created temporary file in the destination directory. Existing neighboring files survive exports. SQLite recovery distinguishes corruption from operational errors such as a lock and propagates failures to move damaged files aside.
- Backup failures have a localized error message. Duplicate global shortcuts are identified even if Windows rejected the first registration. Keyboard focus uses Qt's supported focus selector and elided status labels expose their full accessible names.
- Speech workers now establish the local pipe before expensive imports and lowering process priority. The Rewind playhead checks the current playback state when its timer fires. Single-instance handover consumes data already queued at connection time.
- The package self-test queries the Windows startup task on a worker thread. Source tests use an isolated single-instance address so testing cannot redirect a running copy.
- Windows build tooling preserves wheel license files, avoids extracting unused Qt SDK trees, supports an isolated interpreter, uses short fresh staging paths and packages with Microsoft MakeAppx. The verifier resolves the declared MIME type of the manifest and block map, including SDK-generated defaults. Local launch and test-install helpers preserve occupied folders and existing installations.
- English and Arabic privacy material now explains backups, diagnostic files and exported-file retention. Published accessibility claims were narrowed to implemented controls. Both Store listings use five matching captures from the running Windows UI with safe demonstration audio.

## Automated checks

| Check | Result |
| --- | --- |
| Python suite, both verified speech models present | 99 passed, 1 skipped. The skipped chmod-based permission case requires POSIX. See docs/qualification.xml. |
| Saved data and exports | Migration, corruption recovery, backup rotation, save/edit/reopen, optional audio, Arabic search, export formats, sibling-file preservation and error handling covered by suite. |
| Engine and UI workflows | English and Arabic recognition, translation, cancellation/recovery, silence, device simulation, rewind, replay, saved moments, onboarding, language/theme switching, tray and second-launch handover covered by suite. |
| Minimum window | Four additional runs at 980 × 660 logical pixels with Qt scale factors 1.0, 1.25, 1.5 and 2.0. Each passed navigation and primary-button visibility checks in both languages. This checks selected controls and simulated scales. |
| Store materials | Both locale field checks passed. All ten selected images are PNG, at least 1366 × 768 and under 50 MB. The transcript images contain output from the speech engine. The screenshot harness used a simulated output device. |
| MSIX | The final file passed MakeAppx and independent verification of block hashes, CRCs, identity, architecture, capabilities, tiles, content types, paths and startup declaration. The only declared capability is runFullTrust. |

The Arabic Accurate demonstration capture failed to produce a usable transcript on one attempt. It was excluded from the Store selection. The separate Accurate translation test passed. The screenshots show the Fast result. Speech quality depends on the recording and the selected model.

## Packaged Windows checks

The final unsigned MSIX was registered in Developer Mode for a normal user. Launch via its execution alias passed the installation self-test, including a real speech-worker transcript and two detected output endpoints. Playing the supplied speech fixture during WASAPI capture yielded 49,920 frames in the one-second observation at 48 kHz stereo. The global hotkey registered successfully and Windows reported the package startup task disabled. Both the English and Arabic main windows launched, resized, saved geometry and exited cleanly. The final portable self-test also passed all 11 checks after unpacking the MSIX. The final development registration was removed successfully and its absence verified. These tests used isolated user profiles and do not establish Store-uninstall data removal. Native screenshots and the check-by-check reports are in the local handover Evidence folder.

Local WACK could not validate this package. Its elevated invocation reported that another instance was already running. That active process was confirmed to belong to a different validation. It was left running. Retry on an available test machine. No WACK pass was recorded.

The package contains the original wheel notices, CPython license, model notice, font and icon licenses. The model hashes matched the project pins. The owner should retain the corresponding Qt sources and fulfill the source offer made in the bundled notices. See [Qt licensing](https://doc.qt.io/qt-6.10/licensing.html), [Whisper license](https://github.com/openai/whisper#license) and [Silero VAD license](https://github.com/snakers4/silero-vad/blob/master/LICENSE).

## Outstanding acceptance

- Use a clean Windows x64 VM or device with speakers or a virtual audio endpoint. Exercise install, repeat launch, real speech capture and replay, save/reopen/export, USB or Bluetooth output changes and uninstall. Test an in-place update from an actual preceding package when available. The original installer was absent. The source-level v1 data migration test covers a narrower scenario.
- Check Narrator names, focus order and spoken feedback in both languages and the target display settings. Verify physical display scaling and layout on a minimum supported Windows 10 device if that target is retained.
- Confirm the public privacy URL and support contact. The draft email comes from the supplied project. Commercial settings and market availability remain owner decisions.
- Run the Windows App Certification Kit from an elevated interactive Windows session and review its XML. Register this exact candidate in a test account, then use these PowerShell commands from an administrator console. Resolve any failures and retest any new artifact.

```powershell
$kit = "${env:ProgramFiles(x86)}\Windows Kits\10\App Certification Kit\appcert.exe"
$fullName = (Get-AppxPackage -Name Jotech.EchoRewindPro).PackageFullName
& $kit reset
& $kit test -packagefullname $fullName -reportoutputpath "$PWD\wack.xml"
```
