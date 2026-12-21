import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.portline_webhook import router as portline_webhook_router
from app.api.v1.router import router
from app.auth.router import router as auth_router
from app.core import ratelimit, redaction
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
from app.core.ratelimit import limit_ip
from app.core.security import current_user, hash_password
from app.db.base import Base
from app.db.session import get_engine, get_session_factory
from app.services.settings_store import ensure_rule_configs, ensure_rule_settings

configure_logging()


def init_db() -> None:
    import app.models.entities  # noqa: F401

    Base.metadata.create_all(get_engine())
    session = get_session_factory()()
    try:
        ensure_rule_settings(session)
        ensure_rule_configs(session)
        from sqlalchemy import select

        from app.models.entities import User

        if session.scalar(select(User).limit(1)) is None:
            session.add(User(
                email=settings.bootstrap_admin_email.lower(),
                password_hash=hash_password(settings.bootstrap_admin_password),
                full_name="MARITERA Administrator",
                role="admin",
            ))
        if session.scalar(select(User).where(User.email == settings.bootstrap_viewer_email.lower())) is None:
            session.add(User(
                email=settings.bootstrap_viewer_email.lower(),
                password_hash=hash_password(settings.bootstrap_viewer_password),
                full_name="MARITERA Viewer",
                role="viewer",
            ))
        session.commit()
    finally:
        session.close()


def document_worker_status() -> dict:
    from datetime import UTC, datetime

    from sqlalchemy import text

    session = get_session_factory()()
    try:
        row = session.execute(text("SELECT status, message, updated_at FROM worker_heartbeats WHERE worker_name = 'document'" )).first()
        if row is None:
            return {"status": "unknown", "message": "No document worker heartbeat recorded.", "updated_at": None}
        updated_at = row.updated_at
        if isinstance(updated_at, str):
            updated_at = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
        age = (datetime.now(UTC) - updated_at).total_seconds() if updated_at else None
        return {"status": row.status if age is None or age < 30 else "stale", "message": row.message, "updated_at": updated_at.isoformat() if updated_at else None}
    except Exception:
        return {"status": "error", "message": "Unable to read document worker state.", "updated_at": None}
    finally:
        session.close()


_STORAGE_CACHE: dict = {"at": 0.0, "value": None}
_STORAGE_TTL = 10.0


def storage_status() -> dict:
    """Storage health, cached briefly so probes cannot hammer the provider. No internals are exposed."""
    now = time.monotonic()
    cached = _STORAGE_CACHE["value"]
    if cached is not None and now - _STORAGE_CACHE["at"] < _STORAGE_TTL:
        return cached
    try:
        from app.storage.local import get_storage

        value = get_storage().health()
    except Exception:
        logging.getLogger(__name__).exception("storage health check failed")
        value = {"backend": get_settings().document_storage_backend, "status": "error"}
    _STORAGE_CACHE.update(at=now, value=value)
    return value


def _run_outbox_once(session_factory, client) -> None:
    from app.services.portline_outbox import dispatch_outbox_events

    with session_factory() as session:
        dispatch_outbox_events(session, client=client)


def _run_poll_repair_once(session_factory, client) -> None:
    from app.services.portline_outbox import poll_repair_portline_jobs

    with session_factory() as session:
        poll_repair_portline_jobs(session, client=client)


async def _outbox_loop(stop_event: asyncio.Event) -> None:
    """Deliver pending outbox events. Independent of the poller, so a long throttled poll never delays it."""
    from app.services.portline_client import PortlineClient
    logger = logging.getLogger("nexus.portline.worker")
    interval = max(0.5, float(get_settings().outbox_poll_interval_seconds))
    client = PortlineClient()
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(_run_outbox_once, get_session_factory(), client)
        except Exception as exc:
            logger.warning("Background outbox dispatch error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            pass


async def _poll_loop(stop_event: asyncio.Event) -> None:
    """Repair missed Portline updates. Slow by design when Portline rate-limits: it waits rather than fails."""
    from app.services.portline_client import PortlineClient
    logger = logging.getLogger("nexus.portline.worker")
    interval = max(5.0, float(get_settings().poll_repair_interval_seconds))
    client = PortlineClient()  # own instance: only this client is allowed to sit out 429 responses
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(_run_poll_repair_once, get_session_factory(), client)
        except Exception as exc:
            logger.warning("Background poll repair error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except TimeoutError:
            pass


async def _portline_worker_loop(stop_event: asyncio.Event) -> None:
    await asyncio.gather(_outbox_loop(stop_event), _poll_loop(stop_event))


async def _wake_portline(stop_event: asyncio.Event) -> None:
    """Free hosting sleeps idle services. Ask Portline to start, and close the circuit breaker once it answers.

    Skipped for a local Portline. Uses plain HTTP so these attempts do not count as failures.
    """
    from app.services.portline_client import _GLOBAL_CIRCUIT_BREAKER

    base_url = get_settings().portline_base_url.rstrip("/")
    if base_url.startswith(("http://localhost", "http://127.0.0.1")):
        return
    log = logging.getLogger("fortline.startup")
    async with httpx.AsyncClient(timeout=70.0) as client:
        for attempt in range(1, 13):
            if stop_event.is_set():
                return
            try:
                response = await client.get(f"{base_url}/health")
                if response.is_success:
                    _GLOBAL_CIRCUIT_BREAKER.record_success()
                    log.info("Portline is awake (attempt %s)", attempt)
                    return
            except httpx.HTTPError as exc:
                log.info("Portline is not up yet (attempt %s): %s", attempt, type(exc).__name__)
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=5.0)
            except TimeoutError:
                pass
    log.warning("Portline did not wake up within the startup window")


logger = logging.getLogger("maritera.main")


def _ensure_demo_data() -> None:
    """A public demo server must never open empty: load the sample shipments once and run the exception scan.

    Runs only when DEMO_MODE and DEMO_LOGIN_ENABLED are both on (production refuses both). It is idempotent, and a
    failure here is logged but never stops the server from starting.
    """
    try:
        from sqlalchemy import func, select

        from app.models.entities import ShipmentException
        from app.services.scan import run_scan
        from app.services.seed import seed_database

        with get_session_factory()() as session:
            result = seed_database(session)
            # Scan whenever nothing has been scanned yet, even if the shipments were loaded on an earlier start.
            if not session.scalar(select(func.count()).select_from(ShipmentException)):
                run_scan(session, "demo-startup")
            session.commit()
            logging.getLogger("maritera.main").info(
                "demo data ready: %s shipments (loaded now: %s)", result.get("shipments"), result.get("seeded"))
    except Exception:
        logging.getLogger("maritera.main").exception("could not prepare demo data")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    redaction.install()  # again: uvicorn adds its handlers after import
    init_db()
    settings = get_settings()
    if settings.app_env.lower() == "production" and settings.rate_limit_active and not (settings.rate_limit_redis_url or settings.gatekeeper_url):
        logging.getLogger("maritera.main").warning(
            "Rate limiting is per process (no RATE_LIMIT_REDIS_URL or GATEKEEPER_URL). "
            "Run a single API instance, or configure Redis, before scaling out.")
    if settings.demo_mode and settings.demo_login_enabled:
        _ensure_demo_data()
    worker_tasks = []
    stop_event = asyncio.Event()

    if settings.run_workers_in_process:
        logging.getLogger("fortline.startup").info("Starting in-process workers: document=1 portline=1")
        from app.worker import document_worker_loop

        worker_tasks.append(asyncio.create_task(document_worker_loop(stop_event)))
        worker_tasks.append(asyncio.create_task(_portline_worker_loop(stop_event)))
    elif settings.enable_portline_worker:
        logging.getLogger("fortline.startup").info("Starting API-owned Portline worker: portline=1 document=0")
        worker_tasks.append(asyncio.create_task(_portline_worker_loop(stop_event)))

    worker_tasks.append(asyncio.create_task(_wake_portline(stop_event)))

    yield

    if worker_tasks:
        stop_event.set()
        for worker_task in worker_tasks:
            try:
                await asyncio.wait_for(worker_task, timeout=5.0)
            except (TimeoutError, asyncio.CancelledError):
                worker_task.cancel()


app = FastAPI(title="MARITERA", version="0.1.0", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)
app.include_router(portline_webhook_router)
app.include_router(auth_router)
# Rate limit first, so a flood of bad or missing tokens is throttled before any other work.
app.include_router(router, dependencies=[Depends(limit_ip("api")), Depends(current_user)])


@app.middleware("http")
async def request_id(request: Request, call_next):
    incoming = request.headers.get("x-request-id", str(uuid.uuid4()))
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = incoming
    response.headers["X-Response-Time-Ms"] = str(int((time.perf_counter() - start) * 1000))
    return response


@app.exception_handler(AppError)
async def app_error_handler(_request: Request, exc: AppError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status,
        content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
        headers=exc.headers or None,
    )


@app.get("/", include_in_schema=False)
def root() -> dict:
    # Public on purpose: opening the API URL in a browser should say what it is, not "Bearer token required".
    return {"name": "MARITERA API", "status": "ok", "health": "/health", "app_routes": "/api/v1 (sign-in required)"}


@app.get("/health", include_in_schema=False)
def public_health() -> dict:
    storage = storage_status()
    settings_now = get_settings()
    features = {"malware_scanning": settings_now.malware_scanner.lower(), "llm": settings_now.llm_provider.lower(),
                "rate_limit": ratelimit.backend_name()}
    return {"features": features, "status": "ok" if storage["status"] == "ok" else "degraded", "document_worker": document_worker_status(), "storage": storage}


@app.get("/ready", include_in_schema=False)
def public_ready():
    session = get_session_factory()()
    try:
        from sqlalchemy import text

        session.execute(text("select 1"))
        worker = document_worker_status()
        storage = storage_status()
        body = {"status": "ready" if storage["status"] == "ok" else "not_ready", "database": "ok", "document_worker": worker, "storage": storage}
        return JSONResponse(body, status_code=200 if body["status"] == "ready" else 503)
    except Exception:
        logger.exception("readiness check failed")
        return JSONResponse({"status": "not_ready", "database": "unavailable"}, status_code=503)
    finally:
        session.close()
