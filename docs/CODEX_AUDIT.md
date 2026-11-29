# Fortline Codex Audit

Date: 2026-11-29

## Repository state

- Branch: `feature/portline-integration`
- Recent commits: `4dec5d0 fix(integration): fail-closed auth and worker checks`, `2cbd337 feat(client): PortlineClient, outbox dispatcher and poll repair`, `3ca7279 test(webhook): close gaps`, `8b90056 feat(webhook): implement Portline inbound webhook with HMAC and idempotency`, `7edcbd5 fix(db): add migration 005 for Portline jobs, legs, ocean fields, snapshots and outbox`, `c2910cd chore(contract): sync pinned Portline contract, add sync script and contract tests`.
- Working tree was clean at the start of this audit.
- `docker compose config --quiet`: passed.

## Live checks

The local services were reachable during this audit:

| Check | Result |
|---|---|
| Fortline `GET http://localhost:8002/health` | HTTP 200, `{"status":"ok"}` |
| Portline `GET http://localhost:8001/health` | HTTP 200, `{"status":"ok"}` |
| Portline `GET http://localhost:8001/api/contract-version` | HTTP 200, schema version `1` |
| Fortline Docker Compose | db, api, frontend running; worker was not listed in the current compose state |

## Test evidence

Commands were run with the repository `.venv`.

- SQLite contract suite: **22 passed**, 1 warning, 15.64s.
- Full SQLite suite: **35 passed, 1 failed** before stopping at `tests/fde/test_fde_audit.py::TestImplementationMode::test_saved_mapping_profile_and_run`. The failure is an assertion that the mapping import should return 200; the actual response is 400.
- A first attempt without elevated local socket access was blocked by Windows `WinError 10013` while AnyIO created its TestClient socketpair. That is an execution-environment restriction, not a test assertion.
- PostgreSQL-specific suite: not yet run with `TEST_DATABASE_URL`; the local PostgreSQL container is reachable and is the next verification step after the first defect is fixed.

## Phase status

| Phase | Status | Evidence |
|---|---|---|
| A Audit | DONE | This document; branch, history, status, compose config, live checks and test summaries recorded. |
| B Step 4 review fixes | PARTIAL | Commit `4dec5d0`; raw-body HMAC, constant-time comparison, fail-closed key check, idempotency checks and background lifespan loop are present. Live direction was previously recorded in `docs/PROGRESS.md`, but the required current scheduler/PostgreSQL evidence is not yet reproduced in this session. |
| C Cross-system rules | DONE (implementation) | Commit `1a88f57`; eight rules, configurable thresholds/enabled configs, both-system evidence, suggested actions, unit tests, and eight playbooks. Full live PostgreSQL rule evidence remains pending. |
| D Journey, UI, Ask Fortline | PARTIAL | Commits `5095b37` and `f6a6f57` add the journey endpoint, Portline status card, circuit/outbox health, and offline recovery UI. Shipment-detail journey UI, cross-system filters, and journey-aware Ask Fortline tools remain. |
| E Scenario runner, fault injector, combined stack | PARTIAL | Commit `e15577d` adds real-Portline scenario runner, webhook fault injector, `.dockerignore`, and dev-stack scripts. Admin buttons, combined Compose file, and `sahyadri` scenario remain. |
| F Tests, docs, verification | PARTIAL | Contract/integration tests, Portline guide, ADR and `scripts/verify.ps1` exist. The verification script does not yet produce the requested feature report, and the full suite currently has the FDE import failure above. |
| G Polish/deployment/demo | PARTIAL | Existing dark emerald UI, demo script, and integration docs exist. Offline UX and the requested final report remain incomplete. |

## First non-DONE item

The first actionable blocker is the existing FDE mapping import failure. After fixing it, implementation continues with Phase B evidence gaps, then Phase C rules, following the prompt order.

## Next step

NEXT STEP: finish the journey UI and Portline integration health surface, then add journey-aware Ask Fortline tools.
