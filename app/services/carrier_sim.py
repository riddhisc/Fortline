"""In-process carrier tracking simulator. The HTTP route and the sync client share it."""

import random
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException

_attempts: dict[str, int] = {}
_break_mode: str = "flaky"


def reset_sim() -> None:
    _attempts.clear()


def get_break_mode() -> str:
    return _break_mode


def set_break_mode(mode: str) -> str:
    global _break_mode
    allowed = {"flaky", "ok", "error", "timeout", "fail_twice"}
    if mode not in allowed:
        raise ValueError(f"mode must be one of {sorted(allowed)}")
    _break_mode = mode
    return _break_mode


def tracking_payload(reference: str) -> dict:
    now = datetime.now(UTC)
    return {
        "reference": reference,
        "events": [
            {
                "event_type": "departed",
                "location": "Origin terminal",
                "event_time": (now - timedelta(days=6)).isoformat(),
            },
            {
                "event_type": "in_transit",
                "location": "At sea",
                "event_time": (now - timedelta(days=2)).isoformat(),
            },
        ],
    }


async def simulate_tracking(reference: str, mode: str | None = None) -> dict:
    """Raise HTTPException for carrier failures. Uses Break-it mode when mode is omitted."""
    mode = mode or _break_mode
    if mode == "ok":
        return tracking_payload(reference)
    if mode == "error":
        raise HTTPException(status_code=500, detail="carrier upstream error")
    if mode == "timeout":
        raise HTTPException(status_code=504, detail="carrier timeout")
    if mode == "fail_twice":
        _attempts[reference] = _attempts.get(reference, 0) + 1
        if _attempts[reference] <= 2:
            raise HTTPException(status_code=504, detail="carrier timeout")
        return tracking_payload(reference)
    roll = random.random()
    if roll < 0.25:
        raise HTTPException(status_code=504, detail="carrier timeout")
    if roll < 0.40:
        raise HTTPException(status_code=500, detail="carrier upstream error")
    return tracking_payload(reference)
