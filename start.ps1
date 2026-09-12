# ExamPilot one-click start (PowerShell)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    Write-Host "Created .env - set LLM_API_KEY and re-run." -ForegroundColor Yellow
    exit 1
}

$py = "python"
if (Get-Command python -ErrorAction SilentlyContinue) { $py = "python" }
elseif (Test-Path "e:\tools\python\python314\python.exe") { $py = "e:\tools\python\python314\python.exe" }

& $py -m pip install -r requirements.txt -q
$env:PYTHONPATH = Join-Path $PSScriptRoot "src"

$indexPath = "data\index\faiss.index"
if (-not (Test-Path $indexPath)) {
    Write-Host "First run: ingesting corpus..." -ForegroundColor Cyan
    if (-not (Test-Path "E:\projects\hello-agents\README.md")) {
        Write-Host "hello-agents missing, using demo_corpus" -ForegroundColor Yellow
        $env:CORPUS_PATH = Join-Path $PSScriptRoot "data\demo_corpus"
    }
    & $py -m repo_pilot.ingest.ingest
}

Write-Host "Starting ExamPilot (Streamlit)..." -ForegroundColor Green
& $py -m streamlit run src/repo_pilot/app.py --server.headless true
