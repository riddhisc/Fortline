from fastapi.testclient import TestClient

from app.core.security import current_user
from app.main import app

PUBLIC = {"/health", "/ready", "/api/v1/auth/login", "/api/v1/auth/refresh"}


def test_registered_routes_require_auth_outside_public_allowlist():
    for route in app.routes:
        if not getattr(route, "path", "") or route.path in PUBLIC:
            continue
        if route.path == "/docs" or route.path == "/redoc" or route.path == "/openapi.json":
            continue
        dependency_calls = {dependency.call for dependency in route.dependant.dependencies}
        assert current_user in dependency_calls, f"Route lacks auth dependency: {route.path}"


def test_public_health_and_login_are_reachable_without_token(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'auth.db').as_posix()}")
    from app.core.config import get_settings
    from app.db.session import reset_engine

    get_settings.cache_clear()
    reset_engine()
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200
        assert client.get("/api/v1/shipments").status_code == 401
        assert client.post("/api/v1/auth/login", json={"email": "admin@nexus.local", "password": "nexus-admin"}).status_code == 200
