# Starts the API, worker and dashboard. Used by the Windows startup task.
# Manual run:  powershell -ExecutionPolicy Bypass -File scripts\start_all.ps1

$project = Split-Path -Parent $PSScriptRoot
Set-Location $project
New-Item -ItemType Directory -Force logs | Out-Null

# Ollama starts with Windows on its own. Give it a moment if this task runs at logon.
Start-Sleep -Seconds 20

& "$project\venv\Scripts\python.exe" run.py all *>> "$project\logs\service.log"
