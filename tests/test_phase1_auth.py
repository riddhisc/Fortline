from fastapi.testclient import TestClient

from app.core.security import current_user
from app.main import app

# The Portline webhook is not a login route: it is authenticated by an API key and an HMAC signature.
PUBLIC = {
    "/",  # friendly landing message only; returns no data (see test below)
    "/health",
    "/ready",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/api/v1/auth/logout",  # revokes by presenting the refresh token; never reveals state
    "/api/v1/auth/options",  # says whether demo sign-in is offered; no data
    "/api/v1/auth/demo-login",  # off by default; never issues an admin session (tests below)
    "/api/v1/integrations/portline/events",
}


def _requires(dependant, target):
    return any(
        dep.call is target or _requires(dep, target) for dep in dependant.dependencies
    )


def test_registered_routes_require_auth_outside_public_allowlist():
    for route in app.routes:
        if not getattr(route, "path", "") or route.path in PUBLIC:
            continue
        if route.path == "/docs" or route.path == "/redoc" or route.path == "/openapi.json":
            continue
        if route.path.endswith("/integrations/portline/events"):
            continue  # signed webhook: API key + HMAC, not a login token
        ok = _requires(route.dependant, current_user)
        assert ok, f"Route lacks auth dependency: {route.path}"


def test_public_health_and_login_are_reachable_without_token(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'auth.db').as_posix()}")
    from app.core.config import get_settings
    from app.db.session import reset_engine

    get_settings.cache_clear()
    reset_engine()
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200
        root = client.get("/")
        assert root.status_code == 200
        assert set(root.json()) == {"name", "status", "health", "app_routes"}
        assert client.get("/api/v1/shipments").status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": "admin@nexus.local", "password": "nexus-admin"}).status_code == 200


def _fresh_client(monkeypatch, tmp_path, **env):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'demo.db').as_posix()}")
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    from app.core.config import get_settings
    from app.db.session import reset_engine

    get_settings.cache_clear()
    reset_engine()
    return TestClient(app)


def _reset():
    from app.core.config import get_settings
    from app.db.session import reset_engine

    get_settings.cache_clear()
    reset_engine()


def test_demo_login_is_off_by_default(monkeypatch, tmp_path):
    try:
        with _fresh_client(monkeypatch, tmp_path) as client:
            assert client.get("/api/v1/auth/options").json() == {"demo_login": False}
            assert client.post("/api/v1/auth/demo-login").status_code == 404
    finally:
        _reset()


def test_demo_login_gives_a_non_admin_session(monkeypatch, tmp_path):
    try:
        with _fresh_client(monkeypatch, tmp_path, DEMO_LOGIN_ENABLED="true") as client:
            assert client.get("/api/v1/auth/options").json() == {"demo_login": True}
            first = client.post("/api/v1/auth/demo-login")
            assert first.status_code == 200
            assert first.json()["user"]["role"] == "analyst"
            headers = {"Authorization": f"Bearer {first.json()['access_token']}"}
            assert client.get("/api/v1/auth/me", headers=headers).json()["role"] == "analyst"
            assert client.get("/api/v1/users", headers=headers).status_code == 403
            second = client.post("/api/v1/auth/demo-login")
            assert second.json()["user"]["id"] == first.json()["user"]["id"]
            # the demo user has no usable password
            bad = client.post("/api/v1/auth/login", json={"email": "demo@fortline.local", "password": "demo"})
            assert bad.status_code == 401
    finally:
        _reset()
