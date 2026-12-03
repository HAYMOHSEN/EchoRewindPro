<#
  Rebuilds EchoRewind Pro from source on Windows and produces the Store package.
  Needs: 64-bit Python 3.12 from python.org (the "py" launcher), internet access for the
  first run (downloads the Windows Python runtime, packages and speech models, ~1 GB).

  powershell -ExecutionPolicy Bypass -File .\scripts\Build-Store.ps1 -IdentityName "Jotech.EchoRewindPro"
#>
param(
  [Parameter(Mandatory = $true)][string]$IdentityName,
  [string]$Publisher = "CN=73B709AB-BF94-4318-AE43-BAAA136F59D9",
  [string]$Out = "..\Package\EchoRewindPro_2.0.0.0_x64.msix",
  [string]$Python = "",
  [string]$MakeAppx = "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.0.28000.0\x64\makeappx.exe",
  [switch]$SkipTests
)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)
function Run {
  Write-Host ">> py -3.12 $args" -ForegroundColor Cyan
  if ($Python) { & $Python @args } else { & py -3.12 @args }
  if ($LASTEXITCODE -ne 0) { throw "Step failed (exit code $LASTEXITCODE): py -3.12 $args" }
}
Run -m pip install -r requirements-dev.txt
Run tools\fetch_models.py
if (-not $SkipTests) { Run -m pytest -q tests }
$layout = Join-Path "build" ("r" + [guid]::NewGuid().ToString("N").Substring(0, 7))
Run tools\build_windows.py --out $layout --identity-name $IdentityName --publisher $Publisher
Run tools\check_imports.py $layout
if (!(Test-Path -LiteralPath $MakeAppx)) { throw "Install the Windows SDK or pass -MakeAppx with its full path." }
New-Item -ItemType Directory -Path (Split-Path -Parent $Out) -Force | Out-Null
& $MakeAppx pack /d $layout /p $Out /no
if ($LASTEXITCODE) { throw "MakeAppx failed. Use a new output filename for each build." }
Run tools\verify_msix.py $Out --expect-identity $IdentityName --expect-publisher $Publisher --report "$Out.verify.json"
Write-Host "Done: $Out" -ForegroundColor Green
