param(
    [int]$ApiPort = 8000,
    [int]$WebPort = 5173,
    [switch]$NoSeed
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}

Write-Host "Starting Fortline API on http://127.0.0.1:$ApiPort ..."
$apiProc = Start-Process -FilePath $Python -ArgumentList "-m", "uvicorn", "app.main:app", "--reload", "--port", "$ApiPort" -WorkingDirectory $Root -PassThru

Write-Host "Waiting for API /health and /ready..."
& $Python (Join-Path $PSScriptRoot "wait-for-api.py") --base-url "http://127.0.0.1:$ApiPort" --timeout 45
if ($LASTEXITCODE -ne 0) {
    Stop-Process -Id $apiProc.Id -Force -ErrorAction SilentlyContinue
    exit $LASTEXITCODE
}

if (-not $NoSeed) {
    Write-Host "Seeding synthetic demo data (idempotent)..."
    $email = if ($env:BOOTSTRAP_ADMIN_EMAIL) { $env:BOOTSTRAP_ADMIN_EMAIL } else { "admin@nexus.local" }
    $password = if ($env:BOOTSTRAP_ADMIN_PASSWORD) { $env:BOOTSTRAP_ADMIN_PASSWORD } else { "nexus-admin" }
    $loginBody = @{ email = $email; password = $password } | ConvertTo-Json
    try {
        $tok = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$ApiPort/api/v1/auth/login" -ContentType "application/json" -Body $loginBody
        $headers = @{ Authorization = "Bearer $($tok.access_token)" }
        Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$ApiPort/api/v1/demo/seed" -Headers $headers | Out-Null
        Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$ApiPort/api/v1/exceptions/scan" -Headers $headers | Out-Null
        Write-Host "Demo data seeded and initial scan complete."
    } catch {
        Write-Warning "Seed skipped or failed: $_"
    }
}

Write-Host "Starting Fortline web app on http://localhost:$WebPort ..."
$env:VITE_API_PROXY = "http://127.0.0.1:$ApiPort"
try {
    npm --prefix (Join-Path $Root "frontend") run dev -- --port $WebPort
} finally {
    Write-Host "Stopping API process ($($apiProc.Id))..."
    Stop-Process -Id $apiProc.Id -Force -ErrorAction SilentlyContinue
}
