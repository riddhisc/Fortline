param(
    [switch]$SkipBrowser,
    [switch]$ContractOnly
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}

Write-Host "Running Fortline Portline contract & webhook tests..." -ForegroundColor Cyan
& $Python -m pytest (Join-Path $Root "tests\contract") -v
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if (-not $ContractOnly) {
    $argsList = @(Join-Path $Root "tests\scripts\run_all.py")
    if ($SkipBrowser) {
        $argsList += "--skip-browser"
    }
    & $Python @argsList
    exit $LASTEXITCODE
}
