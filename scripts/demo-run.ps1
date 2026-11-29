$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$compose = Join-Path $root "docker-compose.stack.yml"
docker compose -f $compose up -d --build
& (Join-Path $root "scripts\wait-for-api.py") --base-url http://localhost:8000 --timeout 90
Invoke-WebRequest -UseBasicParsing http://localhost:8001/health | Out-Null
$login = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/auth/login -ContentType "application/json" -Body '{"email":"admin@nexus.local","password":"nexus-admin"}'
$headers = @{ Authorization = "Bearer $($login.access_token)" }
foreach ($scenario in @("happy-export", "late-truck", "import-pickup", "customs-hold")) {
  try {
    $result = Invoke-RestMethod -Method Post -Uri "http://localhost:8000/api/v1/integrations/portline/scenarios/$scenario" -Headers $headers
    Write-Host "SCENARIO $scenario -> $($result.job_ref)"
  } catch {
    Write-Host "SCENARIO $scenario -> FAILED: $($_.Exception.Message)"
  }
}
Write-Host "Fortline: http://localhost:5173"
Write-Host "Fortline API: http://localhost:8000"
Write-Host "Portline: http://localhost:8080"
Write-Host "Checklist: Overview route board; Exception desk Cross-system filter; Journey with JOB-2026-000047; Integrations admin scenarios and Test tool; Settings Portline connection."
docker compose -f $compose ps
