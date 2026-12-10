"""Phase 3 database-backed worker entrypoint."""

import asyncio
import logging
import os
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import text

from app.db.session import get_session_factory
from app.services.document_jobs import claim_next_job, execute_job

logger = logging.getLogger("fortline.document-worker")


def _heartbeat(session, status: str, message: str = "") -> None:
    session.execute(text("""
        INSERT INTO worker_heartbeats (worker_name, status, message, updated_at)
        VALUES (:name, :status, :message, :updated_at)
        ON CONFLICT (worker_name) DO UPDATE SET status = EXCLUDED.status,
        message = EXCLUDED.message, updated_at = EXCLUDED.updated_at
    """), {"name": "document", "status": status, "message": message, "updated_at": datetime.now(UTC)})
    session.commit()


def run_once(worker_id: str | None = None) -> bool:
    worker_id = worker_id or f"worker-{uuid.uuid4()}"
    factory = get_session_factory()
    session = factory()
    try:
        _heartbeat(session, "running")
        job_id = claim_next_job(session, worker_id)
    except Exception as exc:
        logger.exception("Document worker cannot start or claim a job: %s", exc)
        try:
            _heartbeat(session, "error", str(exc))
        except Exception:
            logger.exception("Document worker could not record its error heartbeat")
        raise
    finally:
        session.close()
    if job_id is None:
        return False
    session = factory()
    try:
        execute_job(session, job_id)
    finally:
        session.close()
    return True


def main() -> None:
    worker_id = os.environ.get("WORKER_ID", f"worker-{uuid.uuid4()}")
    logger.info("Starting standalone document worker id=%s", worker_id)
    while True:
        if not run_once(worker_id):
            time.sleep(1.0)


async def document_worker_loop(stop_event: asyncio.Event, worker_id: str | None = None) -> None:
    """Run the document worker inside the API process when Render has no worker service."""
    worker_id = worker_id or os.environ.get("WORKER_ID", f"api-document-worker-{uuid.uuid4()}")
    logger.info("Starting in-process document worker id=%s", worker_id)
    idle_delay = 1.0
    while not stop_event.is_set():
        # run_once does blocking DB/OCR work: keep it off the event loop so login and /health stay responsive.
        try:
            did_work = await asyncio.to_thread(run_once, worker_id)
        except Exception:
            logger.exception("Document worker iteration failed")
            did_work = False
        # Poll quickly while there is work; back off to 5s when idle (fewer DB writes on free hosting).
        idle_delay = 0.2 if did_work else min(5.0, idle_delay * 1.5)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=idle_delay)
        except TimeoutError:
            pass


if __name__ == "__main__":
    main()
