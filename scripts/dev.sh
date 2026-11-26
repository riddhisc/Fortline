#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-5173}"
PYTHON_BIN="${ROOT_DIR}/.venv/bin/python"
if [ ! -x "${PYTHON_BIN}" ]; then
  PYTHON_BIN="python3"
fi

cleanup() {
  if [ -n "${API_PID:-}" ]; then
    kill "${API_PID}" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

echo "Starting Fortline API on http://127.0.0.1:${API_PORT} ..."
(cd "${ROOT_DIR}" && "${PYTHON_BIN}" -m uvicorn app.main:app --reload --port "${API_PORT}") &
API_PID=$!

"${PYTHON_BIN}" "${ROOT_DIR}/scripts/wait-for-api.py" --base-url "http://127.0.0.1:${API_PORT}" --timeout 45

if [ "${NO_SEED:-0}" != "1" ]; then
  EMAIL="${BOOTSTRAP_ADMIN_EMAIL:-admin@nexus.local}"
  PASS="${BOOTSTRAP_ADMIN_PASSWORD:-nexus-admin}"
  TOKEN="$("${PYTHON_BIN}" -c "import json,urllib.request; req=urllib.request.Request('http://127.0.0.1:${API_PORT}/api/v1/auth/login', data=json.dumps({'email':'${EMAIL}','password':'${PASS}'}).encode(), headers={'Content-Type':'application/json'}); print(json.loads(urllib.request.urlopen(req).read())['access_token'])")" || TOKEN=""
  if [ -n "${TOKEN}" ]; then
    curl -fsS -X POST "http://127.0.0.1:${API_PORT}/api/v1/demo/seed" -H "Authorization: Bearer ${TOKEN}" >/dev/null || true
    curl -fsS -X POST "http://127.0.0.1:${API_PORT}/api/v1/exceptions/scan" -H "Authorization: Bearer ${TOKEN}" >/dev/null || true
    echo "Demo data seeded and initial scan complete."
  fi
fi

echo "Starting Fortline web app on http://localhost:${WEB_PORT} ..."
export VITE_API_PROXY="http://127.0.0.1:${API_PORT}"
npm --prefix "${ROOT_DIR}/frontend" run dev -- --port "${WEB_PORT}"
