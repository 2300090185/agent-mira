# First-time setup: creates .venv and installs pinned dependencies.
. "$PSScriptRoot\_common.ps1"

Write-Host "== AIML-66 setup ==" -ForegroundColor Cyan
$basePython = $null
if (Get-Command py -ErrorAction SilentlyContinue) { $basePython = "py" }
elseif (Get-Command python -ErrorAction SilentlyContinue) { $basePython = "python" }
else { throw "Python 3.11+ not found. Install from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')." }

if (-not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Host "Creating virtual environment in .venv ..."
    & $basePython -m venv .venv
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Could not create .venv (this happens if the folder path is very long). Falling back to the global Python."
        Write-Warning "Tip: move the project to a short path such as C:\AIML-66 and run setup again."
        & $basePython -m pip install -r backend\requirements.txt -c backend\requirements-lock.txt
        exit $LASTEXITCODE
    }
}
& .venv\Scripts\python.exe -m pip install --upgrade pip
# requirements.txt = direct dependencies; requirements-lock.txt = exact tested versions of everything.
& .venv\Scripts\python.exe -m pip install -r backend\requirements.txt -c backend\requirements-lock.txt
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env"; Write-Host "Created .env from .env.example" }
Write-Host "Setup complete. Next: scripts\start_backend.ps1" -ForegroundColor Green
