param(
    [switch]$SkipBrowser
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    $Python = "python"
}

$argsList = @(Join-Path $Root "tests\scripts\run_all.py")
if ($SkipBrowser) {
    $argsList += "--skip-browser"
}

& $Python @argsList
exit $LASTEXITCODE
