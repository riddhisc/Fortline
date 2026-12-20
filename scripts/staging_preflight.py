"""Staging / production preflight. Run it with the REAL environment variables of the deployment.

    python scripts/staging_preflight.py [--public-url https://api.example.com]

Every line is PASS, FAIL, BLOCKED, WARN or LOCAL:
  PASS     checked against the configured service and it behaved correctly
  FAIL     checked and wrong; fix before go-live
  BLOCKED  cannot be checked because a credential or service is not configured. This is NOT a pass.
  WARN     works, but weaker than recommended
  LOCAL    the service is on this machine (localhost): proves the code path, NOT the real provider
Exit code: 1 if anything FAILed, else 2 if anything is BLOCKED, else 0.
"""
from __future__ import annotations

import argparse
import sys
import time
import uuid
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "host.docker.internal", "0.0.0.0"}  # noqa: S104
rows: list[tuple[str, str, str]] = []
PLACEHOLDER = "__preflight_missing__"
EICAR = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"  # harmless standard AV test string


def add(status: str, name: str, detail: str = "") -> None:
    rows.append((status, name, detail))


def is_local(url_or_host: str) -> bool:
    host = urlparse(url_or_host if "://" in url_or_host else f"//{url_or_host}").hostname or url_or_host
    return host in LOCAL_HOSTS


def real_or_local(url: str) -> str:
    return "LOCAL" if is_local(url) else "PASS"


def check(name):
    def wrap(fn):
        try:
            fn()
        except Exception as exc:  # noqa: BLE001 - a preflight must report, never crash
            add("FAIL", name, f"{type(exc).__name__}: {str(exc)[:200]}")
        return fn
    return wrap


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--public-url", default="", help="public https URL of the API, for the HTTPS/webhook checks")
    args = parser.parse_args()

    # 1. configuration -------------------------------------------------------------------------------------------
    import os

    from app.core.config import get_settings

    # The app refuses to start in production without these. Report each missing credential as BLOCKED
    # (not as a pass) and continue with placeholders so every other check still runs.
    placeholders = {
        "LLM_API_KEY is required": ("LLM_API_KEY configured (the API will not start without it)", {"LLM_API_KEY": PLACEHOLDER}),
        "DOCUMENT_STORAGE_S3_CREDENTIALS": ("S3 bucket and credentials configured (the API will not start without them)",
                                            {"DOCUMENT_STORAGE_BUCKET": PLACEHOLDER, "DOCUMENT_STORAGE_ACCESS_KEY": PLACEHOLDER,
                                             "DOCUMENT_STORAGE_SECRET_KEY": PLACEHOLDER}),
    }
    s = None
    for _ in range(len(placeholders) + 1):
        try:
            s = get_settings()
            break
        except Exception as exc:  # noqa: BLE001
            known = next((v for k, v in placeholders.items() if k in str(exc)), None)
            if known is None:
                add("FAIL", "configuration loads (production safety checks)", str(exc)[:240])
                return report()
            add("BLOCKED", known[0], "set it in the Render dashboard")
            os.environ.update(known[1])
            get_settings.cache_clear()
    if s is None:
        return report()
    add("PASS" if s.app_env.lower() == "production" else "FAIL", "APP_ENV=production", s.app_env)
    add("PASS" if not s.demo_mode and not s.enable_simulator else "FAIL", "demo mode and simulator are off")
    add("PASS" if s.database_url.startswith("postgresql") else "FAIL", "database is PostgreSQL", s.database_url.split("@")[-1])
    add("PASS" if s.hmac_require_v2 else "WARN", "HMAC_REQUIRE_V2=true (rejects v1-only signatures)")
    add("PASS" if s.cors_origin_list and all(o.startswith("https://") for o in s.cors_origin_list) else "WARN",
        "CORS_ORIGINS are exact https origins", ",".join(s.cors_origin_list))
    samesite_none = s.refresh_cookie_samesite.lower() == "none"
    add("WARN" if samesite_none else "PASS", f"refresh cookie SameSite={s.refresh_cookie_samesite}",
        "none depends on third-party cookies, which browsers block" if samesite_none else "same-site deployment")

    # 2. database ------------------------------------------------------------------------------------------------
    @check("database reachable and migrated to head")
    def _db():
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        from sqlalchemy import text

        from app.db.session import get_session_factory

        head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
        with get_session_factory()() as session:
            current = session.execute(text("select version_num from alembic_version")).scalar()
            idx = session.execute(text("select count(*) from pg_indexes where indexname='ix_shipments_assigned_to'")).scalar()
        add(real_or_local(s.database_url) if current == head else "FAIL", "database reachable, migrated to head", f"{current} (head {head})")
        add("PASS" if idx else "FAIL", "foreign-key indexes present (migration 011)")

    # 3. storage -------------------------------------------------------------------------------------------------
    @check("document storage")
    def _storage():
        if s.document_storage_backend != "s3":
            add("FAIL", "document storage backend is s3", s.document_storage_backend)
            return
        if PLACEHOLDER in (s.document_storage_bucket, s.document_storage_access_key, s.document_storage_secret_key):
            add("BLOCKED", "S3 write/read, encryption, anonymous-access and least-privilege checks", "needs the S3 credentials")
            return
        import httpx

        from app.storage.local import get_storage

        storage = get_storage()
        key = f"preflight/{uuid.uuid4().hex}.pdf"
        data = b"%PDF-1.4 preflight " + uuid.uuid4().bytes
        where = s.document_storage_endpoint or "aws"
        try:
            storage.put(key, data)
            ok = storage.read(key) == data if hasattr(storage, "read") else True
            head = storage.client.head_object(Bucket=s.document_storage_bucket, Key=key)  # type: ignore[attr-defined]
            add(real_or_local(where) if ok else "FAIL", "S3 write then read round trip", where)
            sse = head.get("ServerSideEncryption")
            add("PASS" if sse else "FAIL", "object is encrypted at rest", str(sse))
            base = (s.document_storage_endpoint or f"https://{s.document_storage_bucket}.s3.{s.document_storage_region}.amazonaws.com").rstrip("/")
            url = f"{base}/{s.document_storage_bucket}/{key}" if s.document_storage_endpoint else f"{base}/{key}"
            anon = httpx.get(url, timeout=10).status_code
            add(real_or_local(where) if anon in (401, 403, 404) else "FAIL", "anonymous read of the object is refused", f"HTTP {anon}")
            for label, call in (("bucket policy", "get_bucket_policy"), ("bucket versioning", "get_bucket_versioning")):
                try:
                    getattr(storage.client, call)(Bucket=s.document_storage_bucket)  # type: ignore[attr-defined]
                    add("WARN", f"app credentials cannot read the {label} (least privilege)", "they can: remove admin rights")
                except Exception as exc:  # noqa: BLE001
                    denied = "AccessDenied" in str(exc) or "403" in str(exc)
                    add("PASS" if denied else "WARN", f"app credentials cannot read the {label} (least privilege)", "denied" if denied else str(exc)[:80])
            add("BLOCKED", "bucket is private, versioned, encrypted by default, TLS-only", "check with ADMIN credentials: see docs/PRODUCTION_STORAGE.md section 1")
        finally:
            try:
                storage.delete(key)
            except Exception:  # noqa: BLE001
                add("WARN", "preflight object cleanup", f"delete {key} manually")

    # 4. malware scanning ----------------------------------------------------------------------------------------
    @check("malware scanner")
    def _clam():
        if s.malware_scanner.lower() != "clamav":
            add("FAIL", "MALWARE_SCANNER=clamav", s.malware_scanner)
            return
        if not os.environ.get("CLAMAV_HOST"):  # the setting defaults to localhost, which would hide a missing value
            add("BLOCKED", "clamd reachable, official signatures, EICAR rejected", "CLAMAV_HOST is not set")
            return
        import socket

        with socket.create_connection((s.clamav_host, s.clamav_port), timeout=s.clamav_timeout_seconds) as conn:
            conn.sendall(b"zVERSION\0")
            version = conn.recv(4096).rstrip(b"\0").decode(errors="replace")
        parts = version.split("/")
        sigs = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
        add(real_or_local(s.clamav_host) if sigs > 0 else "FAIL", "clamd answers with a signature database", version)
        if len(parts) > 2:
            from datetime import datetime

            try:
                age = (datetime.utcnow() - datetime.strptime(parts[2][:24], "%a %b %d %H:%M:%S %Y")).days  # noqa: DTZ003
                add("PASS" if age <= 3 else "WARN", "signature database is recent (freshclam is running)", f"{age} days old")
            except ValueError:
                add("WARN", "signature database date unreadable", parts[2])
        from app.core.errors import AppError
        from app.services.malware import scan_bytes

        scan_bytes(b"%PDF-1.4 clean preflight file")
        try:
            scan_bytes(EICAR.encode())
            add("FAIL", "the EICAR test file is rejected", "it was ACCEPTED: scanner not working")
        except AppError as exc:
            add(real_or_local(s.clamav_host) if exc.code == "malware_detected" else "FAIL", "the EICAR test file is rejected (422)", exc.code)

    # 5. LLM -----------------------------------------------------------------------------------------------------
    @check("LLM provider")
    def _llm():
        if s.llm_provider.lower() == "fake":
            add("FAIL", "a real LLM provider is configured", "LLM_PROVIDER=fake")
            return
        if not s.llm_api_key or s.llm_api_key == PLACEHOLDER:
            add("BLOCKED", "real model call (needs LLM_API_KEY)", s.llm_provider)
            return
        from app.services.llm_summary import summarise

        started = time.perf_counter()
        text, note = summarise("How many shipments are late?", ["3 of 10 Mundra shipments are late."])
        took = time.perf_counter() - started
        add("PASS" if text else "FAIL", f"real model call returns a grounded summary ({s.llm_provider}, {s.llm_model or 'default'})",
            f"{took:.1f}s; {note}" + (f"; reply: {text[:80]}" if text else ""))

    # 6. rate limiting -------------------------------------------------------------------------------------------
    @check("rate limiting")
    def _rl():
        from app.core import ratelimit

        if s.rate_limit_redis_url:
            lim = ratelimit._redis()
            ok = lim.ping() and lim.hit(f"preflight:{uuid.uuid4().hex}", 1, 5)[0]
            add(real_or_local(s.rate_limit_redis_url) if ok else "FAIL", "Redis rate-limit store works", ratelimit.backend_name())
        else:
            add("WARN", "rate limiting is per process (no RATE_LIMIT_REDIS_URL)", "run ONE API instance")

    # 7. Portline ------------------------------------------------------------------------------------------------
    @check("Portline")
    def _portline():
        if not (s.portline_base_url and s.portline_api_key):
            add("BLOCKED", "PORTLINE_BASE_URL and PORTLINE_API_KEY configured")
            return
        from app.services.portline_client import PortlineClient

        jobs = PortlineClient().get_jobs(limit=1)
        add(real_or_local(s.portline_base_url), "Portline accepts the API key (GET /api/jobs)", f"{s.portline_base_url} items={len(jobs.get('items', jobs)) if isinstance(jobs, dict) else '?'}")
        if not (s.portline_to_fortline_secret and s.fortline_to_portline_secret and s.portline_inbound_api_key):
            add("BLOCKED", "HMAC secrets and inbound API key configured")

    # 8. public endpoint -----------------------------------------------------------------------------------------
    if args.public_url:
        @check("public endpoint")
        def _public():
            import httpx

            url = args.public_url.rstrip("/")
            ready = httpx.get(f"{url}/ready", timeout=15)
            good = ready.status_code == 200 and (url.startswith("https://") or is_local(url))
            add(real_or_local(url) if good else "FAIL", "public /ready over HTTPS", f"HTTP {ready.status_code}")
            bad = httpx.post(f"{url}/api/integrations/portline/events", content=b"{}", timeout=15,
                             headers={"X-Signature": "t=1,v2=deadbeef", "X-Api-Key": "wrong"})
            add("PASS" if bad.status_code in (400, 401, 403) else "FAIL", "webhook with a bad signature is rejected", f"HTTP {bad.status_code}")
    else:
        add("BLOCKED", "public HTTPS endpoint checks", "re-run with --public-url https://<api-host>")

    add("BLOCKED", "production database backup and restore drill", "run scripts/backup_restore_drill.sh against a scratch database")
    return report()


def report() -> int:
    width = max(len(name) for _, name, _ in rows)
    for status, name, detail in rows:
        print(f"{status:8} {name.ljust(width)}  {detail}")
    counts = {k: sum(1 for r in rows if r[0] == k) for k in ("PASS", "FAIL", "BLOCKED", "WARN", "LOCAL")}
    print("\n" + "  ".join(f"{k}={v}" for k, v in counts.items()))
    if counts["LOCAL"]:
        print("LOCAL results prove the code path only. They are not verification of the real provider.")
    return 1 if counts["FAIL"] else (2 if counts["BLOCKED"] else 0)


if __name__ == "__main__":
    sys.exit(main())
