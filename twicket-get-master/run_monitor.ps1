# Start FlareSolverr (via docker-compose) and run the twicket monitor
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
Push-Location -Path $PSScriptRoot

Write-Host "Bringing up FlareSolverr via docker-compose..."
docker-compose up -d flaresolverr

Write-Host "Waiting 5 seconds for FlareSolverr to start..."
Start-Sleep -Seconds 5

# Activate venv and run monitor
if (Test-Path -Path .\.venv\Scripts\Activate.ps1) {
    Write-Host "Activating virtualenv"
    . .\.venv\Scripts\Activate.ps1
} else {
    Write-Host "No .venv found in this folder. Please activate your Python environment manually."
}

Write-Host "Starting twicket monitor..."
python .\twicket_monitor.py --config .\config.json

Pop-Location
