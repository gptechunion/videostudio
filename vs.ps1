$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path $python)) { throw 'Run install.ps1 first.' }
& $python (Join-Path $PSScriptRoot 'orchestrator.py') @args
exit $LASTEXITCODE
