"""Portline API Client with HMAC signing, circuit breaker, retries, and backoff."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import random
import threading
import time
import uuid
from datetime import UTC, datetime
from enum import Enum
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)


class CircuitState(str, Enum):  # noqa: UP042 - preserve serialized enum behavior
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


def _retry_after_seconds(value: str | None) -> float:
    try:
        return min(65.0, max(1.0, float(value or 5)))
    except ValueError:
        return 5.0


class CircuitBreakerOpenError(AppError):
    def __init__(self, message: str = "Circuit breaker is OPEN. Portline is temporarily unreachable."):
        super().__init__(code="circuit_breaker_open", message=message, status=503)


class CircuitBreaker:
    """Thread-safe circuit breaker with failure threshold and automatic cooldown."""

    def __init__(
        self,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
    ):
        self.failure_threshold = failure_threshold
        self.recovery_timeout_seconds = recovery_timeout_seconds
        self.state = CircuitState.CLOSED
        self.failure_count = 0
        self.last_state_change = time.time()
        self._lock = threading.Lock()

    def can_execute(self) -> bool:
        with self._lock:
            now = time.time()
            if self.state == CircuitState.OPEN:
                if now - self.last_state_change >= self.recovery_timeout_seconds:
                    logger.info("CircuitBreaker transitioning from OPEN to HALF_OPEN")
                    self.state = CircuitState.HALF_OPEN
                    self.last_state_change = now
                    return True
                return False
            return True

    def record_success(self) -> None:
        with self._lock:
            if self.state in (CircuitState.HALF_OPEN, CircuitState.OPEN):
                logger.info("CircuitBreaker success: transitioning to CLOSED")
            self.state = CircuitState.CLOSED
            self.failure_count = 0
            self.last_state_change = time.time()

    def record_failure(self) -> None:
        with self._lock:
            self.failure_count += 1
            now = time.time()
            if self.state == CircuitState.HALF_OPEN or self.failure_count >= self.failure_threshold:
                if self.state != CircuitState.OPEN:
                    logger.warning(
                        "CircuitBreaker failure threshold reached (%d): opening circuit",
                        self.failure_count,
                    )
                self.state = CircuitState.OPEN
                self.last_state_change = now


_GLOBAL_CIRCUIT_BREAKER = CircuitBreaker()


class PortlineClient:
    """HTTP client communicating with Portline's authoritative road logistics service."""

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        secret: str | None = None,
        timeout: float | None = None,
        max_retries: int | None = None,
        circuit_breaker: CircuitBreaker | None = None,
    ):
        settings = get_settings()
        self.base_url = (base_url or settings.portline_base_url).rstrip("/")
        self.api_key = api_key or settings.portline_api_key
        self.secret = secret or settings.fortline_to_portline_secret
        self.timeout = timeout if timeout is not None else settings.portline_timeout_seconds
        self.max_retries = max_retries if max_retries is not None else settings.portline_max_retries
        self.circuit_breaker = circuit_breaker or _GLOBAL_CIRCUIT_BREAKER
        # How many 429 responses to sit out. Zero for interactive calls; the poller raises it.
        self.rate_limit_waits = 0
        self.heartbeat = None  # called before each rate-limit wait, so a caller holding a lease can renew it

    def _sign_request(
        self,
        content: bytes,
        request_id: str | None = None,
        idempotency_key: str | None = None,
        method: str = "POST",
        target: str = "/",
    ) -> dict[str, str]:
        t = int(time.time())
        to_sign = f"{t}.".encode() + content
        sig = hmac.new(self.secret.encode("utf-8"), to_sign, hashlib.sha256).hexdigest()
        v2_msg = f"v2.{t}.{method.upper()}.{target}.".encode() + content
        sig2 = hmac.new(self.secret.encode("utf-8"), v2_msg, hashlib.sha256).hexdigest()

        headers = {
            "Content-Type": "application/json",
            "X-Api-Key": self.api_key,
            "X-Signature": f"t={t},v1={sig},v2={sig2}",
            "X-Request-ID": request_id or str(uuid.uuid4()),
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def request(
        self,
        method: str,
        path: str,
        json_data: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        request_id: str | None = None,
        idempotency_key: str | None = None,
        want_headers: bool = False,
    ) -> Any:
        """Send an authenticated, signed, resilient HTTP request to Portline.

        With ``want_headers`` the result is ``(body, response_headers)``.
        """
        if not self.circuit_breaker.can_execute():
            raise CircuitBreakerOpenError(
                f"Circuit breaker is OPEN. Fast-failing call to {method} {path}"
            )

        url = f"{self.base_url}{path}"
        raw_body = (
            json.dumps(json_data, separators=(",", ":")).encode("utf-8")
            if json_data is not None
            else b""
        )
        last_error: Exception | None = None
        attempt, rate_limit_waits = 0, 0
        while attempt < self.max_retries:
            attempt += 1
            # Signed per attempt so a long rate-limit wait cannot make the timestamp stale.
            headers = self._sign_request(
                content=raw_body,
                method=method,
                target=httpx.URL(url, params=params).raw_path.decode(),
                request_id=request_id,
                idempotency_key=idempotency_key,
            )
            try:
                with httpx.Client(timeout=self.timeout) as client:
                    resp = client.request(
                        method=method,
                        url=url,
                        content=raw_body if raw_body else None,
                        headers=headers,
                        params=params,
                    )

                if resp.status_code >= 500:
                    raise httpx.HTTPStatusError(
                        f"Server error {resp.status_code}: {resp.text}",
                        request=resp.request,
                        response=resp,
                    )

                if resp.status_code == 429:
                    # The partner is healthy and asking us to slow down: not a failure for the breaker.
                    wait = _retry_after_seconds(resp.headers.get("Retry-After"))
                    if rate_limit_waits < self.rate_limit_waits:
                        rate_limit_waits += 1
                        attempt -= 1
                        logger.info("Portline rate limit on %s, waiting %.0fs", path, wait)
                        if self.heartbeat:
                            self.heartbeat()
                        time.sleep(wait)
                        continue
                    raise AppError(
                        code="portline_request_failed",
                        message=f"Portline is rate limiting {method} {path}",
                        status=502,
                        details={"upstream_status": 429},
                    )

                if 400 <= resp.status_code < 500:
                    # Portline answered and rejected the request (bad credentials, unknown job, invalid
                    # payload). Retrying cannot help, and it is not an outage, so do not trip the breaker.
                    self.circuit_breaker.record_success()
                    raise AppError(
                        code="portline_request_failed",
                        message=f"Portline rejected {method} {path} with {resp.status_code}: {resp.text[:300]}",
                        status=502,
                        details={"upstream_status": resp.status_code},
                    )

                resp.raise_for_status()
                self.circuit_breaker.record_success()
                body = resp.json() if resp.content else {}
                return (body, resp.headers) if want_headers else body

            except (httpx.TimeoutException, httpx.TransportError, httpx.HTTPStatusError) as exc:
                last_error = exc
                logger.warning(
                    "Portline %s %s attempt %d/%d failed: %s",
                    method,
                    path,
                    attempt,
                    self.max_retries,
                    exc,
                )
                if attempt < self.max_retries:
                    # Exponential backoff with jitter
                    backoff = (2 ** (attempt - 1)) * 0.25 + random.uniform(0.01, 0.1)
                    time.sleep(backoff)
                else:
                    self.circuit_breaker.record_failure()

        raise AppError(
            code="portline_request_failed",
            message=f"Failed to communicate with Portline ({method} {path}): {last_error}",
            status=502,
        ) from last_error

    # Pinned Portline REST Endpoints

    def get_health(self) -> dict[str, Any]:
        return self.request("GET", "/health")

    def get_contract_version(self) -> dict[str, Any]:
        return self.request("GET", "/api/contract-version")

    def get_jobs(
        self,
        updated_since: str | datetime | None = None,
        status: str | None = None,
        kind: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> list[dict[str, Any]] | dict[str, Any]:
        # sort=updated_asc asks Portline for stable keyset pagination (older Portlines ignore it).
        params: dict[str, Any] = {"limit": limit, "sort": "updated_asc"}
        if updated_since:
            if isinstance(updated_since, datetime):
                if updated_since.tzinfo is None:
                    updated_since = updated_since.replace(tzinfo=UTC)
                params["updated_since"] = updated_since.isoformat()
            else:
                params["updated_since"] = str(updated_since)
        if status:
            params["status"] = status
        if kind:
            params["kind"] = kind  # Portline's contract names this filter "kind"
        if cursor:
            params["cursor"] = cursor
        body, headers = self.request("GET", "/api/jobs", params=params, want_headers=True)
        next_cursor = headers.get("x-next-cursor")
        if isinstance(body, list) and (next_cursor or headers.get("x-pagination") == "keyset"):
            # Portline supports keyset pagination: a page without a cursor is the complete last page.
            return {"items": body, "next_cursor": next_cursor}
        return body

    def get_job(self, job_ref: str) -> dict[str, Any]:
        return self.request("GET", f"/api/jobs/{job_ref}")

    def get_job_legs(self, job_ref: str) -> list[dict[str, Any]]:
        res = self.request("GET", f"/api/jobs/{job_ref}/legs")
        if isinstance(res, list):
            return res
        return res.get("items", res.get("legs", []))

    def get_job_events(self, job_ref: str) -> list[dict[str, Any]]:
        res = self.request("GET", f"/api/jobs/{job_ref}/events")
        if isinstance(res, list):
            return res
        return res.get("items", res.get("events", []))

    def post_event(self, event_payload: dict[str, Any], idempotency_key: str | None = None) -> dict[str, Any]:
        """Deliver an outbound event envelope to Portline's webhook receiver."""
        idem = idempotency_key or event_payload.get("event_id")
        return self.request(
            method="POST",
            path="/api/integrations/fortline/events",
            json_data=event_payload,
            idempotency_key=idem,
        )

    def post_pickup_request(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Send a container pickup request to Portline."""
        return self.request(
            method="POST",
            path="/api/pickup-requests",
            json_data=payload,
        )
