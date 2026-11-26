$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)

docker run --rm --ipc=host `
  -v "${Root}:/work" `
  -w /work `
  mcr.microsoft.com/playwright:v1.49.0-noble `
  bash -lc "pip install -e '.[dev]' && cd frontend && npm ci && npx playwright test ../tests/e2e ../tests/a11y ../tests/visual"
