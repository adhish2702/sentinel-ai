<#
.SYNOPSIS
  Prepare a Windows machine for SENTINEL AI. Safe to run again: finished steps are kept.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\setup.ps1 -RuntimeDir D:\sentinel -Torch cpu -SkipFrontend
#>
param(
    # Heavy files and the virtual environment. Keep it outside OneDrive and Dropbox.
    [string]$RuntimeDir = (Join-Path $HOME ".sentinel-ai"),
    # auto picks a CUDA build when an NVIDIA driver is present
    [string]$Torch = "auto",
    [switch]$SkipFrontend
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$env:PYTHONUTF8 = "1"

function Invoke-Step([string]$Title, [scriptblock]$Command) {
    Write-Host "==> $Title"
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Title failed with exit code $LASTEXITCODE" }
}

$envFile = Join-Path $root ".env"
if (Test-Path $envFile) {
    # the existing configuration decides where the runtime directory is
    $line = Get-Content $envFile -Encoding UTF8 | Where-Object { $_ -match "^SENTINEL_RUNTIME_DIR=(.+)$" } | Select-Object -First 1
    if ($line) { $RuntimeDir = ($line -split "=", 2)[1].Trim() }
}
if (-not [IO.Path]::IsPathRooted($RuntimeDir)) { $RuntimeDir = Join-Path $root $RuntimeDir }
$venv = Join-Path $RuntimeDir "venv"
$python = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $python)) {
    $candidates = @(@("py", "-3.13"), @("py", "-3.12"), @("python"), @("python3"))
    $base = $null
    foreach ($candidate in $candidates) {
        if (-not (Get-Command $candidate[0] -ErrorAction SilentlyContinue)) { continue }
        $arguments = @($candidate | Select-Object -Skip 1) + @("-c", "import sys; sys.exit(sys.version_info < (3, 12))")
        try { & $candidate[0] @arguments 2>$null } catch { continue }
        if ($LASTEXITCODE -eq 0) { $base = $candidate; break }
    }
    if (-not $base) { throw "Python 3.12 or newer was not found. Install it from https://www.python.org/downloads/" }
    New-Item -ItemType Directory -Force $RuntimeDir | Out-Null
    Invoke-Step "Create the virtual environment in $venv" {
        $arguments = @($base | Select-Object -Skip 1) + @("-m", "venv", $venv)
        & $base[0] @arguments
    }
}
Invoke-Step "Install uv" { & $python -m pip install --quiet --disable-pip-version-check uv }
Invoke-Step "Install the Python packages (several GB with PyTorch)" {
    & $python -m uv pip install --python $python --torch-backend $Torch -r (Join-Path $root "requirements-dev.txt")
}
Invoke-Step "Create .env" { & $python (Join-Path $root "scripts\create_env.py") --runtime-dir $RuntimeDir }

if (-not $SkipFrontend) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw "npm was not found. Install Node.js 22, or run again with -SkipFrontend."
    }
    Invoke-Step "Install the frontend packages" { npm --prefix (Join-Path $root "frontend") ci --no-audit --no-fund }
}

Write-Host @"

Ready. Next steps, from $root :
  `$py = "$python"
  & `$py scripts/dev.py db init            # only without a PostgreSQL server of your own
  & `$py -m alembic upgrade head
  & `$py -m ml_engine.data.download        # public data, resumable
  & `$py -m ml_engine.data.ingest
  & `$py -m mlops.train --pipeline all
  & `$py scripts/dev.py                    # http://localhost:5173
"@
