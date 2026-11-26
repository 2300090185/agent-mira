# Starts the platform: website http://127.0.0.1:8000 , platform /app , API docs /docs
#   -Fresh   start with an empty database
#   -Public  listen on all network interfaces so phones/laptops on the same Wi-Fi can open it
param([int]$Port = 8000, [switch]$Fresh, [switch]$Public)
. "$PSScriptRoot\_common.ps1"
$python = Get-ProjectPython
if ($Fresh) {
    Remove-Item -ErrorAction SilentlyContinue data\aiml66.db, data\aiml66.db-wal, data\aiml66.db-shm
    Write-Host "Started with a fresh database." -ForegroundColor Yellow
}
$bindHost = "127.0.0.1"
if ($Public) {
    $bindHost = "0.0.0.0"
    $ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254*" } | Select-Object -First 1).IPAddress
    Write-Host "Reachable on your network at: http://$($ip):$Port   (allow Python through Windows Firewall if asked)" -ForegroundColor Yellow
    Write-Host "Demo accounts are hidden from other devices. Use HTTPS + AIML66_COOKIE_SECURE=1 for internet deployment." -ForegroundColor Yellow
    if (-not $env:AIML66_CORS_ORIGINS) { $env:AIML66_CORS_ORIGINS = "http://localhost:$Port,http://127.0.0.1:$Port,http://$($ip):$Port" }
}
Write-Host "Website: http://127.0.0.1:$Port    Platform: http://127.0.0.1:$Port/app    API docs: http://127.0.0.1:$Port/docs" -ForegroundColor Cyan
& $python -m uvicorn app.main:app --app-dir backend --host $bindHost --port $Port
