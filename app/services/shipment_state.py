"""Allowed manual shipment status transitions."""

from app.core.errors import AppError

# Progress order. Exceptional states share the rank of the stage they interrupt.
RANK = {
    "draft": 0, "booked": 1, "in_transit": 2, "delayed": 2, "arrived": 3,
    "customs_hold": 3, "customs_cleared": 4, "delivered": 5,
}
TERMINAL = {"delivered", "cancelled"}


def check_transition(current: str, new: str) -> bool:
    """Return True if the status changes; raise AppError for an invalid change."""
    if new == current:
        return False
    if new not in RANK and new != "cancelled":
        raise AppError("invalid_status", f"Unknown shipment status '{new}'.", status=422)
    if current in TERMINAL:
        raise AppError("invalid_transition", f"A {current} shipment cannot change status.", status=409)
    if new != "cancelled" and RANK.get(new, 0) < RANK.get(current, 0):
        raise AppError("invalid_transition", f"Cannot move a shipment from {current} back to {new}.", status=409)
    return True
