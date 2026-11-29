"""Admin/test-only requests for exercising the Fortline webhook boundary."""

import argparse
import hashlib
import hmac
import json
import os
import time
import uuid

import httpx


def send(case: str, base_url: str) -> None:
    secret = os.environ.get("PORTLINE_TO_FORTLINE_SECRET", "")
    api_key = os.environ.get("PORTLINE_INBOUND_API_KEY", "")
    if not secret or not api_key:
        raise SystemExit("Set PORTLINE_TO_FORTLINE_SECRET and PORTLINE_INBOUND_API_KEY first.")
    event_id = str(uuid.uuid4())
    payload = {"schema_version": "1", "event_id": event_id, "job_ref": "JOB-2026-999999", "event_type": "job.created", "occurred_at": "2026-11-29T12:00:00Z", "source": "portline", "data": {"job_ref": "JOB-2026-999999"}}
    raw = json.dumps(payload, separators=(",", ":")).encode()
    timestamp = int(time.time())
    if case == "malformed-json":
        raw = b"{not-json"
    if case == "unknown-schema":
        payload["schema_version"] = "999"
        raw = json.dumps(payload, separators=(",", ":")).encode()
    if case == "missing-field":
        payload.pop("job_ref")
        raw = json.dumps(payload, separators=(",", ":")).encode()
    signature = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw, hashlib.sha256).hexdigest()
    headers = {"X-Api-Key": api_key, "X-Signature": f"t={timestamp},v1={signature}", "Idempotency-Key": event_id}
    if case == "wrong-key":
        headers["X-Api-Key"] = "wrong"
    if case == "expired":
        headers["X-Signature"] = f"t={timestamp - 601},v1={signature}"
    response = httpx.post(f"{base_url.rstrip('/')}/api/integrations/portline/events", content=raw, headers=headers, timeout=10)
    print(json.dumps({"case": case, "status": response.status_code, "body": response.json() if response.headers.get("content-type", "").startswith("application/json") else response.text}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("case", choices=["wrong-key", "expired", "malformed-json", "missing-field", "unknown-schema"])
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()
    send(args.case, args.base_url)
