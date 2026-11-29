<#
.SYNOPSIS
  Start ArchSynth FastAPI backend (port 8000) and React Vite frontend (port 5173) locally on Windows.
.EXAMPLE
  .\scripts\dev.ps1
  .\scripts\dev.ps1 -BackendOnly
  .\scripts\dev.ps1 -FrontendOnly
#>
[CmdletBinding()]
param(
  [switch]$BackendOnly,
  [switch]$FrontendOnly
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$UvicornExe = Join-Path $BackendDir ".venv\Scripts\uvicorn.exe"

if (-not $FrontendOnly -and -not (Test-Path $UvicornExe)) {
  throw "Backend virtual environment not found at $UvicornExe. Run '.\scripts\install.ps1' first."
}

if ($BackendOnly) {
  Set-Location $BackendDir
  & $UvicornExe archsynth.main:app --reload --port 8000
  exit $LASTEXITCODE
}

if ($FrontendOnly) {
  Set-Location $FrontendDir
  npm run dev
  exit $LASTEXITCODE
}

Write-Host "Starting ArchSynth Backend (http://127.0.0.1:8000) and Frontend (http://localhost:5173)..." -ForegroundColor Cyan
$ShellExe = if (Get-Command pwsh -ErrorAction SilentlyContinue) { "pwsh" } else { "powershell" }

Start-Process -FilePath $ShellExe -WorkingDirectory $BackendDir -ArgumentList @(
  "-NoExit", "-Command", "& '$UvicornExe' archsynth.main:app --reload --port 8000"
)
Start-Process -FilePath $ShellExe -WorkingDirectory $FrontendDir -ArgumentList @(
  "-NoExit", "-Command", "npm run dev"
)
Write-Host "Both servers launched in separate PowerShell windows. Open http://localhost:5173 in your browser." -ForegroundColor Green
