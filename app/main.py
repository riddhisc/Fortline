import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.portline_webhook import router as portline_webhook_router
from app.api.v1.router import router
from app.auth.router import router as auth_router
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.logging import configure_logging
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
                full_name="NEXUS Administrator",
                role="admin",
            ))
        session.commit()
    finally:
        session.close()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="NEXUS AI", version="0.1.0", lifespan=lifespan,
              docs_url=None, redoc_url=None, openapi_url=None)
settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(portline_webhook_router)
app.include_router(auth_router)
app.include_router(router, dependencies=[Depends(current_user)])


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
    )


@app.get("/")
def root(_user=Depends(current_user)) -> dict:
    return {"name": "NEXUS AI", "docs": "/docs", "health": "/api/v1/health"}


@app.get("/health", include_in_schema=False)
def public_health() -> dict:
    return {"status": "ok"}


@app.get("/ready", include_in_schema=False)
def public_ready() -> dict:
    session = get_session_factory()()
    try:
        from sqlalchemy import text

        session.execute(text("select 1"))
        return {"status": "ready", "database": "ok"}
    finally:
        session.close()
