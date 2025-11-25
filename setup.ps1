# Setup script for Global Startup Radar (PowerShell)

Write-Host "Setting up Global Startup Radar..." -ForegroundColor Green

# Create data directories
New-Item -ItemType Directory -Force -Path "backend\data\raw_pages" | Out-Null
New-Item -ItemType Directory -Force -Path "backend\data\exports" | Out-Null
New-Item -ItemType Directory -Force -Path "worker\data\raw_pages" | Out-Null
New-Item -ItemType Directory -Force -Path "worker\data\exports" | Out-Null

# Copy .env.example if .env doesn't exist
if (-not (Test-Path ".env")) {
    Write-Host "Creating .env file from .env.example..." -ForegroundColor Yellow
    Copy-Item ".env.example" ".env"
    Write-Host "Please edit .env and add your API keys!" -ForegroundColor Yellow
}

# Initialize backend database
Write-Host "Initializing database..." -ForegroundColor Green
Set-Location backend
python -m backend.db.init_db
Set-Location ..

Write-Host "Setup complete!" -ForegroundColor Green
Write-Host "Next steps:" -ForegroundColor Cyan
Write-Host "1. Edit .env and add your API keys"
Write-Host "2. Run 'docker-compose up' to start all services"
Write-Host "3. Or run services individually (see README.md)"


