# Fortline (NEXUS AI) — Repository Map

> Generated in Prompt 1, Step 0 (Discovery).

## 1. Folder Structure

| Path | Purpose |
| --- | --- |
| `app/` | FastAPI backend (`main.py`, `worker.py`, `api/`, `auth/`, `core/`, `db/`, `investigation/`, `llm/`, `models/`, `rules/`, `services/`, `storage/`) |
| `frontend/` | React 18 + TypeScript + Vite + Tailwind CSS web application (`src/pages/`, `src/components/`, `src/api.ts`, `e2e/`) |
| `alembic/` | Database migrations (`001`–`003`) |
| `data/` | Deterministic synthetic shipment generator (`generator.py`) and sample files (`samples/customer_shipments.csv`, `samples/invoice_SHP-1001.pdf`) |
| `docs/` | Architecture decisions (`decisions.md`), demo script (`demo-script.md`), phase docs (`phase1/`, `phase2/`, `phase3/`) |
| `eval/` | Investigation tool-selection evaluation scripts and `results.json` |
| `scripts/` | Helper scripts for sample PDF generation and synthetic document degradation |
| `tests/` | Existing backend `pytest` suite (`test_api.py`, `test_phase1_auth.py`, `test_phase2_api.py`, `test_phase2_rules.py`, `test_phase3_documents.py`, `test_remaining.py`, `test_rules.py`, `test_verifier.py`) |
| `.github/workflows/` | GitHub Actions CI (`ci.yml`) |

## 2. Tech Stack

- **Backend:** Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2.0, Alembic, Pydantic Settings, PyJWT, `argon2-cffi`, `httpx`, `structlog`, `pypdf`, `pdfplumber`, `PyMuPDF` (`fitz`), `pytesseract`, `Pillow`, `reportlab`.
- **Database:** SQLite (`sqlite:///./nexus.db`) by default for local dev; PostgreSQL 16 (`postgresql+psycopg://...`) in Docker Compose and CI.
- **Worker:** `python -m app.worker` polls `jobs` table for document parsing/OCR jobs.
- **Frontend:** React 18, TypeScript, Vite 5, Tailwind CSS 3, TanStack React Query 5, React Router 6, Recharts, Lucide icons.
- **Testing:** `pytest` + `pytest-asyncio` + `pytest-timeout`, `ruff` (lint), `vitest` + `@testing-library/react` + `jsdom` (frontend unit), `@playwright/test` (E2E).

## 3. Ports

| Service | Default Port | Notes |
| --- | --- | --- |
| FastAPI API | `8000` | `8010` used by Playwright E2E config |
| Vite Frontend (dev) | `5173` | Falls back to `5174+` if `5173` is occupied |
| Frontend (Docker Nginx) | `5173` (host) -> `80` (container) | Proxies `/api` and `/health` via Nginx |
| PostgreSQL (Docker) | `5432` | `nexus:nexus@localhost:5432/nexus` |

## 4. Environment Variables

Defined in `.env` / `.env.example` and `app/core/config.py`:

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./nexus.db` | SQLAlchemy connection string |
| `API_KEY` | `nexus-demo-key` | Demo/integration API key |
| `DEMO_MODE` | `true` | Enables demo seed endpoints |
| `ENABLE_SIMULATOR` | `true` | Enables carrier simulator routes |
| `LLM_PROVIDER` | `fake` | `fake` (deterministic template) or `groq` |
| `LLM_API_KEY` | `""` | Optional LLM provider key |
| `LLM_MODEL` | `""` | Optional LLM model override |
| `JWT_SECRET_KEY` | `change-me-in-development-secret-key-32` | HS256 signing secret |
| `BOOTSTRAP_ADMIN_EMAIL` | `admin@nexus.local` | Initial local admin user |
| `BOOTSTRAP_ADMIN_PASSWORD` | `nexus-admin` | Initial local admin password |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend origins |
| `SYNC_BACKOFF_SECONDS` | `0.4` | Carrier sync retry backoff |
| `SYNC_TIMEOUT_SECONDS` | `1.0` | Carrier sync HTTP timeout |
| `DOCUMENT_STORAGE_PATH` | `./storage/documents` | Local document storage directory (local backend / development only; production uses the S3 variables) |
| `MAX_UPLOAD_MB` | `10` | Max document upload size |
| `MAX_PAGES` | `20` | Max PDF pages |
| `MAX_IMAGE_PIXELS` | `40000000` | Max image pixel count |
| `VITE_API_PROXY` | `http://127.0.0.1:8000` | Vite dev proxy target |

## 5. Seed Commands

- **API endpoint:** `POST /api/v1/demo/seed` (requires authenticated bearer token), followed by `POST /api/v1/exceptions/scan` (or click **Load demo data** on Ask Fortline).
- **Generator:** `data/generator.py` seeds 201 synthetic shipments (random seed `42`).

## 6. Existing Tests & How They Run

- **Backend (`pytest`):**
  ```powershell
  .\.venv\Scripts\python -m pytest -q
  ```
  - Note: On Windows with Application Control enabled, `PyMuPDF` (`_mupdf.pyd`) is blocked at DLL load time; `fitz` is therefore lazy-imported in document services so the API and non-PDF tests run cleanly.
- **Lint (`ruff`):**
  ```powershell
  .\.venv\Scripts\python -m ruff check app tests
  ```
- **Frontend unit (`vitest`):**
  ```powershell
  npm --prefix frontend test
  ```
- **Frontend type-check & build:**
  ```powershell
  npm --prefix frontend run build
  ```
- **E2E (`playwright`):**
  ```powershell
  npm --prefix frontend run test:e2e
  ```
  (Blocked by Application Control on some Windows hosts; runs in Linux Docker/CI.)

## 7. Root Cause: "The Fortline API is not responding. Start the local stack, then refresh."

1. `frontend/src/api.ts` calls `fetch("/health")` to check server health.
2. `frontend/vite.config.ts` only configures `server.proxy` for `"/api"` -> `http://127.0.0.1:8000`. It does **not** proxy `"/health"` or `"/ready"`.
3. In local Vite dev mode, `fetch("/health")` therefore hits Vite's SPA fallback and receives `index.html` (`200 OK`, HTML), causing `response.json()` to throw a `SyntaxError`, which triggers `health.isError` in `frontend/src/App.tsx` and displays the red banner even when the API is running.
4. Additionally, when the API truly is not running (or the user hasn't started both backend + frontend), `App.tsx` renders a flat red banner with no start command or retry button.

## 8. Exact Start Commands

### Windows (PowerShell)
```powershell
# Terminal 1 — API
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000

# Terminal 2 — Worker (optional, for document jobs)
.\.venv\Scripts\python -m app.worker

# Terminal 3 — Frontend
npm --prefix frontend run dev
```

### Docker Compose
```powershell
docker compose up --build
```
