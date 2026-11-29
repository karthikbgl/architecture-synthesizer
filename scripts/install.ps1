<#
.SYNOPSIS
  Native Windows PowerShell local installer for ArchSynth (no Make or WSL required).
.EXAMPLE
  .\scripts\install.ps1
  .\scripts\install.ps1 -PipIndexUrl "https://artifactory.example.com/api/pypi/simple"
#>
[CmdletBinding()]
param(
  [string]$PipIndexUrl = $(if ($env:PIP_INDEX_URL) { $env:PIP_INDEX_URL } else { "https://pypi.org/simple" }),
  [string]$PipTrustedHost = $(if ($env:PIP_TRUSTED_HOST) { $env:PIP_TRUSTED_HOST } else { "" }),
  [switch]$SkipFrontend,
  [switch]$SkipMigrate
)

$ErrorActionPreference = "Stop"
$RootDir = Split-Path -Parent $PSScriptRoot
Push-Location $RootDir

try {
  # Locate Python 3.9+ (prefer py launcher on Windows)
  $PythonCmd = $null
  $PythonArgs = @()
  if (Get-Command py -ErrorAction SilentlyContinue) {
    $PythonCmd = "py"
    $PythonArgs = @("-3")
  } elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $PythonCmd = "python"
  } elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
    $PythonCmd = "python3"
  } else {
    throw "Python 3.9+ not found on PATH. Install from https://www.python.org/downloads/windows/ and check 'Add Python to PATH'."
  }

  $ScriptArgs = @("scripts/install.py", "--pip-index-url", $PipIndexUrl)
  if ($PipTrustedHost) {
    $ScriptArgs += @("--pip-trusted-host", $PipTrustedHost)
  }
  if ($SkipFrontend) {
    $ScriptArgs += "--skip-frontend"
  }
  if ($SkipMigrate) {
    $ScriptArgs += "--skip-migrate"
  }

  & $PythonCmd @PythonArgs @ScriptArgs
  if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
  }
} finally {
  Pop-Location
}
