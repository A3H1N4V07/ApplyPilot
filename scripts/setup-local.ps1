$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
foreach ($name in @("backend", "companion")) {
    $folder = Join-Path $root $name
    $venv = Join-Path $folder ".venv"
    if (-not (Test-Path -LiteralPath (Join-Path $venv "Scripts\python.exe"))) {
        & python -m venv $venv
        if ($LASTEXITCODE -ne 0) { throw "Could not create $name environment" }
    }
    $python = Join-Path $venv "Scripts\python.exe"
    & $python -m pip install -r (Join-Path $folder "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Could not install $name dependencies" }
}
& (Join-Path $root "companion\.venv\Scripts\python.exe") -m playwright install chromium
if ($LASTEXITCODE -ne 0) { throw "Could not install Chromium" }
Write-Host "Setup complete. Run: python scripts\run_local.py --origin https://YOUR-FRONTEND.vercel.app"
