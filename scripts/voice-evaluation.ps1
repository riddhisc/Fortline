$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location (Join-Path $Root "frontend")
try {
    npm test -- --run src/voice/evaluation.test.ts
    if ($LASTEXITCODE -ne 0) { throw "Voice evaluation failed with exit code $LASTEXITCODE" }
} finally {
    Pop-Location
}
