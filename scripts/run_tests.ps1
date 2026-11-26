# Runs the full automated test suite (unit, integration, API/system).
. "$PSScriptRoot\_common.ps1"
$python = Get-ProjectPython
& $python -m pytest -p no:warnings -rN @args
exit $LASTEXITCODE
