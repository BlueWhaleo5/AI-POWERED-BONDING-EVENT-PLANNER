# Force PowerShell to use UTF-8 for output to avoid encoding issues with non-ASCII characters
$OutputEncoding = [System.Text.Encoding]::UTF8
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Clear-Host
Write-Host "====================================================" -ForegroundColor Cyan
Write-Host "             BondAI Development Startup" -ForegroundColor Cyan
Write-Host "====================================================" -ForegroundColor Cyan
Write-Host ""

# 1. Start Docker Services (MinIO, Redis)
Write-Host "[1/5] Starting Docker services (MinIO, Redis)..." -ForegroundColor Yellow
docker-compose up -d
if ($LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "[WARNING] Could not run docker-compose. Please make sure Docker Desktop is running!" -ForegroundColor Red
    Write-Host "If you already started MinIO & Redis manually, press any key to continue..." -ForegroundColor Gray
    $null = [Console]::ReadKey($true)
} else {
    Write-Host "Docker services started successfully." -ForegroundColor Green
}
Write-Host ""

# 2. Setup Backend Environment Variables
Write-Host "[2/5] Checking Backend configuration (.env)..." -ForegroundColor Yellow
$backendDir = Join-Path $PSScriptRoot "backend"
$envFile = Join-Path $backendDir ".env"
$envExampleFile = Join-Path $backendDir ".env.example"

if (-not (Test-Path $envFile)) {
    Write-Host "File backend/.env does not exist. Copying from .env.example..." -ForegroundColor Blue
    Copy-Item $envExampleFile $envFile
    Write-Host "CREATED FILE: backend/.env" -ForegroundColor Yellow
    Write-Host "PLEASE OPEN [backend/.env] AND FILL IN YOUR API KEYS:" -ForegroundColor Yellow
    Write-Host " - DATABASE_URL, SUPABASE_ANON_KEY (Supabase PostgreSQL)" -ForegroundColor Cyan
    Write-Host " - QDRANT_URL, QDRANT_API_KEY (Qdrant Cloud)" -ForegroundColor Cyan
    Write-Host " - GOOGLE_API_KEY (Gemini API)" -ForegroundColor Cyan
    Write-Host "After configuring and saving the file, press any key to continue setup..." -ForegroundColor White
    $null = [Console]::ReadKey($true)
} else {
    Write-Host "backend/.env is present." -ForegroundColor Green
}
Write-Host ""

# 3. Setup Backend (venv & dependencies)
Write-Host "[3/5] Setting up Python Virtual Environment (venv) and dependencies..." -ForegroundColor Yellow
cd $backendDir

$venvDir = Join-Path $backendDir "venv"
if (-not (Test-Path $venvDir)) {
    Write-Host "Creating Python Virtual Environment (venv)..." -ForegroundColor Blue
    python -m venv venv
}

Write-Host "Installing/updating backend requirements..." -ForegroundColor Blue
if (-not (Test-Path ".\venv\Scripts\pip.exe")) {
    & ".\venv\Scripts\python.exe" -m ensurepip --upgrade
    & ".\venv\Scripts\python.exe" -m pip install -r requirements.txt
    & ".\venv\Scripts\python.exe" -m playwright install chromium
}


# 4. Optional Seeding
Write-Host ""
Write-Host "Do you want to seed initial venue data from OpenStreetMap? (Y/N) - Choose Y if you haven't seeded yet (first time only, might take a while)" -ForegroundColor Yellow
$seedChoice = Read-Host
if ($seedChoice -eq 'Y' -or $seedChoice -eq 'y') {
    Write-Host "Running seed script (requires Supabase & Qdrant to be configured)..." -ForegroundColor Blue
    & ".\venv\Scripts\python.exe" scripts/seed_venues.py
}
cd $PSScriptRoot
Write-Host ""

# 5. Start Backend FastAPI
Write-Host "[4/5] Starting Backend FastAPI in a new window..." -ForegroundColor Yellow
Start-Process powershell -WorkingDirectory $backendDir -ArgumentList "-NoExit", "-Command", "`$OutputEncoding = [System.Text.Encoding]::UTF8; [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Write-Host '--- BONDAI BACKEND API SERVER ---' -ForegroundColor Cyan; .\venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000"

# 6. Setup and Start Frontend
Write-Host "[5/5] Starting Frontend Next.js in a new window..." -ForegroundColor Yellow
$frontendDir = Join-Path $PSScriptRoot "frontend"

Start-Process powershell -WorkingDirectory $frontendDir -ArgumentList "-NoExit", "-Command", "`$OutputEncoding = [System.Text.Encoding]::UTF8; [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Write-Host '--- BONDAI FRONTEND CLIENT ---' -ForegroundColor Cyan; npm install; npm run dev"

# 6. Start Celery Worker
# NOTE: On Windows, Celery's default prefork pool fails with WinError 5 (Access denied).
# We must use -P solo (single-threaded, no multiprocessing) which works reliably on Windows.
Write-Host "[6/6] Starting Celery AI Worker (solo pool) in a new window..." -ForegroundColor Yellow
Start-Process powershell -WorkingDirectory $backendDir -ArgumentList "-NoExit", "-Command", "`$OutputEncoding = [System.Text.Encoding]::UTF8; [Console]::OutputEncoding = [System.Text.Encoding]::UTF8; Write-Host '--- BONDAI CELERY WORKER (AI Queue, solo pool) ---' -ForegroundColor Magenta; .\\venv\\Scripts\\celery.exe -A app.workers.celery_app worker -Q celery,ai --loglevel=info -P solo"

Write-Host ""
Write-Host "====================================================" -ForegroundColor Green
Write-Host "            BondAI Started Successfully! " -ForegroundColor Green
Write-Host "====================================================" -ForegroundColor Green
Write-Host " - Frontend:   http://localhost:3000" -ForegroundColor Cyan
Write-Host " - Backend:    http://localhost:8000" -ForegroundColor Cyan
Write-Host " - API Docs:   http://localhost:8000/api/docs" -ForegroundColor Cyan
Write-Host " - MinIO UI:   http://localhost:9001 (bondai / bondai_secret)" -ForegroundColor Cyan
Write-Host "====================================================" -ForegroundColor Green
Write-Host "Press any key to close this management window..." -ForegroundColor Gray
$null = [Console]::ReadKey($true)
