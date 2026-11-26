#!/usr/bin/env bash
set -euo pipefail
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
docker run --rm --ipc=host \
  -v "${ROOT_DIR}:/work" \
  -w /work \
  mcr.microsoft.com/playwright:v1.49.0-noble \
  bash -lc "pip install -e '.[dev]' && cd frontend && npm ci && npx playwright test ../tests/e2e ../tests/a11y ../tests/visual"
