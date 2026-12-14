import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from starlette.requests import Request

from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AppError
from app.db.session import reset_engine
from app.main import app, app_error_handler


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    for name in ("RATE_LIMIT_ENABLED", "GATEKEEPER_URL", "GATEKEEPER_API_KEY", "CLIENT_IP_HEADER"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    ratelimit.reset_state()
    yield
    get_settings.cache_clear()
    ratelimit.reset_state()


def _enable(monkeypatch, **env):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()


def _request(headers=None, host="10.0.0.1"):
    raw = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    return Request({"type": "http", "headers": raw, "client": (host, 1234)})


def _mini_client():
    mini = FastAPI()
    mini.add_exception_handler(AppError, app_error_handler)

    @mini.post("/thing", dependencies=[Depends(ratelimit.limit_ip("login"))])
    def thing() -> dict:
        return {"ok": True}

    return TestClient(mini)


def _fake_gatekeeper(monkeypatch, handler):
    client = httpx.Client(base_url="http://gatekeeper.test", transport=httpx.MockTransport(handler))
    monkeypatch.setattr(ratelimit, "_http", lambda: client)


def test_local_limiter_blocks_then_recovers():
    now = [0.0]
    limiter = ratelimit.LocalLimiter(clock=lambda: now[0])
    assert [limiter.hit("k", 3, 60)[0] for _ in range(3)] == [True, True, True]
    assert limiter.hit("k", 3, 60) == (False, 60)
    now[0] = 30.0
    assert limiter.hit("k", 3, 60) == (False, 30)
    now[0] = 61.0
    assert limiter.hit("k", 3, 60) == (True, 0)


def test_local_limiter_caps_how_many_keys_it_tracks():
    limiter = ratelimit.LocalLimiter(max_keys=3)
    for i in range(10):
        limiter.hit(f"k{i}", 5, 60)
    assert len(limiter._hits) == 3


def test_client_ip_uses_the_configured_header_and_ignores_forwarded_for():
    both = _request({"cf-connecting-ip": "203.0.113.9", "x-forwarded-for": "1.1.1.1, 2.2.2.2"})
    assert ratelimit.client_ip(both) == "203.0.113.9"
    # A visitor can put anything in X-Forwarded-For on Render, so it must never decide who they are.
    assert ratelimit.client_ip(_request({"x-forwarded-for": "1.1.1.1"})) == "10.0.0.1"


def test_missing_client_ip_header_warns_once_when_limits_are_enabled(monkeypatch, caplog):
    _enable(monkeypatch)
    with caplog.at_level("WARNING", logger="fortline.ratelimit"):
        assert ratelimit.client_ip(_request()) == "10.0.0.1"
        assert ratelimit.client_ip(_request()) == "10.0.0.1"
    warnings = [record for record in caplog.records if "Configured client IP header" in record.message]
    assert len(warnings) == 1


def test_limits_are_off_by_default_outside_production():
    request = _request()
    for _ in range(50):
        ratelimit.enforce(request, "login")


def test_over_the_limit_gets_429_with_retry_after(monkeypatch):
    _enable(monkeypatch)
    client = _mini_client()
    assert [client.post("/thing").status_code for _ in range(10)] == [200] * 10
    blocked = client.post("/thing")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"
    assert int(blocked.headers["retry-after"]) >= 1


def test_each_visitor_has_their_own_limit(monkeypatch):
    _enable(monkeypatch)
    client = _mini_client()
    for _ in range(10):
        client.post("/thing", headers={"cf-connecting-ip": "198.51.100.1"})
    assert client.post("/thing", headers={"cf-connecting-ip": "198.51.100.1"}).status_code == 429
    assert client.post("/thing", headers={"cf-connecting-ip": "198.51.100.2"}).status_code == 200


def test_gatekeeper_deny_is_enforced(monkeypatch):
    _enable(monkeypatch)
    monkeypatch.setattr(ratelimit, "_remote_check", lambda rule, ip, user_id: {"decision": "deny", "retryAfterMs": 4200})
    response = _mini_client().post("/thing")
    assert response.status_code == 429
    assert response.headers["retry-after"] == "5"


def test_gatekeeper_challenge_is_treated_as_deny(monkeypatch):
    _enable(monkeypatch)
    monkeypatch.setattr(ratelimit, "_remote_check", lambda rule, ip, user_id: {"decision": "challenge", "retryAfterMs": 1000})
    assert _mini_client().post("/thing").status_code == 429


def test_gatekeeper_receives_the_expected_request(monkeypatch):
    _enable(monkeypatch, GATEKEEPER_URL="http://gatekeeper.test", GATEKEEPER_API_KEY="gk_live_test")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers["authorization"], request.read()))
        return httpx.Response(200, json={"decision": "allow", "reason": "ok", "limit": 10, "remaining": 9})

    _fake_gatekeeper(monkeypatch, handler)
    assert _mini_client().post("/thing", headers={"cf-connecting-ip": "203.0.113.7"}).status_code == 200
    path, auth, body = seen[0]
    assert (path, auth) == ("/v1/check", "Bearer gk_live_test")
    assert b'"/fortline/login"' in body and b"203.0.113.7" in body


def test_gatekeeper_outage_falls_back_to_the_built_in_limiter(monkeypatch):
    _enable(monkeypatch, GATEKEEPER_URL="http://gatekeeper.test", GATEKEEPER_API_KEY="gk_live_test")

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("asleep", request=request)

    _fake_gatekeeper(monkeypatch, handler)
    client = _mini_client()
    assert [client.post("/thing").status_code for _ in range(10)] == [200] * 10  # still served
    assert client.post("/thing").status_code == 429  # and still limited locally


def test_breaker_stops_calling_gatekeeper_after_repeated_failures(monkeypatch):
    _enable(monkeypatch, GATEKEEPER_URL="http://gatekeeper.test", GATEKEEPER_API_KEY="gk_live_test")
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503)

    _fake_gatekeeper(monkeypatch, handler)
    client = _mini_client()
    for _ in range(8):
        client.post("/thing")
    assert len(calls) == 3


def test_a_rejected_gatekeeper_key_does_not_block_visitors(monkeypatch):
    _enable(monkeypatch, GATEKEEPER_URL="http://gatekeeper.test", GATEKEEPER_API_KEY="revoked")
    _fake_gatekeeper(monkeypatch, lambda request: httpx.Response(401, json={"code": "api_key_revoked"}))
    assert _mini_client().post("/thing").status_code == 200
    assert ratelimit._warned_auth is True


def test_login_is_throttled_per_account(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'rl.db').as_posix()}")
    _enable(monkeypatch)
    reset_engine()
    try:
        with TestClient(app) as client:
            body = {"email": "someone@example.com", "password": "wrong-password"}
            codes = [client.post("/api/v1/auth/login", json=body).status_code for _ in range(6)]
            assert codes == [401, 401, 401, 401, 401, 429]
            assert client.get("/health").status_code == 200
    finally:
        reset_engine()


def test_failed_attempts_are_scoped_to_account_and_ip(client, monkeypatch):
    _enable(monkeypatch)
    body = {"email": "admin@nexus.local", "password": "wrong-password"}
    assert [client.post("/api/v1/auth/login", json=body, headers={"cf-connecting-ip": "198.51.100.10"}).status_code for _ in range(5)] == [401] * 5
    response = client.post(
        "/api/v1/auth/login",
        json={"email": " admin@nexus.local ", "password": "nexus-admin"},
        headers={"cf-connecting-ip": "198.51.100.11"},
    )
    assert response.status_code == 200


def test_successful_logins_do_not_consume_account_failure_limit(client, monkeypatch):
    _enable(monkeypatch)
    body = {"email": "admin@nexus.local", "password": "nexus-admin"}
    assert [client.post("/api/v1/auth/login", json=body, headers={"cf-connecting-ip": "198.51.100.12"}).status_code for _ in range(6)] == [200] * 6


def test_account_ip_failure_limit_returns_retry_after(client, monkeypatch):
    _enable(monkeypatch)
    body = {"email": "admin@nexus.local", "password": "wrong-password"}
    for _ in range(5):
        assert client.post("/api/v1/auth/login", json=body, headers={"cf-connecting-ip": "198.51.100.13"}).status_code == 401
    blocked = client.post("/api/v1/auth/login", json=body, headers={"cf-connecting-ip": "198.51.100.13"})
    assert blocked.status_code == 429
    assert blocked.headers.get("retry-after")
    assert blocked.json()["error"]["message"].startswith("Too many requests")


def test_account_global_failure_limit_catches_distributed_guessing(client, monkeypatch):
    _enable(monkeypatch)
    body = {"email": "not-registered@example.com", "password": "wrong-password"}
    for index in range(30):
        response = client.post(
            "/api/v1/auth/login",
            json=body,
            headers={"cf-connecting-ip": f"198.51.101.{index + 1}"},
        )
        assert response.status_code == 401
    blocked = client.post(
        "/api/v1/auth/login",
        json=body,
        headers={"cf-connecting-ip": "198.51.101.31"},
    )
    assert blocked.status_code == 429
