<#
  Installs EchoRewind Pro on THIS PC for testing, straight from the unsigned Store package,
  using Windows Developer Mode (no certificate needed). This is the packaged experience the
  Store will give users: Start-menu entry, "Start with Windows", app data redirection, uninstall.

  1. Settings > System > For developers > Developer Mode: On
  2. Right-click this file > Run with PowerShell   (or: powershell -ExecutionPolicy Bypass -File .\Install-ForTesting.ps1)
  Remove later with:  Get-AppxPackage -Name Jotech.EchoRewindPro | Remove-AppxPackage
#>
param(
  [string]$Package = (Join-Path $PSScriptRoot "EchoRewindPro_2.0.1.0_x64.msix"),
  [string]$Folder  = (Join-Path $env:LOCALAPPDATA "EchoRewindPro-TestInstall")
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath $Package)) { throw "Package not found: $Package" }
$dev = Get-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\AppModelUnlock" -ErrorAction SilentlyContinue
if (-not $dev -or $dev.AllowDevelopmentWithoutDevLicense -ne 1) {
  Write-Host "Developer Mode is off. Turn it on in Settings > System > For developers, then run this script again." -ForegroundColor Yellow
  exit 1
}
if (Get-AppxPackage -Name "Jotech.EchoRewindPro") {
  throw "EchoRewind Pro is already installed. Use a clean test account to preserve the existing installation."
}
if (Test-Path -LiteralPath $Folder) { throw "Choose an unused extraction folder with -Folder." }
New-Item -ItemType Directory -Path $Folder | Out-Null
Write-Host "Extracting (about 660 MB)..."
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::ExtractToDirectory($Package, $Folder)
foreach ($meta in @("AppxBlockMap.xml", "[Content_Types].xml")) {
  $p = Join-Path $Folder $meta
  if (Test-Path -LiteralPath $p) { Remove-Item -LiteralPath $p -Force }
}
Add-AppxPackage -Register (Join-Path $Folder "AppxManifest.xml")
Write-Host "Installed. Open EchoRewind Pro from the Start menu." -ForegroundColor Green
Write-Host "Self-test (optional):  EchoRewindPro.exe --selftest   (from Win+R)"
