# Phase 2 baseline test report

- Command: `docker compose run --rm -v <workspace>:/workspace -w /workspace api sh -c "uv pip install --system '.[dev]' && pytest -vv --timeout=60 --tb=short"`
- Date: 2026-11-21
- Environment: Linux API container with PostgreSQL Compose service
- Collected: 21
- Passed: 21
- Failed: 0
- Timed out: 0
- Duration: 14.31 seconds

## Per-test result

All 21 tests passed:

- `tests/test_api.py`: 10 passed
- `tests/test_phase1_auth.py`: 2 passed
- `tests/test_remaining.py`: 4 passed
- `tests/test_rules.py`: 4 passed
- `tests/test_verifier.py`: 1 passed

The existing Starlette/httpx deprecation warning was non-failing.
