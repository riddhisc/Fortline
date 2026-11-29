#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORTLINE="$ROOT/../portline-project/portline"
test -d "$PORTLINE" || { echo "Portline sibling repo not found at $PORTLINE"; exit 1; }
docker compose -f "$PORTLINE/docker-compose.yml" up -d
docker compose -f "$ROOT/docker-compose.yml" up -d
python "$ROOT/scripts/wait-for-api.py" --base-url http://localhost:8000
curl --fail --silent http://localhost:8001/health >/dev/null
echo "Portline and Fortline are healthy. Portline: http://localhost:8080; Fortline: http://localhost:5173"
