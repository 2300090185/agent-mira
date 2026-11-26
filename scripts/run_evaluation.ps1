# Runs the O2-vs-O3 evaluation harness and writes evaluation/results/*.json|csv and evaluation/reports/*.md
param([int]$Repetitions = 5)
. "$PSScriptRoot\_common.ps1"
$python = Get-ProjectPython
& $python evaluation\run_evaluation.py --repetitions $Repetitions
exit $LASTEXITCODE
