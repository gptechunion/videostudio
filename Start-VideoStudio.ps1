param([int]$Port = 8765)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run install.ps1 first.' }
& $python -X utf8 (Join-Path $PSScriptRoot 'web_app.py') --port $Port
exit $LASTEXITCODE
