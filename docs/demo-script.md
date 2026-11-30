# Fortline 3-minute demo

From Windows PowerShell:

```powershell
cd C:\Users\riddh\OneDrive\Desktop\Projects\Nexus_fde
powershell -ExecutionPolicy Bypass -File scripts\demo-run.ps1
```

## Walkthrough

0:00–0:30 — `dev-stack.ps1` waits for both APIs. Confirm Fortline `http://localhost:8000/health`, Portline `http://localhost:8001/health`, Fortline web `http://localhost:5173`, and Portline web `http://localhost:8080`.

0:30–1:00 — Open Overview and show the animated shipment route board. Open Exception desk, enable Cross-system, and point out the Fortline and Portline evidence columns.

1:00–1:45 — Open Integrations as an admin and run happy export, late truck, import pickup, and customs hold. The script prints each real Portline-created job reference; the UI also shows the Test tool fault injector and unreachable state.

1:45–2:30 — Open Journey and load one printed `JOB-2026-0000xx` reference. Show the ordered road/ocean legs, Portline source badge, last event, and the road snapshot. Return to Exceptions and show a rule key, severity, suggested action, and evidence from both systems.

2:30–3:00 — Open Settings and show Portline key status, last sync, connection health, and eight thresholds. Finish with `docker compose -f docker-compose.stack.yml ps` so the user can see the service health.

## Free-tier deployment notes

For a small demonstration deployment, use a provider that supports Docker Compose or separate PostgreSQL/API/web services, store secrets in its secret manager, and use the provider's managed PostgreSQL rather than a disposable container volume. Keep the API and worker private where possible, expose only the web/API ingress, and configure health checks for `/health` and `/ready`.

This project does not assume or hardcode a provider, plan, quota, sleep policy, bandwidth allowance, or region. Free-tier terms change; check the selected provider's current pricing, runtime, storage, egress, database, and idle-sleep limits before deploying. The demo uses deterministic fixtures and local/shared keys, so it is not a production deployment or a substitute for production identity, secret rotation, backups, monitoring, and rate-limit design.
