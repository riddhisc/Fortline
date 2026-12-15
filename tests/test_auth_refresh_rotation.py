"""Refresh-token rotation, reuse detection, logout revocation, cookie flags and CSRF/origin checks."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import app

LOGIN = {"email": "admin@nexus.local", "password": "nexus-admin"}
ORIGIN = {"Origin": "http://localhost:5173"}


@pytest.fixture
def make_client(monkeypatch, tmp_path):
    clients = []

    def _make(**env):
        monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'auth.db').as_posix()}")
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        from app.core.config import get_settings
        from app.db.session import reset_engine

        get_settings.cache_clear()
        reset_engine()
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)
    from app.core.config import get_settings
    from app.db.session import reset_engine

    get_settings.cache_clear()
    reset_engine()


def _login(client):
    res = client.post("/api/v1/auth/login", json=LOGIN)
    assert res.status_code == 200, res.text
    return res


def test_login_sets_httponly_cookie_and_tracked_token(make_client):
    client = make_client()
    res = _login(client)
    cookie = res.headers["set-cookie"].lower()
    assert "maritera_refresh=" in cookie and "httponly" in cookie and "path=/api/v1/auth" in cookie
    assert "samesite=lax" in cookie
    import jwt

    claims = jwt.decode(res.json()["refresh_token"], options={"verify_signature": False})
    assert claims["jti"] and claims["fam"]


def test_cross_site_cookie_is_secure_and_samesite_none(make_client):
    client = make_client(REFRESH_COOKIE_SAMESITE="none")
    cookie = _login(client).headers["set-cookie"].lower()
    assert "samesite=none" in cookie and "secure" in cookie


def test_body_refresh_rotates_and_new_token_works(make_client):
    client = make_client()
    first = _login(client).json()["refresh_token"]
    res = client.post("/api/v1/auth/refresh", json={"refresh_token": first})
    assert res.status_code == 200
    second = res.json()["refresh_token"]
    assert second != first
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": second}).status_code == 200


def test_reuse_after_grace_revokes_whole_family(make_client):
    client = make_client(AUTH_REFRESH_REUSE_GRACE_SECONDS="0")
    first = _login(client).json()["refresh_token"]
    second = client.post("/api/v1/auth/refresh", json={"refresh_token": first}).json()["refresh_token"]
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": first}).status_code == 401  # stolen copy
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": second}).status_code == 401  # family dead


def test_reuse_within_grace_is_tolerated_for_racing_tabs(make_client):
    client = make_client(AUTH_REFRESH_REUSE_GRACE_SECONDS="30")
    first = _login(client).json()["refresh_token"]
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": first}).status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": first}).status_code == 200


def test_cookie_refresh_requires_trusted_origin(make_client):
    client = make_client()
    _login(client)
    assert client.post("/api/v1/auth/refresh").status_code == 403  # no Origin
    assert client.post("/api/v1/auth/refresh", headers={"Origin": "https://evil.example"}).status_code == 403
    ok = client.post("/api/v1/auth/refresh", headers=ORIGIN)
    assert ok.status_code == 200 and "maritera_refresh=" in ok.headers["set-cookie"]
    assert ok.json()["access_token"]


def test_logout_revokes_family_and_clears_cookie(make_client):
    client = make_client()
    refresh = _login(client).json()["refresh_token"]
    out = client.post("/api/v1/auth/logout", headers=ORIGIN)
    assert out.status_code == 200
    assert "max-age=0" in out.headers["set-cookie"].lower()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": refresh}).status_code == 401


def test_logout_with_cookie_needs_origin_but_never_errors_without_token(make_client):
    client = make_client()
    _login(client)
    assert client.post("/api/v1/auth/logout").status_code == 403
    fresh = make_client()
    fresh.cookies.clear()
    assert fresh.post("/api/v1/auth/logout").status_code == 200


def _legacy_token(sub_user_id, email="admin@nexus.local"):
    from app.core.security import create_token

    return create_token(SimpleNamespace(id=sub_user_id, email=email, role="admin"), "refresh", timedelta(days=1))


def _admin_id(client):
    from app.db.session import get_session_factory
    from app.models.entities import User

    with get_session_factory()() as s:
        return s.query(User).filter(User.email == "admin@nexus.local").one().id


def test_legacy_refresh_token_is_accepted_once_and_upgraded(make_client):
    client = make_client()
    legacy = _legacy_token(_admin_id(client))
    res = client.post("/api/v1/auth/refresh", json={"refresh_token": legacy})
    assert res.status_code == 200
    import jwt

    assert jwt.decode(res.json()["refresh_token"], options={"verify_signature": False}).get("jti")


def test_legacy_refresh_token_rejected_when_disabled(make_client):
    client = make_client(AUTH_ALLOW_LEGACY_REFRESH="false")
    legacy = _legacy_token(_admin_id(client))
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": legacy}).status_code == 401


def test_garbage_missing_and_expired_tokens_are_rejected(make_client):
    client = make_client()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": "nope"}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={}).status_code == 401
    token = _login(client).json()["refresh_token"]
    from app.db.session import get_session_factory
    from app.models.entities import RefreshToken

    with get_session_factory()() as s:
        for row in s.query(RefreshToken).all():
            row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        s.commit()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": token}).status_code == 401


def test_deactivated_user_cannot_refresh(make_client):
    client = make_client()
    token = _login(client).json()["refresh_token"]
    from app.db.session import get_session_factory
    from app.models.entities import User

    with get_session_factory()() as s:
        s.query(User).filter(User.email == "admin@nexus.local").one().is_active = False
        s.commit()
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": token}).status_code == 401
