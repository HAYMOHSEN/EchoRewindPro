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

The source-suite and simulated scaling results below predate the launcher-manifest correction. The structural verifier, WACK, native English and Arabic GUI checks, registered and portable self-tests and uninstall were run against the corrected candidate.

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

The final unsigned MSIX was registered in Developer Mode for a normal user. Launch via its execution alias passed the installation self-test, including a real speech-worker transcript and two detected output endpoints. Playing the supplied speech fixture during WASAPI capture yielded 42,240 frames in the one-second observation at 48 kHz stereo. The global hotkey registered successfully and Windows reported the package startup task disabled. Both the English and Arabic main windows launched, resized, saved geometry and exited cleanly. The final portable self-test also passed all 11 checks after unpacking the MSIX. The final development registration was removed successfully and its absence verified. These tests used isolated user profiles and do not establish Store-uninstall data removal. Native screenshots and the check-by-check reports are in the local handover Evidence folder.

## Windows App Certification Kit

**Overall PASS, December 3, 2026.** WACK 10.0.28000.2957 ran the complete Desktop Bridge suite on the registered x64 package. All 13 required tests passed. Ten optional tests passed and one optional test, **Blocked executables**, failed. The final MSIX SHA-256 is `e265743e6a06a5c862112142d6b9da890016192bcb6b3bc1669b45cca753aa11`.

A reset run on the earlier candidate identified a required high-DPI warning. The corrected native launcher manifest declares PerMonitorV2 and the older true/pm fallback. Both launcher executables embed that manifest. The final package passed the DPI check after another WACK reset. Windows confirmed the PerMonitorV2 context on the English and Arabic application windows. Comparing the MSIX payloads found that only the two launchers changed. The block map and content-types XML were regenerated with identical effective MIME types.

The optional check reported process-launch imports in CPython, Qt and the speech runtime, plus static text matches. For example, `cmd` is a local variable in the application’s second-instance handler and its speech-worker argument list. During the registered speech self-test the observed child was `EchoRewindPro.exe --engine-worker` inside the package. The app also uses the Windows shell when the user opens its data or log folder. S-mode compatibility remains unverified. Microsoft classifies this Desktop Bridge check as informational for Store onboarding. [Microsoft test guidance](https://learn.microsoft.com/en-us/windows/uwp/debug-test-perf/windows-desktop-bridge-app-tests)

The [per-test summary](wack-summary.json) records the final report hash. The original XML is in the local handover.

The package contains the original wheel notices, CPython license, model notice, font and icon licenses. The model hashes matched the project pins. The owner should retain the corresponding Qt sources and fulfill the source offer made in the bundled notices. See [Qt licensing](https://doc.qt.io/qt-6.10/licensing.html), [Whisper license](https://github.com/openai/whisper#license) and [Silero VAD license](https://github.com/snakers4/silero-vad/blob/master/LICENSE).

## Clean Windows VM

**Blocked on December 3, 2026.** The final x64 MSIX matched the SHA-256 recorded above. VirtualBox 7.2.22 was installed. Its inventory contained no dedicated clean EchoRewind Pro guest. The host reported 2.11 GiB of available physical memory at the latest check, below the 4 GB required for a Windows 11 guest. The Downloads folder and its top-level ZIP archives yielded no ready Windows guest. Guest installation, launch and uninstall remain untested. The earlier WACK and registered-package results came from the development PC. To close this check, use a clean Windows x64 guest with sufficient RAM and a virtual audio endpoint. The handover MSIX is unsigned. Developer Mode registration exercises its payload. Testing ordinary signed installation requires a trusted signed package.

## Upgrade from a previous release

**Same-version installer found in Downloads on December 3, 2026.** The standalone unsigned Downloads MSIX has the confirmed publisher, package name, x64 architecture and version 2.0.0.0. Its SHA-256 is `31e154a8a5ec05214393e17c2d60aa41f7e77975ff6a2455ee3452abb18a5260`. Its payload differs from the final handover. All four workspace MSIX manifests also declare 2.0.0.0. If the Downloads build was already distributed, the final candidate needs a higher package version and renewed qualification before it can be tested as a normal update. The original delivery ZIP contained no MSIX, AppX, MSIX bundle or MSI. The private repository had no release or tag identifying a predecessor. An in-place Windows package upgrade and retention of customer data across that upgrade remain unverified. If an earlier release exists, install it, save a moment and settings, update in place, then reopen the moment and verify the settings.

Two source-level migration checks passed on the development PC. They verified that a version 1 Arabic note retained its transcript and duration after migration, that reopening did not duplicate the note, and that the original database survived a simulated migration error. The targeted pytest run reported 2 passed and 20 deselected.

## Outstanding acceptance

- Use a clean Windows x64 VM or device with speakers or a virtual audio endpoint. Exercise install, repeat launch, real speech capture and replay, save/reopen/export, USB or Bluetooth output changes and uninstall.
- Check Narrator names, focus order and spoken feedback in both languages and the target display settings. Verify physical display scaling and layout on a minimum supported Windows 10 device if that target is retained.
- Confirm the public privacy URL and support contact. The draft email comes from the supplied project. Commercial settings and market availability remain owner decisions.
