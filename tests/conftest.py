import asyncio
import os
import socket
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.core.config import get_settings
from app.db.session import reset_engine


@pytest.fixture(autouse=True)
def isolated_postgres_database(monkeypatch):
    """Give every PostgreSQL test a clean schema, matching SQLite tmp_path isolation."""
    base_url = os.environ.get("TEST_DATABASE_URL", "")
    if not base_url.startswith("postgres"):
        yield
        return

    schema = f"test_{uuid.uuid4().hex}"
    admin_engine = create_engine(base_url)
    with admin_engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    scoped_url = make_url(base_url).update_query_dict(
        {"options": f"-csearch_path={schema}"}
    ).render_as_string(hide_password=False)
    monkeypatch.setenv("TEST_DATABASE_URL", scoped_url)
    monkeypatch.setenv("DATABASE_URL", scoped_url)
    get_settings.cache_clear()
    reset_engine()
    from app.db.base import Base
    from app.db.session import get_engine

    Base.metadata.create_all(get_engine())
    try:
        yield
    finally:
        reset_engine()
        with admin_engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        admin_engine.dispose()
        get_settings.cache_clear()


def _windows_socketpair(*_args, **_kwargs):
    """TCP loopback fallback for this host's blocked AF_UNIX socketpair."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    left = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    left.connect(listener.getsockname())
    right, _ = listener.accept()
    listener.close()
    return left, right


@pytest.fixture(autouse=True)
def stable_windows_testclient(monkeypatch):
    """Keep every TestClient, including small local clients, off Proactor socketpair setup."""
    if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if os.name == "nt":
        monkeypatch.setattr(socket, "socketpair", _windows_socketpair)
    yield


@pytest.fixture
def client(tmp_path, monkeypatch):
    # AnyIO's Windows TestClient portal can hang while creating a Proactor
    # socketpair. Selector policy is stable for synchronous HTTPX tests and
    # does not affect the production Uvicorn event loop.
    if hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    if os.name == "nt":
        monkeypatch.setattr(socket, "socketpair", _windows_socketpair)
    database_url = os.environ.get("TEST_DATABASE_URL")
    if not database_url:
        database = (tmp_path / "nexus.db").as_posix()
        database_url = f"sqlite:///{database}"
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("API_KEY", "test-key")
    monkeypatch.setenv("DEMO_MODE", "true")
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("SYNC_BACKOFF_SECONDS", "0")
    monkeypatch.setenv("SYNC_TIMEOUT_SECONDS", "2")
    monkeypatch.setenv("PORTLINE_API_KEY", "test-portline-api-key")
    monkeypatch.setenv("PORTLINE_INBOUND_API_KEY", "test-portline-inbound-key")
    monkeypatch.setenv("PORTLINE_TO_FORTLINE_SECRET", "test-portline-to-fortline-secret")
    monkeypatch.setenv("FORTLINE_TO_PORTLINE_SECRET", "test-fortline-to-portline-secret")
    get_settings.cache_clear()
    reset_engine()
    from app.main import app

    with TestClient(app) as test_client:
        login = test_client.post(
            "/api/v1/auth/login",
            json={"email": "admin@nexus.local", "password": "nexus-admin"},
        )
        assert login.status_code == 200, login.text
        test_client.headers.update({
            "Authorization": f"Bearer {login.json()['access_token']}",
            "X-Actor": "admin@nexus.local",
            "X-API-Key": "test-key",
        })
        yield test_client
    reset_engine()
    get_settings.cache_clear()


@pytest.fixture
def auth_headers(client):
    response = client.post("/api/v1/auth/login", json={"email": "admin@nexus.local", "password": "nexus-admin"})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}", "X-Actor": "tester"}


def test_postgres_available_in_ci():
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("postgres"):
        pytest.skip("Postgres is checked when DATABASE_URL points at it")
    from sqlalchemy import create_engine, text

    engine = create_engine(url)
    with engine.connect() as connection:
        assert connection.execute(text("select 1")).scalar() == 1


@pytest.fixture(autouse=True)
def reset_storage_caches():
    """Settings, the S3 client cache and the health cache must not leak between tests."""
    import app.main as main_module
    import app.storage.s3 as s3_module
    from app.core.config import get_settings

    get_settings.cache_clear()
    s3_module._cached = None
    main_module._STORAGE_CACHE.update(at=0.0, value=None)
    yield
    get_settings.cache_clear()
    s3_module._cached = None
    main_module._STORAGE_CACHE.update(at=0.0, value=None)
