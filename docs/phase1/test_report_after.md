# Phase 1 final test report

- Command: `docker compose run --rm -v <workspace>:/workspace -w /workspace api sh -c "uv pip install --system '.[dev]' && pytest -q --timeout=60 --tb=short"`
- Date: 2026-11-21
- Environment: Linux API container, PostgreSQL Compose service available
- Collected: 21
- Passed: 21
- Failed: 0
- Timed out: 0
- Duration: 13.32 seconds

## Per-test result

All 21 collected tests passed:

- `tests/test_api.py`: 10 passed
- `tests/test_phase1_auth.py`: 2 passed
- `tests/test_remaining.py`: 4 passed
- `tests/test_rules.py`: 4 passed
- `tests/test_verifier.py`: 1 passed

The host Windows run remains unable to exercise Starlette TestClient because this managed environment blocks `socket.socketpair()` and local host sockets. The same suite passed inside the Linux API container.

## Before/after comparison

| Measure | Before | After |
|---|---:|---:|
| Tests collected | 19 | 21 |
| Passed | 1 | 21 |
| Failed | 0 | 0 |
| Timed out | 1 | 0 |
| Not run | 17 | 0 |
| Duration | approximately 100.4s | 13.32s |

## Test changes

- The original 19 tests were retained and all pass after the shared test client was updated to obtain a JWT once and attach it to subsequent requests.
- Two Phase 1 tests were added for route authentication coverage and public health/login reachability.
- The timeout is now configured globally at 60 seconds in `pyproject.toml`.
- The Windows fixture documents and works around the host’s socket limitation where possible; production Uvicorn is unchanged.

## Warnings

The suite reports the existing Starlette/httpx deprecation warning. No test failed because of it.
