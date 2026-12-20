"""Shared (Redis) rate limiting.

The Redis tests need a real server: set REDIS_TEST_URL (for example redis://127.0.0.1:6399/0). Without it they are
reported as SKIPPED, not passed. The fallback test needs no server.
"""

import os
import subprocess
import sys
import time

import pytest
from starlette.requests import Request

from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AppError

REDIS_URL = os.environ.get("REDIS_TEST_URL", "")
needs_redis = pytest.mark.skipif(not REDIS_URL, reason="REDIS_TEST_URL not set: no Redis server available")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for name in ("RATE_LIMIT_ENABLED", "RATE_LIMIT_REDIS_URL", "GATEKEEPER_URL", "GATEKEEPER_API_KEY", "CLIENT_IP_HEADER"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    ratelimit.reset_state()
    yield
    get_settings.cache_clear()
    ratelimit.reset_state()


def _request(host="10.0.0.1"):
    return Request({"type": "http", "headers": [], "client": (host, 1234)})


@pytest.fixture
def limiter():
    lim = ratelimit.RedisLimiter(REDIS_URL, 1.0, prefix=f"test:{time.time_ns()}:")
    yield lim
    lim.close()


@needs_redis
def test_sliding_window_blocks_then_releases(limiter):
    assert [limiter.hit("k", 2, 1)[0] for _ in range(3)] == [True, True, False]
    assert limiter.hit("k", 2, 1)[1] >= 1  # retry-after is reported
    time.sleep(1.2)
    assert limiter.hit("k", 2, 1)[0] is True


@needs_redis
def test_peek_does_not_count_and_clear_resets(limiter):
    for _ in range(3):
        assert limiter.peek("k", 1, 60)[0] is True
    assert limiter.hit("k", 1, 60)[0] is True
    assert limiter.peek("k", 1, 60)[0] is False
    limiter.clear("k")
    assert limiter.peek("k", 1, 60)[0] is True


@needs_redis
def test_two_processes_share_one_limit():
    """Two separate Python processes (two API instances) must together stay within the limit."""
    prefix = f"test:{time.time_ns()}:"
    code = (
        "import sys;from app.core.ratelimit import RedisLimiter;"
        f"l=RedisLimiter({REDIS_URL!r},1.0,prefix={prefix!r});"
        "print(sum(l.hit('shared',5,60)[0] for _ in range(4)))"
    )
    outs = [subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True) for _ in range(2)]
    assert sum(int(o.stdout.strip()) for o in outs) == 5  # 8 attempts, limit 5


@needs_redis
def test_concurrent_hits_never_exceed_the_limit(limiter):
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(16) as pool:
        allowed = sum(r[0] for r in pool.map(lambda _: limiter.hit("race", 10, 60), range(60)))
    assert allowed == 10


@needs_redis
def test_enforce_uses_redis_across_a_simulated_second_instance(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_REDIS_URL", REDIS_URL)
    get_settings.cache_clear()
    ratelimit._redis().clear("login:10.9.9.9")
    for _ in range(10):
        ratelimit.enforce(_request("10.9.9.9"), "login")
    ratelimit.reset_state()  # a different process has none of the first process's in-memory counters
    with pytest.raises(AppError) as exc:
        ratelimit.enforce(_request("10.9.9.9"), "login")
    assert exc.value.status == 429
    assert ratelimit.backend_name() == "redis"
    ratelimit._redis().clear("login:10.9.9.9")


def test_unreachable_redis_degrades_to_per_process_limits(monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_REDIS_URL", "redis://127.0.0.1:1/0")  # nothing listens here
    monkeypatch.setenv("RATE_LIMIT_REDIS_TIMEOUT_SECONDS", "0.1")
    get_settings.cache_clear()
    for _ in range(10):
        ratelimit.enforce(_request("10.8.8.8"), "login")  # no error: Redis failure is not a request failure
    with pytest.raises(AppError) as exc:
        ratelimit.enforce(_request("10.8.8.8"), "login")
    assert exc.value.status == 429  # still limited, by the local counters


def test_broken_redis_client_construction_never_fails_a_request(monkeypatch):
    """A bad URL or a missing redis package must degrade to local limits, not raise from enforce()."""
    monkeypatch.setenv("RATE_LIMIT_ENABLED", "true")
    monkeypatch.setenv("RATE_LIMIT_REDIS_URL", "not-a-redis-url")
    get_settings.cache_clear()

    def broken():
        raise ImportError("No module named 'redis'")

    monkeypatch.setattr(ratelimit, "_redis", broken)
    for _ in range(10):
        ratelimit.enforce(_request("10.7.7.7"), "login")
    with pytest.raises(AppError) as exc:
        ratelimit.enforce(_request("10.7.7.7"), "login")
    assert exc.value.status == 429
