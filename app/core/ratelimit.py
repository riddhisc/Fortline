"""Request rate limiting for Fortline's API.

Two layers, both off in local development and on in production (override with RATE_LIMIT_ENABLED):

1. A built-in in-memory limiter. Always available, so a login flood is throttled even when nothing else is up.
2. An optional shared check against the Gatekeeper service (GATEKEEPER_URL and GATEKEEPER_API_KEY). It adds
   cross-instance counts, a penalty ladder and a dashboard. Gatekeeper must never be able to take Fortline
   down, so the call has a short timeout and a circuit breaker, and any failure simply falls back to layer 1.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass

import httpx
from fastapi import Depends, Request

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import current_user
from app.models.entities import User

logger = logging.getLogger("fortline.ratelimit")


@dataclass(frozen=True)
class Rule:
    name: str  # also the logical route sent to Gatekeeper: /fortline/<name>
    limit: int
    window_seconds: int
    remote: bool = True  # also ask Gatekeeper (when configured)


RULES: dict[str, Rule] = {r.name: r for r in (
    Rule("login", 10, 60),                          # per visitor IP: password guessing
    Rule("login_account", 5, 300, remote=False),    # failed attempts per account and visitor IP
    Rule("login_account_global", 30, 900, remote=False),  # failed attempts per account across IPs
    Rule("demo_login", 20, 60),
    Rule("refresh", 30, 60, remote=False),
    Rule("ask", 15, 60),                            # per user: each question can cost an LLM call
    Rule("upload", 10, 60),                         # per user: uploads, imports and other heavy work
    Rule("pickup", 5, 60),                          # per user: creates records in Portline
    Rule("admin_action", 10, 60),                   # per user: user creation, scans, syncs, demo seeding
    Rule("api", 300, 60, remote=False),             # per visitor IP: everything else under /api/v1
)}


class LocalLimiter:
    """Sliding-window log per key, with a cap on tracked keys so memory stays bounded."""

    def __init__(self, max_keys: int = 10_000, clock: Callable[[], float] = time.monotonic):
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._max_keys = max_keys
        self._clock = clock
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Record one request. Returns (allowed, seconds_until_allowed)."""
        now = self._clock()
        with self._lock:
            hits = self._get_hits(key)
            allowed, retry = self._check(hits, limit, window_seconds, now)
            if not allowed:
                return False, retry
            hits.append(now)
            return True, 0

    def peek(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        """Check a key without recording a request."""
        now = self._clock()
        with self._lock:
            hits = self._hits.get(key)
            if hits is None:
                return True, 0
            self._hits.move_to_end(key)
            return self._check(hits, limit, window_seconds, now)

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def _get_hits(self, key: str) -> deque[float]:
        hits = self._hits.get(key)
        if hits is None:
            hits = deque()
            self._hits[key] = hits
            while len(self._hits) > self._max_keys:
                self._hits.popitem(last=False)
        else:
            self._hits.move_to_end(key)
        return hits

    @staticmethod
    def _check(hits: deque[float], limit: int, window_seconds: int, now: float) -> tuple[bool, int]:
        cutoff = now - window_seconds
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= limit:
            return False, max(1, math.ceil(hits[0] + window_seconds - now))
        return True, 0


class _Breaker:
    """After `threshold` failures in a row, skip Gatekeeper for `reset_seconds`, then try again."""

    def __init__(self, threshold: int = 3, reset_seconds: float = 30.0, clock: Callable[[], float] = time.monotonic):
        self._threshold = threshold
        self._reset = reset_seconds
        self._clock = clock
        self._failures = 0
        self._open_until = 0.0
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            return self._clock() >= self._open_until

    def success(self) -> None:
        with self._lock:
            self._failures = 0

    def failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self._threshold:
                self._open_until = self._clock() + self._reset
                self._failures = 0
                logger.warning("Gatekeeper is not answering; using the built-in limiter only for %.0fs", self._reset)


_local = LocalLimiter()
_breaker = _Breaker()
_http_cache: tuple[tuple[str, str, float], httpx.Client] | None = None
_warned_auth = False
_warned_ip_header = False


def reset_state() -> None:
    """Forget all counters and close any HTTP client. Used by tests."""
    global _local, _breaker, _http_cache, _warned_auth, _warned_ip_header
    _local = LocalLimiter()
    _breaker = _Breaker()
    if _http_cache is not None:
        _http_cache[1].close()
    _http_cache = None
    _warned_auth = False
    _warned_ip_header = False


def client_ip(request: Request) -> str:
    global _warned_ip_header
    header = get_settings().client_ip_header.strip().lower()
    if header:
        value = request.headers.get(header, "").split(",")[0].strip()
        if value:
            return value
        if get_settings().rate_limit_active and not _warned_ip_header:
            _warned_ip_header = True
            logger.warning("Configured client IP header %s was missing; using the request socket address", header)
    return request.client.host if request.client else "unknown"


def _http() -> httpx.Client:
    global _http_cache
    s = get_settings()
    config = (s.gatekeeper_url.rstrip("/"), s.gatekeeper_api_key, s.gatekeeper_timeout_seconds)
    if _http_cache is None or _http_cache[0] != config:
        if _http_cache is not None:
            _http_cache[1].close()
        timeout = httpx.Timeout(config[2], connect=min(config[2], 0.5))
        _http_cache = (config, httpx.Client(base_url=config[0], timeout=timeout))
    return _http_cache[1]


def _remote_check(rule: Rule, ip: str, user_id: str | None) -> dict | None:
    """Ask Gatekeeper. Returns its answer, or None when it could not be asked (the caller then carries on)."""
    global _warned_auth
    s = get_settings()
    if not (s.gatekeeper_url and s.gatekeeper_api_key) or not _breaker.allow():
        return None
    subject = {"type": "user", "value": user_id} if user_id else {"type": "ip", "value": ip}
    try:
        response = _http().post(
            "/v1/check",
            json={"subject": subject, "route": f"/fortline/{rule.name}", "method": "POST"},
            headers={"authorization": f"Bearer {s.gatekeeper_api_key}"},
        )
    except httpx.HTTPError as exc:
        logger.info("Gatekeeper check failed (%s)", type(exc).__name__)
        _breaker.failure()
        return None
    if response.status_code in (401, 403):
        # A bad or revoked key is a configuration problem, not an outage: say so loudly, once.
        if not _warned_auth:
            _warned_auth = True
            logger.error("Gatekeeper rejected GATEKEEPER_API_KEY (HTTP %s); using the built-in limiter only", response.status_code)
        _breaker.success()
        return None
    if response.status_code >= 500 or response.status_code == 429:
        _breaker.failure()
        return None
    try:
        data = response.json()
    except ValueError:
        _breaker.failure()
        return None
    if response.status_code >= 400 or data.get("decision") not in {"allow", "deny", "challenge"}:
        return None
    _breaker.success()
    return data


def _deny(retry_seconds: int) -> AppError:
    return AppError(
        "rate_limited",
        f"Too many requests. Please try again in {retry_seconds} seconds.",
        status=429,
        details={"retry_after_seconds": retry_seconds},
        headers={"Retry-After": str(retry_seconds)},
    )


def enforce(
    request: Request,
    rule_name: str,
    *,
    user_id: str | None = None,
    subject: str | None = None,
    check_only: bool = False,
) -> None:
    """Raise a 429 AppError if this caller is over the limit for the named rule."""
    if not get_settings().rate_limit_active:
        return
    rule = RULES[rule_name]
    ip = client_ip(request)
    key = subject or user_id or ip
    local_key = f"{rule.name}:{key}"
    check = _local.peek if check_only else _local.hit
    allowed, retry = check(local_key, rule.limit, rule.window_seconds)
    if not allowed:
        raise _deny(retry)
    if rule.remote:
        decision = _remote_check(rule, ip, user_id)
        # Fortline has no challenge screen, so Gatekeeper's "challenge" is treated as "deny".
        if decision is not None and decision["decision"] != "allow":
            raise _deny(max(1, math.ceil(float(decision.get("retryAfterMs") or 1000) / 1000)))


def clear_local(rule_name: str, subject: str) -> None:
    """Clear a locally tracked subject after a successful credential check."""
    _local.clear(f"{rule_name}:{subject}")


def limit_ip(rule_name: str) -> Callable[[Request], None]:
    """Dependency: count this rule per visitor IP."""

    def dependency(request: Request) -> None:
        enforce(request, rule_name)

    return dependency


def limit_user(rule_name: str) -> Callable[..., None]:
    """Dependency: count this rule per signed-in user."""

    def dependency(request: Request, user: User = Depends(current_user)) -> None:
        enforce(request, rule_name, user_id=str(user.id))

    return dependency
