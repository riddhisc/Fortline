<#
.SYNOPSIS
  Publishes the consolidated MARITERA final release to the existing GitHub repository (origin/main).

.DESCRIPTION
  Run from the ROOT of your MARITERA repository folder (the folder that contains .git).
  Works in Windows PowerShell 5.1 and PowerShell 7.

  What it does, in order, stopping at the first problem:
    1. Confirms this is a git repository, shows the origin remote, and checks the branch is 'main'.
    2. Fetches origin and stops if origin/main has commits you do not have (it never overwrites remote work).
    3. Verifies the release ZIP (SHA-256 if you give one) and refuses a ZIP that contains secrets, databases, caches or node_modules.
    4. Checks the working tree. It stops if there are changes that are NOT part of the release.
       (Changes that already equal the release are fine: that means the release was already applied.)
    5. Copies release files into the working tree. It only adds or overwrites files and NEVER deletes anything.
    6. Stages only the release files, shows the diff summary, and scans the staged changes for secrets.
    7. Asks you to confirm: type PUSH (or COMMIT when -NoPush is used). Anything else stops, leaving the files applied and staged for you to review.
    8. Makes exactly one commit and prints its hash, then (unless -NoPush) runs a plain 'git push origin main'. No force. It never changes the remote.

  Run it first with -WhatIfOnly to see what would happen without changing anything.

.PARAMETER ReleaseZip
  Path to Maritera-final.zip.
.PARAMETER ExpectedSha256
  Optional SHA-256 of the ZIP (see Maritera-final.zip.sha256). Strongly recommended.
.PARAMETER ExpectedRemoteContains
  Optional text that origin's URL must contain (for example your repository name). Stops if it does not.
.PARAMETER CommitMessage
  Commit message. Default: Complete MARITERA final release hardening
.PARAMETER WhatIfOnly
  Verify everything and list what would change, then stop without modifying files.
.PARAMETER NoPush
  Commit locally only. The confirmation then asks you to type COMMIT, and git push is never run.

.EXAMPLE
  cd C:\path\to\MARITERA
  .\Publish-MariteraRelease.ps1 -ReleaseZip C:\Downloads\Maritera-final.zip -ExpectedSha256 <hash> -WhatIfOnly
  .\Publish-MariteraRelease.ps1 -ReleaseZip C:\Downloads\Maritera-final.zip -ExpectedSha256 <hash>
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ReleaseZip,
    [string]$ExpectedSha256 = '',
    [string]$ExpectedRemoteContains = '',
    [string]$CommitMessage = 'Complete MARITERA final release hardening',
    [switch]$WhatIfOnly,
    [switch]$NoPush
)

$ErrorActionPreference = 'Stop'
$TargetBranch = 'main'
$TargetRemote = 'origin'

function Stop-Release([string]$Message) {
    Write-Host ''
    Write-Host "STOPPED: $Message" -ForegroundColor Red
    Write-Host 'Nothing has been pushed.' -ForegroundColor Yellow
    exit 1
}

# Runs git, returns the output lines, and fails on a non-zero exit code.
# Native stderr is not treated as an error by itself (git writes progress and warnings there).
function Invoke-Git {
    $gitArgs = $args
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $output = & git @gitArgs 2>&1
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previous
    }
    if ($code -ne 0) {
        throw "git $($gitArgs -join ' ') failed (exit $code): $($output -join ' ')"
    }
    return @($output | ForEach-Object { "$_" })
}

# Paths that the repository's own .gitignore excludes. These are never copied, staged or committed,
# so a local ignored file is never overwritten and git never refuses the 'add'.
function Get-IgnoredSet([string[]]$Paths) {
    $set = @{}
    for ($i = 0; $i -lt $Paths.Count; $i += 100) {
        $end = [Math]::Min($i + 99, $Paths.Count - 1)
        $chunk = $Paths[$i..$end]
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try { $out = & git -c core.quotepath=false check-ignore '--' @chunk 2>$null; $code = $LASTEXITCODE } finally { $ErrorActionPreference = $previous }
        if ($code -gt 1) { throw "git check-ignore failed (exit $code)" }
        foreach ($line in @($out)) { if ("$line".Trim() -ne '') { $set["$line".Trim('"')] = $true } }
    }
    return $set
}

function Get-Hash([string]$Path) {
    return (Get-FileHash -Algorithm SHA256 -LiteralPath $Path).Hash
}

# ---------------------------------------------------------------------------------------------------
# 1. Repository, remote, branch
# ---------------------------------------------------------------------------------------------------
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Stop-Release 'git is not installed or not on PATH.' }

try { $repoRoot = @(Invoke-Git rev-parse --show-toplevel)[0] } catch { Stop-Release 'This folder is not inside a git repository. Run the script from your MARITERA repository folder.' }
$here = (Get-Location).Path
if ((Resolve-Path -LiteralPath $repoRoot).Path.TrimEnd('\', '/') -ne (Resolve-Path -LiteralPath $here).Path.TrimEnd('\', '/')) {
    Stop-Release "Run this from the repository ROOT.`n  repository root: $repoRoot`n  current folder:  $here"
}

Write-Host '== Repository ==' -ForegroundColor Cyan
Write-Host "Root:   $repoRoot"
Invoke-Git remote -v | ForEach-Object { Write-Host "  $_" }

$remoteUrl = ''
try { $remoteUrl = @(Invoke-Git remote get-url $TargetRemote)[0] } catch { Stop-Release "There is no remote named '$TargetRemote'. The script will not add or change remotes." }
if ($ExpectedRemoteContains -ne '' -and ($remoteUrl.ToLower().IndexOf($ExpectedRemoteContains.ToLower()) -lt 0)) {
    Stop-Release "origin is '$remoteUrl', which does not contain '$ExpectedRemoteContains'. Wrong repository?"
}

$branch = @(Invoke-Git branch --show-current)[0]
Write-Host "Branch: $branch"
if ($branch -ne $TargetBranch) {
    Stop-Release "The current branch is '$branch'. Switch to '$TargetBranch' yourself (git switch $TargetBranch) and re-run. The script will not switch branches."
}

# ---------------------------------------------------------------------------------------------------
# 2. Remote state: never overwrite remote work
# ---------------------------------------------------------------------------------------------------
Write-Host ''
Write-Host '== Remote ==' -ForegroundColor Cyan
try { Invoke-Git fetch $TargetRemote $TargetBranch | Out-Null } catch { Stop-Release "Could not fetch from origin: $($_.Exception.Message)" }
$behind = [int]@(Invoke-Git rev-list --count "HEAD..$TargetRemote/$TargetBranch")[0]
$ahead = [int]@(Invoke-Git rev-list --count "$TargetRemote/$TargetBranch..HEAD")[0]
Write-Host "Local main is $ahead commit(s) ahead of and $behind commit(s) behind origin/main."
if ($behind -gt 0) {
    Stop-Release "origin/main has $behind commit(s) that are not in your local main. Pushing would be rejected (and must never be forced). Review them with:`n  git log --oneline HEAD..origin/main`nthen bring them in with 'git pull --ff-only' (or merge them yourself) and re-run."
}
if ($ahead -gt 0) {
    Write-Host 'These local commits are not on GitHub yet and WILL be pushed together with the release:' -ForegroundColor Yellow
    Invoke-Git log --oneline "$TargetRemote/$TargetBranch..HEAD" | ForEach-Object { Write-Host "  $_" }
}

# ---------------------------------------------------------------------------------------------------
# 3. Release ZIP
# ---------------------------------------------------------------------------------------------------
Write-Host ''
Write-Host '== Release ZIP ==' -ForegroundColor Cyan
if (-not (Test-Path -LiteralPath $ReleaseZip -PathType Leaf)) { Stop-Release "ZIP not found: $ReleaseZip" }
$zipHash = Get-Hash $ReleaseZip
Write-Host "SHA-256: $zipHash"
if ($ExpectedSha256 -ne '') {
    if ($zipHash.ToLower() -ne $ExpectedSha256.Trim().ToLower()) { Stop-Release "The ZIP hash does not match the expected value. Do not use this file.`n  expected: $ExpectedSha256`n  actual:   $zipHash" }
    Write-Host 'Hash matches the expected value.' -ForegroundColor Green
} else {
    Write-Host 'No -ExpectedSha256 given: the ZIP was not integrity-checked against a known hash.' -ForegroundColor Yellow
}

$work = Join-Path ([System.IO.Path]::GetTempPath()) ('maritera-release-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
try {
    Expand-Archive -LiteralPath $ReleaseZip -DestinationPath $work -Force
    $top = @(Get-ChildItem -LiteralPath $work)
    if ($top.Count -eq 1 -and $top[0].PSIsContainer) { $src = $top[0].FullName } else { $src = $work }

    foreach ($required in @('app/main.py', 'alembic/versions/011_foreign_key_indexes.py', 'render.yaml', 'MARITERA_FINAL_FUNCTIONAL_AUDIT.md', 'MARITERA_FINAL_STAGING_CHECKLIST.md')) {
        if (-not (Test-Path -LiteralPath (Join-Path $src $required))) { Stop-Release "The ZIP does not look like the MARITERA release (missing $required)." }
    }

    # 'storage' is forbidden only as the TOP-LEVEL runtime folder: app/storage/ is source code and is fine.
    $forbidden = '(^|[\\/])(\.env|\.git|node_modules|__pycache__|\.venv|\.pytest_cache|\.ruff_cache)([\\/]|$)|^storage[\\/]|\.(db|sqlite|sqlite3|pyc|pem|key)$'
    $files = @(Get-ChildItem -LiteralPath $src -Recurse -File -Force)
    $relative = @{}
    foreach ($f in $files) {
        $rel = $f.FullName.Substring($src.Length).TrimStart('\', '/').Replace('\', '/')
        if ($rel -match $forbidden) { Stop-Release "The ZIP contains a file that must never be published: $rel" }
        $relative[$rel] = $f.FullName
    }
    Write-Host "Release contains $($relative.Count) files."

    # -----------------------------------------------------------------------------------------------
    # 4. Working tree must contain nothing but (already applied) release content
    # -----------------------------------------------------------------------------------------------
    Write-Host ''
    Write-Host '== Working tree ==' -ForegroundColor Cyan
    $statusLines = @(Invoke-Git -c core.quotepath=false status --porcelain=v1 -uall)
    $unexpected = @()
    foreach ($line in $statusLines) {
        if ($line.Length -lt 4) { continue }
        $path = $line.Substring(3).Trim('"')
        $code = $line.Substring(0, 2)
        $winRel = $path.Replace('\', '/')
        if ($code -match 'D' -or $path.Contains(' -> ')) { $unexpected += $line; continue }
        $inRelease = $relative.ContainsKey($winRel)
        $target = Join-Path $repoRoot $winRel
        if ($inRelease -and (Test-Path -LiteralPath $target -PathType Leaf) -and ((Get-Hash $target) -eq (Get-Hash $relative[$winRel]))) { continue }
        $unexpected += $line
    }
    if ($unexpected.Count -gt 0) {
        Write-Host 'These changes are NOT part of the release and are not committed:' -ForegroundColor Red
        $unexpected | ForEach-Object { Write-Host "  $_" }
        Stop-Release "Your working tree has changes that are not part of this release. Commit, stash or discard them yourself first (the script will not touch them), then re-run."
    }
    if ($statusLines.Count -gt 0) { Write-Host "$($statusLines.Count) change(s) already match the release (the release was applied before)." }
    else { Write-Host 'Working tree is clean.' }

    # -----------------------------------------------------------------------------------------------
    # 5. Work out what would change (add / overwrite only, never delete)
    # -----------------------------------------------------------------------------------------------
    $allPaths = @($relative.Keys | Sort-Object)
    $ignored = Get-IgnoredSet $allPaths
    if ($relative.ContainsKey('.gitignore') -and -not $WhatIfOnly) {
        # The release may update .gitignore itself: apply it first so the ignore rules used below are the new ones.
        $giTarget = Join-Path $repoRoot '.gitignore'
        if (-not (Test-Path -LiteralPath $giTarget) -or ((Get-Hash $giTarget) -ne (Get-Hash $relative['.gitignore']))) {
            Copy-Item -LiteralPath $relative['.gitignore'] -Destination $giTarget -Force
            $ignored = Get-IgnoredSet $allPaths
        }
    }
    $toCopy = @()
    $addedCount = 0
    $changedCount = 0
    foreach ($rel in $allPaths) {
        if ($ignored.ContainsKey($rel)) { continue }
        $target = Join-Path $repoRoot $rel
        if (-not (Test-Path -LiteralPath $target -PathType Leaf)) { $toCopy += $rel; $addedCount++ }
        elseif ((Get-Hash $target) -ne (Get-Hash $relative[$rel])) { $toCopy += $rel; $changedCount++ }
    }
    Write-Host "Files to add: $addedCount. Files to overwrite: $changedCount. Files already identical: $($relative.Count - $toCopy.Count - $ignored.Count)."
    if ($ignored.Count -gt 0) {
        Write-Host "$($ignored.Count) release file(s) are excluded by your .gitignore. They are not copied, staged or published, and local copies are left untouched:" -ForegroundColor Yellow
        $ignored.Keys | Sort-Object | Select-Object -First 10 | ForEach-Object { Write-Host "  $_" }
    }

    $trackedOnly = @(Invoke-Git ls-files | Where-Object { -not $relative.ContainsKey($_) })
    if ($trackedOnly.Count -gt 0) {
        Write-Host "$($trackedOnly.Count) tracked file(s) in your repository are not in the release. They are left exactly as they are (nothing is deleted)." -ForegroundColor Yellow
    }

    if ($WhatIfOnly) {
        Write-Host ''
        Write-Host 'WhatIfOnly: nothing was changed. First 40 files that would be added or overwritten:' -ForegroundColor Cyan
        $toCopy | Select-Object -First 40 | ForEach-Object { Write-Host "  $_" }
        Write-Host 'Re-run without -WhatIfOnly to apply, review, and (after you type PUSH) publish.'
        return
    }

    # -----------------------------------------------------------------------------------------------
    # 6. Apply and stage only the release files
    # -----------------------------------------------------------------------------------------------
    foreach ($rel in $toCopy) {
        $target = Join-Path $repoRoot $rel
        $dir = Split-Path -Parent $target
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        Copy-Item -LiteralPath $relative[$rel] -Destination $target -Force
    }
    $stageList = @($allPaths | Where-Object { -not $ignored.ContainsKey($_) })
    for ($i = 0; $i -lt $stageList.Count; $i += 50) {
        $end = [Math]::Min($i + 49, $stageList.Count - 1)
        $chunk = $stageList[$i..$end]
        Invoke-Git add '--' @chunk | Out-Null
    }

    Write-Host ''
    Write-Host '== Staged changes ==' -ForegroundColor Cyan
    $staged = @(Invoke-Git diff --cached --name-status)
    if ($staged.Count -eq 0) { Stop-Release 'Nothing is staged: your repository already contains this exact release and GitHub is up to date with it (nothing to commit).' }
    Invoke-Git diff --cached --stat | Select-Object -Last 25 | ForEach-Object { Write-Host $_ }
    $nA = @($staged | Where-Object { $_ -match '^A' }).Count
    $nM = @($staged | Where-Object { $_ -match '^M' }).Count
    $nOther = $staged.Count - $nA - $nM
    Write-Host "Added: $nA   Modified: $nM   Other: $nOther" -ForegroundColor Green

    # Secret scan on the lines being added (verification scripts and tests hold throwaway test values and are skipped)
    $patterns = @('AKIA[0-9A-Z]{16}', '-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----', 'gsk_[A-Za-z0-9]{20,}', 'sk-[A-Za-z0-9]{32,}', 'gh[pousr]_[A-Za-z0-9]{30,}', 'xox[baprs]-[A-Za-z0-9-]{10,}')
    $skip = '^(docs/verification/|tests/)'
    $hits = @()
    $current = ''
    foreach ($line in (Invoke-Git diff --cached -U0)) {
        if ($line.StartsWith('diff --git ')) { $current = ($line -split ' b/', 2)[-1]; continue }
        if ($current -match $skip) { continue }
        if ($line.StartsWith('+') -and -not $line.StartsWith('+++')) {
            foreach ($pattern in $patterns) { if ($line -match $pattern) { $hits += "$current matches /$pattern/" } }
        }
    }
    $hits = @($hits | Sort-Object -Unique)
    if ($hits.Count -gt 0) {
        $hits | ForEach-Object { Write-Host "  $_" -ForegroundColor Red }
        Write-Host 'Unstage with:  git restore --staged .' -ForegroundColor Yellow
        Stop-Release 'The staged changes look like they contain a secret. Review them and remove it before publishing.'
    }
    Write-Host 'No secret patterns found in the staged changes.' -ForegroundColor Green

    # -----------------------------------------------------------------------------------------------
    # 7. Explicit confirmation (the wording says exactly what will happen)
    # -----------------------------------------------------------------------------------------------
    Write-Host ''
    if ($NoPush) {
        $confirmWord = 'COMMIT'
        Write-Host "About to COMMIT LOCALLY ONLY, without pushing. Message: $CommitMessage" -ForegroundColor Cyan
        Write-Host 'Nothing will be sent to GitHub. The commit stays on this computer; you can push it later yourself.' -ForegroundColor Cyan
    } else {
        $confirmWord = 'PUSH'
        Write-Host "About to commit with the message: $CommitMessage" -ForegroundColor Cyan
        Write-Host "and push to $remoteUrl ($TargetRemote $TargetBranch). No force push is used." -ForegroundColor Cyan
    }
    $answer = Read-Host "Review the summary above. Type $confirmWord to continue (anything else stops)"
    if ($answer -cne $confirmWord) {
        Write-Host ''
        Write-Host 'Stopped by you. Files are applied and staged but NOT committed. Review with:  git status ; git diff --cached --stat' -ForegroundColor Yellow
        Write-Host 'To undo everything (your tree was clean before):  git restore --source=HEAD --staged --worktree .   then   git clean -n   to preview leftover new files.' -ForegroundColor Yellow
        exit 2
    }

    # -----------------------------------------------------------------------------------------------
    # 8. Commit (exactly one) and, unless -NoPush, a plain push (never forced)
    # -----------------------------------------------------------------------------------------------
    try {
        Invoke-Git commit -m $CommitMessage | ForEach-Object { Write-Host $_ }
    } catch {
        Write-Host $_.Exception.Message -ForegroundColor Red
        Stop-Release "The commit failed (is git user.name / user.email configured?). The release files remain staged; fix the problem and run 'git commit -m `"$CommitMessage`"' yourself."
    }
    $commitHash = @(Invoke-Git rev-parse --short HEAD)[0]
    if ($NoPush) {
        Write-Host ''
        Write-Host "Committed locally as $commitHash. NOT pushed (-NoPush): nothing was sent to GitHub." -ForegroundColor Green
        Write-Host 'To publish it later, from this folder:  git push origin main' -ForegroundColor Yellow
        return
    }
    try {
        Invoke-Git push $TargetRemote $TargetBranch | ForEach-Object { Write-Host $_ }
    } catch {
        Write-Host $_.Exception.Message -ForegroundColor Red
        Stop-Release "The push was rejected or failed. Your commit ($commitHash) is safe locally. Do NOT force push. Run 'git fetch origin', review 'git log --oneline HEAD..origin/main', integrate the remote changes, and push again."
    }
    Write-Host ''
    Write-Host "Published commit $commitHash to $TargetRemote/$TargetBranch." -ForegroundColor Green
    Invoke-Git log -1 --stat | Select-Object -First 12 | ForEach-Object { Write-Host $_ }
    Write-Host "Check it on GitHub: $remoteUrl"
}
finally {
    if (Test-Path -LiteralPath $work) { Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue }
}
