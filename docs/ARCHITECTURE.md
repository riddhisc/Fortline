# MARITERA architecture

MARITERA is the **ocean, customs, documents and exceptions** half of a two-system import/export demo.
Its partner, **Portline**, owns the road leg (trucks, drivers, jobs). The two systems exchange signed
events about the same shipment, using a shared job reference such as `JOB-2026-000086`.

> Status: a working portfolio demo on free hosting. Customs, FASTag and vessel positions are **simulated**.
> Everything else described here is implemented and covered by tests, except where a limit is stated.

## 1. System context

```mermaid
flowchart LR
  user["Operator or reviewer"] --> web["MARITERA web (React + Vite, static site)"]
  web -->|"HTTPS + JWT"| api["MARITERA API (FastAPI)"]
  api --> db[("PostgreSQL (Neon)")]
  api --> workers["In-process workers"]
  workers --> db
  api <-->|"signed HTTPS events"| portline["Portline API (road leg)"]
```

## 2. Components

| Component | Technology | Responsibility |
| --- | --- | --- |
| Web app | React, Vite, TypeScript | Operations workspace: overview, exception desk, approvals, documents, journey, integrations, settings, intake |
| API | FastAPI, SQLAlchemy, Alembic | Authentication, shipments, rules, exceptions, documents, assistant, Portline integration |
| Database | PostgreSQL (SQLite is also supported for tests) | Shipments, documents and their jobs, exceptions, outbox and inbound events, users |
| Workers | Run inside the API process | Document parsing, outbox delivery to Portline, poll-repair of missed events |
| Contract | `contracts/vendor/portline/` | Vendored copy of Portline's event schemas and OpenAPI file, pinned by `SHA256SUMS` |

## 3. Request and security model

- **Login** returns a short-lived JWT access token and a refresh token. Roles are `admin`, `analyst` and `viewer`.
  Writes need `admin` or `analyst`; the viewer account is read-only.
- Every route requires a logged-in user **except** `/health`, `/ready`, login, refresh and the signed Portline
  webhook. A test (`tests/test_phase1_auth.py`) fails if a new route is added without authentication.
- The Portline webhook is not a login route. It is authenticated by an API key header (`X-Api-Key`) and an HMAC signature
  header (`X-Signature: t=<unix time>,v1=<hex>`) computed over the raw body with a shared secret.
- Outbox inspection, replay and poll-repair endpoints require the `admin` role.
- In production the API refuses to start unless its secrets are set and are not defaults.

## 4. Document pipeline

1. The user uploads a PDF or image. The API checks the extension against the real file signature (magic bytes).
2. The file is stored through the storage interface (`S3Storage` in production, `LocalStorage` for local development) and a `document_jobs` row is created for the `parse` stage.
3. An in-process worker claims the job (with a lock and an attempt counter, maximum three attempts).
4. Text is read from the PDF text layer, or by OCR (Tesseract) for scanned pages and images.
5. The document moves through the statuses shown in the UI: **uploaded → parsing / OCR → parsed** (or **failed**).

Limits: only **text** is extracted (structured field extraction is deferred). Production object storage is external and must be configured and verified before release.

## 5. Rules and exceptions

Deterministic rules (in `app/rules/`) compare shipment data across systems and documents, for example invoice total,
invoice versus packing quantity, and duplicate invoice. When a rule fires it opens an **exception** with severity,
evidence and a **fingerprint**. A unique constraint on the active fingerprint stops the same problem being
opened twice. Exceptions move from open to resolved, can be assigned, and keep an event history.

## 6. Ask MARITERA (assistant)

Operators can ask questions about shipments and draft emails. In this deployment the model provider is set to a
built-in **fake provider** (`LLM_PROVIDER=fake`), so answers are scripted and no external AI service or key is needed.
Voice questions use the browser's speech recognition and are demo quality.

## 7. Integration with Portline

```mermaid
sequenceDiagram
  participant P as Portline
  participant F as Fortline
  P->>F: POST /api/integrations/portline/events (X-Api-Key + X-Signature)
  F->>F: verify key, timestamp and HMAC, validate schema
  F-->>P: 200 accepted
  F->>P: outbox delivery (X-Api-Key + X-Signature)
  Note over F,P: failures retry with backoff; a circuit breaker stops hammering an offline partner
  F->>P: poll-repair: GET /api/jobs to reconcile missed events
```

- **Shared key:** the job reference (`JOB-YYYY-NNNNNN`).
- **Reliability:** a transactional **outbox** (events are saved in the same transaction as the change), retries with a window
  of 180 seconds and up to 20 attempts, a 30 second request timeout, a circuit breaker, and a periodic poll-repair.
- **Contract:** the event schemas include job created, truck assigned, truck departed pickup, truck arrived at consignee,
  delivery completed, POD uploaded, road leg delayed, truck compliance issue, vessel departed, container gated in or released,
  shipment held, customs cleared, free days running out, cut-off at risk, document approved, and exception opened or resolved.
  The vendored copy is checked in CI ("Contract freshness") so the two repos cannot silently drift apart.
- **Pairing of secrets:** each shared value is set under two different names on the two services, and must match.
  If the Portline settings are incomplete, Fortline reports Portline as unavailable instead of inventing data.

## 8. Deployment

- **Render free tier:** one Docker web service (API) and one static site (web). Migrations run at container start
  (`alembic upgrade head`, with up to 60 seconds of retries while the database wakes).
- **Neon:** a separate free Postgres project for Fortline (the Portline project has its own).
- Workers run **in the API process** (`RUN_WORKERS_IN_PROCESS=true`); no separate worker service is used.
- The API sleeps after about 15 minutes idle, and the first request after that takes about a minute.

## 9. Testing and continuous integration

- **ci workflow:** lint (ruff), contract freshness, the backend test suite on PostgreSQL (104 tests), frontend unit tests,
  TypeScript check and build, and three Playwright browser tests.
- **verify workflow:** twelve fast suites (lint, typecheck, frontend-unit, unit, api, contract, fde, ai, integration, security, perf, existing).
- Journey, accessibility and visual-regression suites exist under `tests/` but are **not yet part of CI**.

## 10. Known limits

- Customs, FASTag and vessel positions are simulated.
- Uploaded documents currently use local disk only. This is a release blocker for Render because free-instance disk is ephemeral; configure a persistent storage implementation before production use.
- Only document text is extracted, not structured invoice fields.
- The assistant uses scripted (fake) answers, not a live language model.
- After an upload, the document list does not refresh on its own; reload to see the **parsed** status.
- Voice input uses the browser's speech recognition, which may send audio to the browser vendor's service.
