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

WACK 10.0.28000.2957 completed six Desktop Bridge runs. Each ran all 24 tests.

| WACK input | Overall | Required tests |
| --- | --- | --- |
| [Final unsigned Store MSIX file](wack-summary.json) | PASS | 13/13 passed |
| [Test-signed MSIX file](wack-summary.json) | PASS | 13/13 passed |
| [Developer Mode registration](wack-summary.json) | PASS | 13/13 passed |
| [Installed signed package after upgrade](wack-summary.json) | WARNING | 12/13 passed, DPI warning |
| [Fresh signed installation, repeat run](wack-summary.json) | WARNING | 12/13 passed, DPI warning |
| [Windows 11 Enterprise Evaluation guest, signed installation](wack-summary.json) | WARNING | 12/13 passed, DPI warning |

On the installed signed package, the DPI validator reported that it could not process the launcher under WindowsApps. The launcher embeds both PerMonitorV2 and true/pm. Windows confirmed PerMonitorV2 on the English and Arabic windows under both signed installation and Developer Mode registration. Both windows resized, saved geometry and exited cleanly. The separate Windows evaluation guest also reproduced this warning. [Signed window observations](signed-201-dpi.txt)

In each run, ten optional tests passed and the optional **Blocked executables** check flagged bundled runtime references. Microsoft classifies optional Desktop Bridge tests as informational for Store onboarding. S-mode compatibility remains unverified. [Microsoft test guidance](https://learn.microsoft.com/en-us/windows/uwp/debug-test-perf/windows-desktop-bridge-app-tests)

## Installed launcher inspection

A fresh signed installation had the expected package full name and ordinary WindowsApps deployment. The installed launcher's SHA-256 matched the release launcher. Windows SDK Manifest Tool extracted embedded manifest resource 1 directly from the installed executable and validated it successfully. It contained `PerMonitorV2` and the legacy `true/pm` fallback. [Installed launcher inspection](installed-launcher-inspection.json)

The December 3 installed-package retry reproduced the DPI warning on a fresh signed installation. The WACK trace identified an infrastructure exception in `BinaryInfoClass.IsPerMonitorV2DPIAwarenessSet()`. The COM call returned `E_FAIL` while inspecting the WindowsApps launcher. The underlying reason for that error remains open. [DPI validator trace](wack-installed-dpi-trace-201.txt)

After WACK finished, the test app was uninstalled. A separate check confirmed that the temporary certificate was absent from LocalMachine TrustedPeople and CurrentUser My, and the app was absent from the current user's installed packages. [Cleanup verification](wack-installed-repeat-cleanup.json)

## Clean Windows VM

**Signed installation, launch and uninstall passed on December 4.** The offline Windows 11 Enterprise Evaluation guest (build 26300, 4 GiB RAM) had WACK preinstalled and no prior EchoRewind registration. Following two incomplete attempts, the verified test-signed 2.0.1.0 MSIX installed for the current user with Developer Mode registration off. All 11 installed self-tests passed, including sample speech transcription, saved moments and device detection. English and Arabic windows both opened. All 11 portable checks also passed, and both portable windows closed after launch. In the installed run the virtual HD Audio endpoint opened at 44.1 kHz stereo. Its one-second idle observation recorded zero frames. A separate portable run captured 62,622 frames through the same endpoint while the bundled speech fixture played.

**Guest installed-package WACK returned WARNING.** The complete suite ran all 24 tests. Twelve required checks passed, and DPI awareness returned a warning. Ten optional checks passed and Blocked executables failed. The guest DPI trace recorded the same COM E_FAIL at the kit's PerMonitorV2 inspection call as the development PC. The package and temporary trusted certificate were both absent after cleanup. This guest supplies independent deployment evidence. First use on a stock Windows image remains unverified because the guest already contained WACK.

## Remaining release blockers

- Complete the user-driven capture, replay, save/reopen and export workflow and confirm first-use behavior on a stock Windows x64 image. The offline evaluation guest verified signed installation, launch and uninstall.

- Verify USB or Bluetooth output changes, Narrator names and focus order in English and Arabic, and physical display scaling on the minimum supported Windows version.

- Confirm the public privacy URL and working support contact. Pricing and markets remain owner decisions. Retain the corresponding Qt sources for the source offer in the bundled notices.
