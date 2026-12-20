# Publishing the MARITERA final release to GitHub

**Nothing is pushed automatically.** You run the script yourself, review the summary, and confirm by typing `PUSH`.

## Where the changes are (read this first)

The work was done in a separate working copy that I cannot see your machine from. **Your local repository folder does not contain these changes
unless you applied them yourself.** The only way they reach your machine is `Maritera-final.zip`. That ZIP is one consolidated release: it contains **everything**
(the first hardening pass, the earlier `Maritera-final.zip`, the follow-up round and this final review). It replaces the earlier ZIP; do not apply the two separately.

The script below uses that ZIP as the source of truth and is safe either way:
- If your folder does **not** have the release yet, it applies it (adding and overwriting files only, never deleting) onto a clean tree.
- If your folder **already** has the release, the files are identical, nothing is rewritten, and it only commits and pushes what is not on GitHub yet.
- If you already have *other* uncommitted changes, it stops and leaves them alone.

## Run it

1. Put `Maritera-final.zip`, `Maritera-final.zip.sha256` and `Publish-MariteraRelease.ps1` somewhere (for example `C:\Downloads`).
2. Open PowerShell **in the root of your MARITERA repository folder** (the folder that contains `.git`):
   ```powershell
   cd C:\path\to\MARITERA
   git status                      # should say: nothing to commit, working tree clean
   git branch --show-current       # should print: main
   git remote -v                   # should show your existing GitHub repository
   ```
3. Get the expected hash and do a dry run (changes nothing):
   ```powershell
   $hash = (Get-Content C:\Downloads\Maritera-final.zip.sha256).Split(' ')[0]
   powershell -ExecutionPolicy Bypass -File C:\Downloads\Publish-MariteraRelease.ps1 `
       -ReleaseZip C:\Downloads\Maritera-final.zip -ExpectedSha256 $hash -WhatIfOnly
   ```
   If Windows blocks the script, run `Unblock-File C:\Downloads\Publish-MariteraRelease.ps1` once, or use the `-ExecutionPolicy Bypass` form above (it affects only that one run).
4. Read what it reports, then run it for real:
   ```powershell
   powershell -ExecutionPolicy Bypass -File C:\Downloads\Publish-MariteraRelease.ps1 `
       -ReleaseZip C:\Downloads\Maritera-final.zip -ExpectedSha256 $hash
   ```
   It shows the staged diff summary and then waits. Type `PUSH` to make one commit (`Complete MARITERA final release hardening`) and run `git push origin main`. Anything else stops with the files staged for you to inspect.
   Optional switches: `-ExpectedRemoteContains "<your-repo-name>"` (refuse if origin is a different repository), `-CommitMessage "..."`, and `-NoPush`: commit **locally only**. With `-NoPush` the prompt says so and you type `COMMIT` (typing `PUSH` is refused); it prints the local commit hash and never runs `git push`. Push later yourself with `git push origin main`.

## What it checks, and what it will never do

| It stops if | It never |
|---|---|
| not inside a git repository, or not run from its root | forces a push (`--force`, `--force-with-lease`) |
| `origin` is missing, or does not contain `-ExpectedRemoteContains` | changes, adds or removes a remote |
| the branch is not `main` | switches branches |
| `origin/main` has commits you do not have (it will not overwrite remote work) | deletes any file |
| the ZIP hash differs from `-ExpectedSha256` | stages anything outside the release files |
| the ZIP contains `.env`, databases, keys, caches, `node_modules` or a top-level `storage/` | touches files that your `.gitignore` excludes |
| your working tree has changes that are not part of the release | commits or pushes without you typing `PUSH` (`COMMIT` with `-NoPush`) |
| the staged changes match a secret pattern (AWS key, private key, `gsk_`, `sk-`, `ghp_`, Slack token) | |
| nothing would change (your repository already contains exactly this release) | |

Local commits that are not on GitHub yet are listed and pushed together with the release.
Files in your repository that are not in the release are listed and left exactly as they are.
The throwaway test values under `docs/verification/scripts/` are not real credentials; the secret scan skips that folder and `tests/`.

## If it stops

| Message | What to do |
|---|---|
| working tree has changes that are not part of this release | commit, stash or discard them yourself (`git stash -u`), then re-run |
| origin/main has N commit(s) that are not in your local main | `git log --oneline HEAD..origin/main` to read them, `git pull --ff-only`, re-run. Never force |
| the current branch is not main | `git switch main`, re-run |
| the push was rejected | someone pushed meanwhile. `git fetch origin`, review, integrate, push again. Your commit is safe locally |
| nothing is staged | your repository already has this release; check `git log origin/main` on GitHub |

Undo before committing (your tree was clean before): `git restore --source=HEAD --staged --worktree .` then `git clean -n` (preview) before any `git clean -fd`.

## Manual fallback (same result, no script)

Run these **only after** you have confirmed you are in the correct repository and on `main`, and after you have **reviewed the staged changes**.
If your folder does not contain the release yet, first apply the ZIP onto a **clean** tree. `robocopy` copies and overwrites but never deletes here (there is no `/MIR` or `/PURGE`):
```powershell
Expand-Archive C:\Downloads\Maritera-final.zip -DestinationPath C:\Temp\maritera-release
robocopy C:\Temp\maritera-release\Fortline-main . /E /XD .git node_modules .venv __pycache__ /XF .env nexus.db *.pyc
```
Then:
```powershell
git status
git branch --show-current
git remote -v
git add -A
git diff --cached --stat
git commit -m "Complete MARITERA final release hardening"
git push origin main
```
Before `git commit`, read `git diff --cached --stat` and `git diff --cached --name-only`. Confirm it lists only MARITERA files, shows no `.env`, `.db`, key or cache files, and
that `git status` showed no unrelated changes before you ran `git add -A` (`git add -A` stages everything it sees, including unrelated edits, which is why the script is safer).
If `git push` says it was rejected, stop: do not add `--force`. Fetch, review and integrate the remote changes first.

## How the script was verified

I ran the real script with PowerShell 7.4.6 (on Linux) against a throwaway local "GitHub" repository seeded with your original code, in 14 scenarios, all passing:
dry run changes nothing; wrong hash refused; wrong branch refused and not switched; unrelated local changes refused and preserved; answering anything but `PUSH` stops before any commit;
origin ahead of you refused; full publish (one commit, 389 files at the remote, migration 011 present, no forbidden files, `app/storage` kept); re-run when already published; release already copied by hand;
an earlier unpushed local commit pushed together with the release; a ZIP containing `.env` refused; a staged secret pattern refused before committing; `-NoPush`; the remote URL left unchanged.
Running it for real found and fixed two script defects before release (a one-line git result was read as its first character, and `git add` refused paths your `.gitignore` excludes; the script now skips and reports them) and exposed one repository defect (a `.gitignore` rule that would have kept `docs/storage/*.json` off GitHub; fixed).
**Not verified:** Windows PowerShell 5.1 (the script avoids 7-only syntax but was not run there), your real GitHub remote, and your credentials (Git Credential Manager or SSH are yours to set up).
