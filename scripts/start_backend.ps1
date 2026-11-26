# Starts the API + dashboard on http://127.0.0.1:8000 (dashboard) and /docs (Swagger UI).
param([int]$Port = 8000, [switch]$Fresh)
. "$PSScriptRoot\_common.ps1"
$python = Get-ProjectPython
if ($Fresh) {
    Remove-Item -ErrorAction SilentlyContinue data\aiml66.db, data\aiml66.db-wal, data\aiml66.db-shm
    Write-Host "Started with a fresh database." -ForegroundColor Yellow
}
Write-Host "Dashboard: http://127.0.0.1:$Port    API docs: http://127.0.0.1:$Port/docs" -ForegroundColor Cyan
& $python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port $Port
