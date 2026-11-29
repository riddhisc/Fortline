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

$ReportDir = Join-Path $Root "tests\reports"
New-Item -ItemType Directory -Force $ReportDir | Out-Null
$Report = Join-Path $ReportDir "VERIFICATION_REPORT.md"
"# Fortline verification report`n`nGenerated: $(Get-Date -Format o)`n" | Set-Content $Report
$Failures = 0

function Run-Step([string]$Name, [scriptblock]$Command) {
    Add-Content $Report "## $Name"
    $output = & $Command 2>&1
    $output | Tee-Object -FilePath (Join-Path $ReportDir "$($Name.ToLower().Replace(' ','_')).log")
    $output | Add-Content $Report
    if ($LASTEXITCODE -eq 0) { Add-Content $Report "`nStatus: PASS`n" } else { Add-Content $Report "`nStatus: FAIL`n"; $script:Failures++ }
}

Run-Step "Ruff" { & $Python -m ruff check app tests }
Run-Step "Backend tests" { & $Python -m pytest -q --disable-warnings }
Run-Step "Contract tests" { & $Python -m pytest -q tests\contract --disable-warnings }
if (Test-Path (Join-Path $Root "frontend\package.json")) {
    Run-Step "Frontend build" { Push-Location (Join-Path $Root "frontend"); npm run build; $code=$LASTEXITCODE; Pop-Location; if ($code -ne 0) { throw "Frontend build failed with exit code $code" } }
}
Add-Content $Report "## Summary`n"
if ($Failures -eq 0) { Add-Content $Report "Status: PASS" } else { Add-Content $Report "Status: FAIL ($Failures step(s))" }
if ($Failures -ne 0) { exit 1 }

if (-not $ContractOnly) {
    $argsList = @(Join-Path $Root "tests\scripts\run_all.py")
    if ($SkipBrowser) {
        $argsList += "--skip-browser"
    }
    & $Python @argsList
    exit $LASTEXITCODE
}
