import hashlib
import hmac
import time

import pytest

from app.core.errors import AppError
from app.services.portline_client import PortlineClient
from app.services.portline_webhook import verify_hmac_signature

SECRET = "shared-secret"
BODY = b'{"event_id":"x"}'


def _v2(t, method, target, body=BODY):
    msg = f"v2.{t}.{method}.{target}.".encode() + body
    return hmac.new(SECRET.encode(), msg, hashlib.sha256).hexdigest()


def _v1(t, body=BODY):
    return hmac.new(SECRET.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()


def test_v2_binds_method_and_path():
    t = int(time.time())
    header = f"t={t},v1={_v1(t)},v2={_v2(t, 'POST', '/api/portline/events')}"
    verify_hmac_signature(BODY, header, SECRET, method="POST", target="/api/portline/events")
    with pytest.raises(AppError):
        verify_hmac_signature(BODY, header, SECRET, method="POST", target="/other")


def test_v1_only_accepted_until_v2_is_required(monkeypatch):
    t = int(time.time())
    header = f"t={t},v1={_v1(t)}"
    verify_hmac_signature(BODY, header, SECRET, method="POST", target="/api/portline/events")
    monkeypatch.setenv("HMAC_REQUIRE_V2", "true")
    with pytest.raises(AppError):
        verify_hmac_signature(BODY, header, SECRET, method="POST", target="/api/portline/events")


def test_client_sends_both_signatures_that_verify():
    client = PortlineClient(base_url="https://portline.example", api_key="k", secret=SECRET)
    headers = client._sign_request(BODY, method="POST", target="/api/pickup-requests")
    parts = dict(p.split("=", 1) for p in headers["X-Signature"].split(","))
    assert set(parts) == {"t", "v1", "v2"}
    verify_hmac_signature(BODY, headers["X-Signature"], SECRET, method="POST", target="/api/pickup-requests")
