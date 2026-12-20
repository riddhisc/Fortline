# Deploy MARITERA on Render Free + Neon

This guide deploys the Fortline repository only. It uses one Render Free Docker web service for the API, one Render static site for the frontend, and a Neon Postgres database. It does not require an LLM key or a new paid service. Existing Portline integration credentials are required only if Portline connectivity is enabled.

## Render API service

Create a **Web Service** from this repository with:

| Setting | Value |
|---|---|
| Runtime | Docker |
| Plan | Free |
| Root Directory | `.` |
| Dockerfile path | `./Dockerfile` |
| Docker build context | `.` |
| Health Check Path | `/health` |
| Start command | Dockerfile `CMD`, which runs `scripts/start_api.py` |

The startup script runs `alembic upgrade head`, retries database/migration connection failures for up to 60 seconds, then starts Uvicorn on `0.0.0.0:$PORT`. Render supplies `PORT`; do not replace it with a fixed port. `RUN_WORKERS_IN_PROCESS=true` starts the document worker, outbox dispatcher, and Portline poll repair inside this API process. Do not add a separate worker service on the free plan.

## Render static site

Create a **Static Site** from the same repository with:

| Setting | Value |
|---|---|
| Root Directory | `.` |
| Build Command | `cd frontend && npm ci && npm run build` |
| Publish Directory | `frontend/dist` |
| Environment variable | `VITE_API_URL=https://<your-api-service>.onrender.com` |
| SPA rewrite | `/*` → `/index.html` |

The rewrite is present in `render.yaml` and must also be configured in the Render static-site dashboard if the service is created manually. The frontend uses `VITE_API_URL` at build time; when it is absent, local Vite/Compose same-origin proxy behavior remains available.

## Neon database

1. Create a Neon project on the free plan and copy its pooled or direct connection string.
2. Set the API service `DATABASE_URL` to the Neon string. Both forms are accepted: `postgresql://USER:PASSWORD@HOST/DB?sslmode=require` and `postgresql+psycopg://USER:PASSWORD@HOST/DB?sslmode=require`. Fortline converts the plain form to the psycopg dialect.
3. Keep `sslmode=require` in the value.
4. Deploy/redeploy the API. `scripts/start_api.py` runs all Alembic migrations before Uvicorn starts.
5. Verify `/health`, then `/ready` after the first cold start.

## API environment variables

Set these in the Render API service. Values marked secret must be entered in Render's secret environment-variable UI and never committed.

| Name | Example | Secret? |
|---|---|---|
| `APP_ENV` | `production` | No |
| `DATABASE_URL` | `postgresql+psycopg://user:password@ep-xxx.neon.tech/fortline?sslmode=require` | Yes |
| `API_KEY` | Render-generated random value | Yes |
| `JWT_SECRET_KEY` | Render-generated random value | Yes |
| `BOOTSTRAP_ADMIN_EMAIL` | `admin@your-company.example` | No |
| `BOOTSTRAP_ADMIN_PASSWORD` | unique random password | Yes |
| `BOOTSTRAP_VIEWER_EMAIL` | `viewer@your-company.example` | No |
| `BOOTSTRAP_VIEWER_PASSWORD` | unique random password | Yes |
| `CORS_ORIGINS` | `https://<your-static-site>.onrender.com` | No |
| `RUN_WORKERS_IN_PROCESS` | `true` | No |
| `DOCUMENT_STORAGE_BACKEND` | `s3` | No |
| `DOCUMENT_STORAGE_BUCKET` | `maritera-documents-production` | Yes |
| `DOCUMENT_STORAGE_ENDPOINT` | `https://<s3-compatible-endpoint>` | No |
| `DOCUMENT_STORAGE_REGION` | provider region or `auto` | No |
| `DOCUMENT_STORAGE_ACCESS_KEY` | provider access key | Yes |
| `DOCUMENT_STORAGE_SECRET_KEY` | provider secret key | Yes |
| `DOCUMENT_STORAGE_SSE` | `AES256` (default), `aws:kms`, or `none` for providers that reject the header | No |
| `DEMO_MODE` | `false` | No |
| `LLM_PROVIDER` | `groq` (production) or `fake` (tests/demo only). With `groq` the API refuses to start without `LLM_API_KEY` | No |
| `LLM_API_KEY` | provider key (required for `groq`) | Yes |
| `LLM_MODEL` | provider model name (default `llama-3.3-70b-versatile`) | No |
| `LLM_TIMEOUT_SECONDS` | `20` | No |
| `MALWARE_SCANNER` | `clamav` (default `none`; see `docs/MALWARE_SCANNING.md`) | No |
| `CLAMAV_HOST` / `CLAMAV_PORT` | clamd private-service host / `3310` | No |
| `JWT_SECRET_KEY_PREVIOUS` | old signing key, only while rotating | Yes |
| `PORTLINE_TO_FORTLINE_SECRET_PREVIOUS` | old inbound HMAC secret, only while rotating | Yes |
| `HMAC_REQUIRE_V2` | `true` once Portline signs with v2 (it does); rejects v1-only signatures | No |
| `POLL_REPAIR_INTERVAL_SECONDS` | `60` | No |
| `RATE_LIMIT_ENABLED` | `true` | No |
| `RATE_LIMIT_REDIS_URL` | blank for one instance; `rediss://…` for several | Yes |
| `VITE_COOKIE_AUTH` (static site) | `false` profile A, `true` profile B; build-time | No |
| `REFRESH_COOKIE_SAMESITE` / `REFRESH_COOKIE_SECURE` | `lax` / `true` (see Sessions below) | No |
| `APP_NAME` | `MARITERA` (checked-in default) | No |
| `FORTLINE_PUBLIC_URL` | `https://<your-api-service>.onrender.com` | No |
| `ENABLE_SIMULATOR` | `false` | No |
| `ENABLE_PORTLINE_WORKER` | `false` when `RUN_WORKERS_IN_PROCESS=true` | No |
| `PORTLINE_BASE_URL` | `https://<portline-host>` | No |
| `PORTLINE_API_KEY` | existing Portline client key | Yes |
| `FORTLINE_TO_PORTLINE_SECRET` | existing outbound signing secret | Yes |
| `PORTLINE_TO_FORTLINE_SECRET` | existing inbound HMAC secret | Yes |
| `PORTLINE_INBOUND_API_KEY` | existing inbound webhook key | Yes |
| `PORTLINE_TIMEOUT_SECONDS` | `30` | No |
| `OUTBOX_MAX_ATTEMPTS` | `20` (about one hour of retries; the old `OUTBOX_RETRY_WINDOW_SECONDS` no longer exists) | No |

Optional tuning variables are also read from `app/core/config.py`: `SYNC_BACKOFF_SECONDS`,
`SYNC_TIMEOUT_SECONDS`, `MAX_UPLOAD_BYTES`, `JWT_ALGORITHM`, `ACCESS_TOKEN_MINUTES`,
`REFRESH_TOKEN_DAYS`, `MAX_UPLOAD_MB`, `MAX_PAGES`, `MAX_IMAGE_PIXELS`, `WORKER_LOCK_SECONDS`,
`WORKER_POLL_SECONDS`, `WORKER_STAGE_TIMEOUT_SECONDS`, `OUTBOX_POLL_INTERVAL_SECONDS`,
`POLL_REPAIR_INTERVAL_SECONDS`, and `PORTLINE_MAX_RETRIES`. Leave these at their checked-in
defaults unless a deployment-specific tuning change is deliberate.

The five Portline connection values are `PORTLINE_BASE_URL`, `PORTLINE_API_KEY`, `FORTLINE_TO_PORTLINE_SECRET`, `PORTLINE_TO_FORTLINE_SECRET`, and `PORTLINE_INBOUND_API_KEY`. If Portline is not configured, the rest of Fortline can still run with its read-only local/demo capabilities, but Portline-dependent screens will report unavailable rather than guessing.

## Static-site environment variables

| Name | Example | Secret? |
|---|---|---|
| `VITE_API_URL` | `https://fortline-api.onrender.com` | No |

Do not put API keys, JWT secrets, database passwords, or Portline secrets in static-site variables: Vite embeds them into browser assets.

## Documents and free-tier behavior

Production uses the private S3-compatible provider (`DOCUMENT_STORAGE_BACKEND=s3`). The bucket must be private, with least-privilege read/write/delete credentials stored as Render secrets. Uploads are validated before the object is written; authenticated downloads stream the object only after the existing shipment authorization check; deletion removes the database row and object through the same API operation. Provider failures are reported as HTTP 503 `storage_unavailable` (never as "file missing"); an upload whose database transaction fails removes its object, and a delete removes the object only after the row deletion has committed. `/health` and `/ready` expose only `{backend, status}` (cached ~10 s); `/ready` returns HTTP 503 when storage is down. `DOCUMENT_STORAGE_PATH` is for the local backend (development/Docker) only and must not be set in production.

The provider account and credentials are external prerequisites: create a private bucket, enable server-side encryption, restrict the service key to that bucket, and configure lifecycle retention/versioning according to your retention policy. Before release, verify upload/download/delete after an API restart, simulate a provider outage, and perform a restore drill from the provider's versioned backup. Existing local-storage records are not copied automatically; migrate them with a reviewed one-time script before switching a live deployment to S3.

Free services can sleep after inactivity and take about a minute to wake. The health check, migration retry, 30-second Portline timeout, in-process workers, and 180-second outbox retry window are designed for that behavior. They do not create an SLA or remove provider-specific runtime, storage, egress, or quota limits.

<!-- integration-updates:start -->
## Keeping the free tier awake and signing requests

- **Keep-alive:** the `keepalive` GitHub workflow pings `/health` on both services every 10 minutes during working hours. Add the repository variables `FORTLINE_API_URL` and `PORTLINE_API_URL` (Settings, Secrets and variables, Actions, Variables). Render still spins an idle service down after 15 minutes without traffic and takes about a minute to wake, so the workflow narrows the gap but does not remove it.
- **Waking banner:** the login page shows a banner while the API starts and retries instead of reporting an error.
- **Request signing:** both services send and accept v1 and v2 signatures. When both are deployed, set `HMAC_REQUIRE_V2=true` on both API services and redeploy them.
- **Links into Portline:** set `VITE_PORTLINE_WEB_URL` on the static site if your Portline web URL is not `https://portline-web.onrender.com`.
- **Deploys are manual** on this setup: after each push, use Manual Deploy, Deploy latest commit on every service you changed.
<!-- integration-updates:end -->

## After-deploy checklist

1. For the latest commit, use **Manual Deploy → Deploy latest commit** on `portline-api`, `fortline-api`,
   and `fortline-web`. The Portline deployment step is documented here for coordination only; this repository
   does not modify the separate service.
2. Run one scenario from Fortline's **Integration** page and confirm the signed events flow in both directions.
3. Only after that scenario succeeds, set `HMAC_REQUIRE_V2=true` on both API services and redeploy both.
   Both sides already send and verify `t=<unix>,v1=<hex>,v2=<hex>`; do not add this setting to `render.yaml`.
4. In the Fortline GitHub repository, add repository variables `FORTLINE_API_URL` and `PORTLINE_API_URL` under
   **Settings → Secrets and variables → Actions → Variables**. Use base URLs with no trailing slash so `keepalive.yml`
   can ping both services.
5. Check the Fortline API Render logs for the one-time missing client-IP-header warning. If it appears, set
   `CLIENT_IP_HEADER` to the real edge header and redeploy.

## Verification

```powershell
cd C:\Users\riddh\OneDrive\Desktop\Projects\Nexus_fde
git switch main
docker build -t fortline-api .
docker run --rm -e PORT=8088 -e DATABASE_URL=postgresql://... fortline-api
```

For the complete final verification commands, use the focused and full-suite commands recorded in the final report. Never paste secret values into logs or screenshots.

## Demo (free-tier) deployment vs production

The production gate refuses to start when `APP_ENV=production` is combined with `DEMO_MODE`, `ENABLE_SIMULATOR`, `DEMO_LOGIN_ENABLED`, a `/tmp` document path, a non-S3 storage backend or missing S3 credentials. That is intentional and is not bypassed.

For a demo on the free tier without S3, set these in the Render dashboard instead:

| Variable | Value |
|---|---|
| `APP_ENV` | `demo` |
| `RATE_LIMIT_ENABLED` | `true` |
| `REFRESH_COOKIE_SECURE` | `true` |
| `DEMO_MODE` / `ENABLE_SIMULATOR` / `DEMO_LOGIN_ENABLED` | as needed for the demo |

Files stored under `DOCUMENT_STORAGE_PATH` on Render's free tier are lost on every restart. For real production keep `APP_ENV=production`, set the three demo flags to `false` and configure the S3 variables listed above.


## Sessions and cookies
The browser app has two session modes, chosen when the static site is **built** (`VITE_COOKIE_AUTH`, `VITE_API_URL`).
Two `*.onrender.com` services are different *sites* (`onrender.com` is a public suffix), so the browser will not send a cookie between them.

| Profile | Hosts | Web build | API | Tokens |
|---|---|---|---|---|
| **A** (default blueprint) | `*.onrender.com` x 2 | `VITE_COOKIE_AUTH=false`, `VITE_API_URL=https://<api>.onrender.com` | `CORS_ORIGINS=https://<web>.onrender.com` | in `localStorage` (readable by any script in the page); set `ACCESS_TOKEN_MINUTES=15` |
| **B** (recommended) | one registrable domain, e.g. `app.example.com` + `api.example.com` | `VITE_COOKIE_AUTH=true`, `VITE_API_URL=https://api.example.com` | `CORS_ORIGINS=https://app.example.com`, `REFRESH_COOKIE_SAMESITE=lax`, `REFRESH_COOKIE_SECURE=true` | refresh token in an HttpOnly Secure cookie, access token in memory only |
| **C** | same origin through a reverse proxy (the Docker Compose nginx does this) | `VITE_API_URL` empty | any | as B. Whether a Render static-site rewrite can proxy an external origin is **not verified** |

`REFRESH_COOKIE_SAMESITE=none` exists but is **not recommended**: it relies on third-party cookies, which Safari and others block.
Cookie-authenticated requests are accepted only from same-origin browsers (`Sec-Fetch-Site: same-origin`) or an `Origin` listed in `CORS_ORIGINS`; anything else gets 403.
Sign out revokes the refresh token on the server in both modes. Access tokens are stateless and stay valid until they expire (`ACCESS_TOKEN_MINUTES`, default 30).
Verified in real Chromium (local): profile B behaviour (session survives reload, HttpOnly cookie, nothing in `localStorage`), profile A behaviour (tokens in `localStorage`),
and that cookie mode on a cross-site pair loses the session on reload. **Not verified:** a real custom domain on Render. Exact steps: `MARITERA_FINAL_STAGING_CHECKLIST.md`, section 2.

## Secret rotation
- `JWT_SECRET_KEY`: set the new value, put the old one in `JWT_SECRET_KEY_PREVIOUS`, deploy. Tokens signed with the old
  key keep working until they expire; remove the old key after the longest token lifetime.
- Portline HMAC secret: same pattern with `PORTLINE_TO_FORTLINE_SECRET` / `_PREVIOUS`; agree the cut-over with Portline.
- Storage and LLM keys: create the new key, update Render, redeploy, verify, then revoke the old key.
- Never commit `.env`; `.gitignore` excludes it. Logs redact bearer tokens, JWTs, passwords, API keys and DSN passwords.

## Scaling and rate limiting
- **One API instance (default):** the built-in limiter keeps its counters in the process, which is correct for one instance. Keep `numInstances` at 1.
- **More than one instance:** set `RATE_LIMIT_REDIS_URL` (`rediss://…`, internal network only). Counters are then shared by all instances using an atomic Redis sliding window on the
  Redis server's clock. If Redis is unreachable the API keeps serving and falls back to per-process counters (it logs a warning). `/health` reports `features.rate_limit` as `redis`, `local` or `disabled`.
  The existing Gatekeeper option (`GATEKEEPER_URL`) is still supported and independent of Redis.
- Verified locally against a real `redis-server` (two processes sharing one limit; 16 concurrent callers never exceed it; fallback when Redis is down). **Not verified** against Render Key Value.
  The blueprint contains a commented-out `keyvalue` block you can enable; it adds a paid service and is not required for one instance.
- Behind Render, the visitor's IP comes from `CF-Connecting-IP` (`CLIENT_IP_HEADER`, default). If the log warns that the header is missing, set the correct header.
- The document worker, the outbox and the poller use database leases and row locks and are safe to run in more than one process.
- A full Portline reconcile makes one request per job and Portline allows 600 requests a minute per IP, so Fortline waits on `429` instead of failing: a first sync of several hundred jobs takes minutes.

## Preflight
`python scripts/staging_preflight.py --public-url https://<api-host>` checks configuration, database, storage, ClamAV, the LLM, Redis, Portline and the public endpoint, and prints
PASS / FAIL / BLOCKED / WARN / LOCAL. Exit 0 means ready. BLOCKED means a credential or service is missing (not a pass); LOCAL means the service is on this machine (not the real provider).

## Multi-tenancy
MARITERA is **single-tenant**. Roles control what a user may do (admin, analyst) or see (viewer: assigned shipments only);
there is no organisation boundary between customers. Do not host several customers in one deployment.
