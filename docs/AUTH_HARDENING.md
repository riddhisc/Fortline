# Authentication hardening: refresh tokens

## What is implemented (backend, backward compatible)

| Control | Status |
|---|---|
| Server-side record of every refresh token (`refresh_tokens`, migration 009) | Done |
| Rotation: each refresh returns a new token and marks the old one used | Done |
| Reuse detection: a used token presented after the grace period revokes the whole family | Done |
| Grace period for two tabs refreshing at once (`AUTH_REFRESH_REUSE_GRACE_SECONDS`, default 10) | Done |
| Logout: `POST /api/v1/auth/logout` revokes the family and clears the cookie | Done |
| `HttpOnly` refresh cookie `maritera_refresh`, `Path=/api/v1/auth`, `Secure` in production | Done |
| CSRF defence for cookie requests: `Origin` (or `Referer`) must be in `CORS_ORIGINS` | Done |
| Existing clients that send `{"refresh_token": ...}` in the body keep working | Done |
| Pre-rotation tokens (no `jti`) accepted once and upgraded, until `AUTH_ALLOW_LEGACY_REFRESH=false` | Done |
| Fixed: `POST /auth/refresh` returned HTTP 500 on SQLite (string user id) | Done |

## What is not done yet: the SPA

`frontend/src/api.ts` still keeps `nexus.access_token` and `nexus.refresh_token` in `localStorage`. XSS can still
read them, so the main risk this work targets is **not removed until the SPA switches over**. The browser
cannot use the cookie yet.

### Switching the SPA (separate, tested step)

1. Hosting decision first. On Render the SPA (`*.onrender.com`) and API (`*.onrender.com`) are different sites.
   A cross-site cookie needs `REFRESH_COOKIE_SAMESITE=none` (the server then forces `Secure`), and Safari and
   other browsers that block third-party cookies will not send it. Use one parent domain
   (`app.example.com` and `api.example.com`) with `REFRESH_COOKIE_SAMESITE=lax` before switching.
2. SPA: keep the access token in memory only; send `credentials: "include"` on `/auth/refresh` and
   `/auth/logout`; call refresh on page load; stop writing the refresh token to `localStorage`; call
   `/auth/logout` on sign-out.
3. After the SPA has shipped and old sessions have expired (`REFRESH_TOKEN_DAYS`, default 7), set
   `AUTH_ALLOW_LEGACY_REFRESH=false` and stop returning `refresh_token` in the JSON body.
4. Compatibility tests to run before step 3: body-token clients still refresh; cookie client refreshes with a
   trusted Origin and is refused without one; logout then refresh fails; reuse revokes the family.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `REFRESH_COOKIE_NAME` | `maritera_refresh` | cookie name |
| `REFRESH_COOKIE_SAMESITE` | `lax` | `none` only for a cross-site SPA |
| `REFRESH_COOKIE_SECURE` | unset (secure in production) | force on or off |
| `AUTH_ALLOW_LEGACY_REFRESH` | `true` | accept old tokens once |
| `AUTH_REFRESH_REUSE_GRACE_SECONDS` | `10` | tolerance for racing tabs |

Rollback: the endpoints still accept body tokens, so reverting the SPA is safe. To remove the feature, drop the
`refresh_tokens` table (migration 009 downgrade) after reverting the code.
