# Phase 3 final test report

- Command: `docker compose run --rm -v <workspace>:/workspace -w /workspace api sh -c "uv pip install --system '.[dev]' && ruff check app tests alembic scripts eval && pytest -q --timeout=60 --tb=short"`
- Date: 2026-11-21
- Environment: Docker API container with PostgreSQL Compose service
- Collected: 33
- Passed: 33
- Failed: 0
- Timed out: 0
- Pytest duration: 25.79 seconds
- Ruff: passed
- Frontend `npm run build`: passed; Vite emitted only the existing bundle-size warning.

## Before/after comparison

| Measure | Before Phase 3 | After Phase 3 |
|---|---:|---:|
| Tests collected | 30 | 33 |
| Passed | 30 | 33 |
| Failed | 0 | 0 |
| Timed out | 0 | 0 |
| Pytest duration | 19.70s | 25.79s |

All 30 pre-existing Phase 1/2 tests still pass. Three Phase 3 tests were added in `tests/test_phase3_documents.py` for upload validation, duplicate/authenticated file access, and digital-PDF processing to parsed text.

## Behavior changes

- The legacy Intake PDF-to-CSV path remains available, but its PDF text extraction now uses the same PyMuPDF engine as the Phase 3 worker; pdfplumber/pypdf are no longer used for that path.
- New document uploads return `202` and are processed asynchronously by the database-backed worker.
- Document files are stored under the private local volume and require JWT authentication to download.

## Deferred by scope

LLM calls, classification, structured extraction fields, confidence scoring beyond OCR word confidence, `DOC_*` exception rules, agents, and Phase 4 features remain deferred.

## Running locally

```powershell
docker compose up -d --build
Start-Process http://localhost:5173/documents
```

The API is at `http://localhost:8000`, health is `http://localhost:8000/health`, and the worker is the `worker` Compose service. The demo admin login remains `admin@nexus.local` / `nexus-admin` when using the default Compose environment.
