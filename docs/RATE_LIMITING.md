# Rate limiting

Fortline limits how fast one visitor or user can call the sensitive parts of its API. This stops password
guessing, scripted sign-ups of demo sessions, and anyone looping an expensive call such as a question to the
assistant or a document upload.

It is **on in production and off in local development**. Set `RATE_LIMIT_ENABLED=true` or `false` to override.

## What is limited

| Rule | Where | Limit | Counted per |
|---|---|---|---|
| `login` | `POST /api/v1/auth/login` | 10 per minute | visitor IP |
| `login_account` | same | 5 per 5 minutes | email address tried |
| `demo_login` | `POST /api/v1/auth/demo-login` | 20 per minute | visitor IP |
| `refresh` | `POST /api/v1/auth/refresh` | 30 per minute | visitor IP |
| `ask` | `POST /investigate` (Ask Fortline) | 15 per minute | signed-in user |
| `upload` | documents, reprocess, CSV ingest, implementation run | 10 per minute | signed-in user |
| `pickup` | request a pickup from Portline | 5 per minute | signed-in user |
| `admin_action` | create user, scans, syncs, demo seed, job retry | 10 per minute | signed-in user |
| `api` | everything else under `/api/v1` | 300 per minute | visitor IP |

Not limited: `/health`, `/ready` and the Portline webhook (it is already protected by a signature check).
A blocked caller gets HTTP 429, a `Retry-After` header, and the message "Too many requests. Please try again in N seconds."

## Two layers

1. **Built-in limiter** (always on when limiting is on). Counts in the API's own memory. It needs nothing else, so
   a login flood is slowed even if every other service is down. Counts reset when the API restarts, and each
   instance counts on its own (fine for one free-plan instance).
2. **Gatekeeper** (optional). When `GATEKEEPER_URL` and `GATEKEEPER_API_KEY` are set, the rules marked
   "remote" in `app/core/ratelimit.py` are also checked against your Gatekeeper service. That adds counts shared
   across instances, the penalty ladder (temporary bans for repeat offenders) and the Gatekeeper dashboard.

Gatekeeper can never take Fortline down. Each check has a 0.8 second budget. After 3 failures in a row Fortline
stops asking for 30 seconds and relies on the built-in limiter, then tries again. A free-plan Gatekeeper that is
asleep therefore costs at most a few slow-ish sign-ins while it wakes (a request to it also wakes it).
Gatekeeper's "challenge" answer is treated as "blocked", because Fortline has no challenge screen.

## Connect Gatekeeper

1. In Gatekeeper, add a project called `fortline` with the rules in `docs/gatekeeper-rules.json`
   (check them first with `gatekeeper validate docs/gatekeeper-rules.json`). Fortline sends logical routes such
   as `/fortline/login`, so the rules do not depend on Fortline's URLs. Start each rule in `"mode": "dry_run"` if you
   want to watch real traffic before it blocks anyone.
2. Create an API key for that project with the `check` scope. Do not reuse the public demo key.
3. On the `fortline-api` Render service set `GATEKEEPER_URL` (for example `https://gatekeeper-api-f0xw.onrender.com`)
   and `GATEKEEPER_API_KEY`.
4. Confirm it works: make 11 wrong sign-in attempts from one browser. The 11th (or the 6th for one email address)
   returns 429, and the decisions appear in the Gatekeeper dashboard.

## Which visitor IP is used

Render sits behind Cloudflare, which sets `CF-Connecting-IP` to the real visitor address and overwrites any value
the visitor sends. Fortline reads that header (`CLIENT_IP_HEADER`). It deliberately ignores `X-Forwarded-For`,
because Render appends to whatever the visitor put there, so a visitor could pick their own identity.

If every visitor seems to share one limit, log the request headers once and set `CLIENT_IP_HEADER` to the
header that carries the real address.
