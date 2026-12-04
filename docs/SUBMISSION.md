## Reproduce the build

Clone this branch to a short path, for example `C:\er`. Install 64-bit Python 3.12 and the Windows SDK with x64 MakeAppx (tested SDK 10.0.28000.0). Run the following in PowerShell from the directory containing `Source`. The initial build downloads the runtime, wheels and speech models and verifies pinned inputs. Allow several GB for staging. Use a new output filename when a previous candidate already exists.

```powershell
py -3.12 -m venv .venv
$buildPython = (Resolve-Path .venv\Scripts\python.exe).Path
.\Source\scripts\Build-Store.ps1 -Python $buildPython -IdentityName Jotech.EchoRewindPro
```

The default output is beside Source in `Package`. Pass `-MakeAppx` with an absolute SDK executable path if needed. The build script runs pytest, constructs a standalone runtime, checks imports and native DLL dependencies, packs the layout and verifies the MSIX. A rebuild can produce a different hash because package timestamps and build metadata vary. Requalify any regenerated file. To run only the tests after setup, use `& $buildPython -m pytest -q Source/tests`.

## When you decide to submit

1. Close the gates in docs/QUALIFICATION.md. Confirm a public HTTPS privacy policy and working support contact for this exact product. The privacy HTML and support HTML in `Store/web` are local drafts. Review their contact details before hosting them yourself. A private source repository cannot serve as the customer privacy policy.
2. Open your existing EchoRewind Pro product in Partner Center. Verify the identity above and that its version can be accepted relative to existing submissions. Select the packaged desktop/MSIX route and put the verified MSIX in **Packages**.
3. Use `Store/en-US` and `Store/ar-SA` for each language's listing. Use the file for each matching field, including description, features, search terms and release notes. Match the five captions by number to `Store/Screenshots/English` or `Arabic`. Use the 300-pixel Store tile in `Store/Icons`. Optional artwork is stored separately.
4. Review the privacy answers and category in `Store/Properties_AgeRating_Pricing.md`. Supply confirmed links under Properties, complete the age questionnaire, and retain your chosen pricing, markets and availability. Verify claims against the final qualification report.
5. Use `Store/Certification` for tester notes and the full-trust capability rationale. Review the package and both localized listings before manually submitting on your schedule.

Microsoft references: [MSIX readiness checklist](https://learn.microsoft.com/en-us/windows/apps/publish/store-readiness-checklist), [Store listing fields](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/msix/add-and-edit-store-listing-info), [screenshot requirements](https://learn.microsoft.com/en-us/windows/apps/publish/publish-your-app/screenshots-and-images), [local WACK instructions](https://learn.microsoft.com/en-us/windows/uwp/debug-test-perf/windows-app-certification-kit).
