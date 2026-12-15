"""Tie object-store side effects to the database transaction outcome."""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy import event
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)


def _safe(fn: Callable[[], None]) -> None:
    try:
        fn()
    except Exception:  # best effort; a leaked object is logged for the operator sweep
        log.exception("storage side effect failed")


def _register(session: Session, fn: Callable[[], None], on: str) -> None:
    """Fire ``fn`` at most once, on the first transaction end of kind ``on`` after registration.

    A transaction end of the other kind cancels it, so the registration is scoped to the
    transaction that was open when the side effect happened.
    """
    state = {"done": False}

    def _fire(_s, *_a):
        if not state["done"]:
            state["done"] = True
            _safe(fn)

    def _cancel(_s, *_a):
        state["done"] = True

    event.listen(session, "after_commit" if on == "commit" else "after_rollback", _fire)
    event.listen(session, "after_rollback" if on == "commit" else "after_commit", _cancel)


def on_rollback(session: Session, fn: Callable[[], None]) -> None:
    """Run ``fn`` if the surrounding transaction rolls back (e.g. delete an uploaded object)."""
    _register(session, fn, "rollback")


def after_commit(session: Session, fn: Callable[[], None]) -> None:
    """Run ``fn`` only once the transaction committed (e.g. delete an object after its row is gone)."""
    _register(session, fn, "commit")
