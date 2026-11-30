# Fortline final report

## Results

| Area | Result | Evidence |
|---|---|---|
| Step A worker/table regression | DONE | Commit `14c8ca1`; worker `Up`; Intake document uploaded→parsed; `/health` heartbeat running |
| Step B live integration | DONE | Five inbound events projected; reverse `shipment.held` processed by Portline; all eight Sahyadri rules fired |
| Step C screens/tools | DONE | Admin scenario controls, Test tool, Settings connection panel; frontend tests/build pass |
| Step D stack/demo | DONE | Seven-service combined stack healthy; demo output captured; preserved named volumes |
| LAST focused tests | DONE | Focused suites passed: 25; post-fix worker checks passed: 11 |
| LAST SQLite full suite | DONE | Post-fix Linux container run: `100 passed, 2 warnings in 88.77s (0:01:28)`; exit code 0 |
| LAST PostgreSQL full suite | DONE | Separate disposable PostgreSQL 16 container: 100 passed, 1 warning, 275.15s |

## SQLite evidence

The required post-fix full SQLite run was executed once in the Linux test container. Exact pytest summary: `100 passed, 2 warnings in 88.77s (0:01:28)`. The warnings were the Starlette/httpx deprecation warning and Python 3.12 SQLite datetime adapter deprecation; there were no failures or timeouts.

## Run

Use `scripts\dev-stack.ps1` or `scripts\demo-run.ps1` on Windows. Do not commit `.env`; configure the five Portline values there. Portline remains a separate sibling repository and was not edited.
