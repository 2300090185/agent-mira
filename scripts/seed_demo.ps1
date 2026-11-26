# Seeds clearly labelled [DEMO] runs (normal, loop, approvals, prohibited, timeout+recovery, drift).
# Works whether or not the backend is running (writes straight to the SQLite database).
. "$PSScriptRoot\_common.ps1"
$python = Get-ProjectPython
$db = if ($env:AIML66_DB_PATH) { $env:AIML66_DB_PATH } else { "data\aiml66.db" }
$env:PYTHONPATH = "backend"
$env:AIML66_NO_AUTO_APP = "1"
& $python -m app.demo.seed $db
