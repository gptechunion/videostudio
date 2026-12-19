$ErrorActionPreference = 'Stop'
Push-Location $PSScriptRoot
try {
    if (-not (Test-Path '.venv/Scripts/python.exe')) {
        python -m venv .venv
        if ($LASTEXITCODE) { throw "venv failed" }
    }
    .\.venv\Scripts\python.exe -m pip install --cache-dir .runtime/pip-cache -r requirements.txt
    if ($LASTEXITCODE) { throw "pip failed" }
    npm.cmd ci --prefix renderer --cache .runtime/npm-cache --no-audit --no-fund
    if ($LASTEXITCODE) { throw "npm ci failed" }
} finally { Pop-Location }
