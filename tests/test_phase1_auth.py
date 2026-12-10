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
