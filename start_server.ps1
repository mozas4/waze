# Waze Server Startup Script
# Usage: .\start_server.ps1

Write-Host "🚗 Starting Waze Server..." -ForegroundColor Cyan
Write-Host ""

# Activate virtual environment
& "$PSScriptRoot\.venv\Scripts\Activate.ps1"

# Run the server
python run_server.py
