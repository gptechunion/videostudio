param([int]$Port = 8765, [switch]$NoBrowser)
$ErrorActionPreference = 'Stop'
$python = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python) -or -not (Test-Path (Join-Path $PSScriptRoot 'renderer/node_modules/remotion'))) {
    & (Join-Path $PSScriptRoot 'install.ps1')
}
$browserArgs = @()
if (-not $NoBrowser) { $browserArgs += '--open' }
& $python -X utf8 (Join-Path $PSScriptRoot 'web_app.py') --port $Port @browserArgs
exit $LASTEXITCODE
