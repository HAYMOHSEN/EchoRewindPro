<#
  Runs EchoRewind Pro WITHOUT installing it (portable mode): extracts the package to a folder
  and starts EchoRewindPro.exe. Useful for a quick look on any PC. In portable mode
  "Start with Windows" uses the per-user Run key instead of the Store start-up task.
  Usage: powershell -ExecutionPolicy Bypass -File .\Run-Portable.ps1 [-SelfTest]
#>
param(
  [string]$Package = (Join-Path $PSScriptRoot "EchoRewindPro_2.0.0.0_x64.msix"),
  [string]$Folder  = (Join-Path $env:LOCALAPPDATA "EchoRewindPro-Portable"),
  [switch]$SelfTest
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath $Package)) { throw "Package not found: $Package" }
$exe = Join-Path $Folder "EchoRewindPro.exe"
$marker = Join-Path $Folder ".extracted-from"
$item = Get-Item -LiteralPath $Package
$stamp = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
$current = if (Test-Path -LiteralPath $marker) { Get-Content -LiteralPath $marker -Raw } else { "" }
if (-not (Test-Path -LiteralPath $exe) -or ([string]$current).Trim() -ne $stamp) {
  if (Test-Path -LiteralPath $Folder) { throw "Choose an unused folder with -Folder for this build." }
  New-Item -ItemType Directory -Path $Folder | Out-Null
  Write-Host "Extracting (about 660 MB)..."
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  [System.IO.Compression.ZipFile]::ExtractToDirectory($Package, $Folder)
  Set-Content -LiteralPath $marker -Value $stamp
}
if ($SelfTest) { & $exe --selftest } else { & $exe }
