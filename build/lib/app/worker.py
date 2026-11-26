"""Phase 3 database-backed worker entrypoint."""

import os
import time
import uuid

from app.db.session import get_session_factory
from app.services.document_jobs import claim_next_job, execute_job


def run_once(worker_id: str | None = None) -> bool:
    worker_id = worker_id or f"worker-{uuid.uuid4()}"
    factory = get_session_factory()
    session = factory()
    try:
        job_id = claim_next_job(session, worker_id)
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
    while True:
        if not run_once(worker_id):
            time.sleep(1.0)


if __name__ == "__main__":
    main()
