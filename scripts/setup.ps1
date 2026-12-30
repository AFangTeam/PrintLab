$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$Setup = Join-Path $PSScriptRoot 'setup.py'
if ($env:PRINTLAB_PYTHON) {
    & $env:PRINTLAB_PYTHON -X utf8 $Setup @args
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -X utf8 $Setup @args
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python -X utf8 $Setup @args
} else {
    throw 'Install Python 3.11 or newer, or set PRINTLAB_PYTHON to the interpreter path.'
}
exit $LASTEXITCODE
