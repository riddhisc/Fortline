$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$stack = Join-Path $root "docker-compose.stack.yml"
if (-not (Test-Path $stack)) { throw "Combined Fortline/Portline compose file not found at $stack" }
docker compose -f $stack up -d --build
& (Join-Path $root "scripts\wait-for-api.py") --base-url http://localhost:8000
Invoke-WebRequest -UseBasicParsing http://localhost:8001/health | Out-Null
Write-Host "Portline and Fortline are healthy. Portline: http://localhost:8080; Fortline: http://localhost:5173"
docker compose -f $stack ps
