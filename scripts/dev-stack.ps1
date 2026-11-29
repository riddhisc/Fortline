$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$portline = Join-Path $root "..\portline-project\portline"
if (-not (Test-Path $portline)) { throw "Portline sibling repo not found at $portline" }
docker compose -f (Join-Path $portline "docker-compose.yml") up -d
docker compose -f (Join-Path $root "docker-compose.yml") up -d
& (Join-Path $root "scripts\wait-for-api.py") --base-url http://localhost:8000
Invoke-WebRequest -UseBasicParsing http://localhost:8001/health | Out-Null
Write-Host "Portline and Fortline are healthy. Portline: http://localhost:8080; Fortline: http://localhost:5173"
