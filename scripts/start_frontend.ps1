# The dashboard is served by the backend (no separate frontend server or Node.js needed).
# This script just opens it in the default browser. Start the backend first.
param([int]$Port = 8000)
. "$PSScriptRoot\_common.ps1"
try {
    Invoke-RestMethod "http://127.0.0.1:$Port/api/health" -TimeoutSec 3 | Out-Null
} catch {
    Write-Warning "Backend is not responding on port $Port. Run scripts\start_backend.ps1 in another terminal first."
    exit 1
}
Start-Process "http://127.0.0.1:$Port"
