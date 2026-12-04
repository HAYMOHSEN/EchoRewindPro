# EchoRewind Pro 2.0.1.0 readiness

**The in-place Windows upgrade passed on December 3, 2026.** The exact Store MSIX passed WACK. A separate installed-package run issued a required DPI warning. Clean-machine acceptance remains open.

## Release build

The unsigned Windows Desktop x64 MSIX has package name `Jotech.EchoRewindPro`, publisher `CN=73B709AB-BF94-4318-AE43-BAAA136F59D9` and SHA-256 `dc080f2e6ee45a17d22070c7b0a9fc5d5ed57dc2b700f293199430c4e85c7a9d`. Windows SDK MakeAppx produced the package from the 2.0.1 source. The native launcher resources, app version, manifest and default package filenames were updated. Import, native dependency and MSIX structural verification passed.

On the Windows 11 development PC, 99 source tests passed and one POSIX-only permission test was skipped. The portable build and updated installed app each passed all 11 self-test checks, including offline sample transcription. [Source test results](qualification.xml) · [Installed self-test](registered-selftest.json) · [Portable self-test](portable-selftest.json)

## Upgrade from the Downloads package

**Passed on Windows 11 Home 25H2, build 26200.9974.** The Downloads installer was `EchoRewindPro_2.0.0.0_x64.msix`, SHA-256 `31e154a8a5ec05214393e17c2d60aa41f7e77975ff6a2455ee3452abb18a5260`. Each unsigned package was copied and signed for local testing. Signing added a signature and code integrity catalog and updated the content-types entry. The original and signed block maps matched for each version. [Package comparison](upgrade-2.0.1-packages.json)

Windows installed 2.0.0.0 and then updated it to 2.0.1.0 using Add-AppxPackage without an intervening uninstall. Windows reported status OK and ordinary installed-package registration for both versions under family `Jotech.EchoRewindPro_7ftfft0yzbp2p`. Each package launched through its execution alias and passed its installed self-test.

The test used an isolated profile inside the package family's LocalState directory. The old package's storage code wrote an Arabic transcript, a quarter-second audio clip and the Arabic/light theme preferences. The new package's storage code reopened the same moment ID and verified the title, transcript, duration, 6,000 samples at 24 kHz, decoded audio hash and both preferences. The comparison exercised the packaged storage code programmatically. [Saved data comparison](upgrade-2.0.1-fixture.json)

The test installation, temporary signing certificate and local trust entry were removed and their absence verified. [Cleanup verification](upgrade-2.0.1-cleanup.json)

## Windows App Certification Kit

WACK 10.0.28000.2957 completed five Desktop Bridge runs. Each ran all 24 tests.

| WACK input | Overall | Required tests |
| --- | --- | --- |
| [Final unsigned Store MSIX file](wack-summary.json) | PASS | 13/13 passed |
| [Test-signed MSIX file](wack-summary.json) | PASS | 13/13 passed |
| [Developer Mode registration](wack-summary.json) | PASS | 13/13 passed |
| [Installed signed package after upgrade](wack-summary.json) | WARNING | 12/13 passed, DPI warning |
| [Fresh signed installation, repeat run](wack-summary.json) | WARNING | 12/13 passed, DPI warning |

On the installed signed package, the DPI validator reported that it could not process the launcher under WindowsApps. The launcher embeds both PerMonitorV2 and true/pm. Windows confirmed PerMonitorV2 on the English and Arabic windows under both signed installation and Developer Mode registration. Both windows resized, saved geometry and exited cleanly. Recheck the installed-package warning on a clean Windows host. [Signed window observations](signed-201-dpi.txt)

In each run, ten optional tests passed and the optional **Blocked executables** check flagged bundled runtime references. Microsoft classifies optional Desktop Bridge tests as informational for Store onboarding. S-mode compatibility remains unverified. [Microsoft test guidance](https://learn.microsoft.com/en-us/windows/uwp/debug-test-perf/windows-desktop-bridge-app-tests)

## Installed launcher inspection

A fresh signed installation had the expected package full name and ordinary WindowsApps deployment. The installed launcher's SHA-256 matched the release launcher. Windows SDK Manifest Tool extracted embedded manifest resource 1 directly from the installed executable and validated it successfully. It contained `PerMonitorV2` and the legacy `true/pm` fallback. [Installed launcher inspection](installed-launcher-inspection.json)

The December 3 installed-package retry reproduced the DPI warning on a fresh signed installation. The WACK trace identified an infrastructure exception in `BinaryInfoClass.IsPerMonitorV2DPIAwarenessSet()`. The COM call returned `E_FAIL` while inspecting the WindowsApps launcher. The underlying reason for that error remains open. [DPI validator trace](wack-installed-dpi-trace-201.txt)

After WACK finished, the test app was uninstalled. A separate check confirmed that the temporary certificate was absent from LocalMachine TrustedPeople and CurrentUser My, and the app was absent from the current user's installed packages. [Cleanup verification](wack-installed-repeat-cleanup.json)

## Clean Windows VM

On December 4 the Windows 11 Enterprise Evaluation guest was running with 4 GiB RAM, its network cable disconnected and virtual audio output disabled. EchoRewind was absent at baseline. WACK was already installed, so this guest cannot establish first use on a stock Windows image. The first signed-package attempt ended with access denied (0x80070005) before launch. The test package and temporary certificate were both absent afterward. A retry from a guest-local copy verified the signed MSIX hash and reached Windows administrator consent for the test helper. Windows reported the elevation request was canceled. The retry ended before installation. The guest confirmed the package and temporary certificate were absent. After restarting with a virtual USB keyboard and HD Audio output, Hani signed in. All 11 portable self-tests passed offline on Windows build 26300 from the hash-verified 2.0.1.0 payload. The guest detected a playback device, opened WASAPI loopback capture, and transcribed the bundled sample. Both English and Arabic windows opened and closed. Signed installation and guest WACK remain separate checks. The local handover includes the guest console evidence.

## Remaining release blockers

- Exercise installation, launch, capture, replay, export and uninstall on a clean Windows x64 guest or device with an audio endpoint. The signed upgrade and WACK ran on the development PC.

- Verify USB or Bluetooth output changes, Narrator names and focus order in English and Arabic, and physical display scaling on the minimum supported Windows version.

- Confirm the public privacy URL and working support contact. Pricing and markets remain owner decisions. Retain the corresponding Qt sources for the source offer in the bundled notices.
