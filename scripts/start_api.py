"""Render/production API entrypoint: migrate with bounded retries, then serve on PORT."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
logger = logging.getLogger("fortline.start_api")


def migrate_with_retry(timeout_seconds: int = 60, retry_seconds: float = 2.0) -> None:
    deadline = time.monotonic() + timeout_seconds
    last_error: BaseException | None = None
    while time.monotonic() < deadline:
        try:
            subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True)
            logger.info("Database migrations completed")
            return
        except (OSError, subprocess.CalledProcessError) as exc:
            last_error = exc
            remaining = max(0, int(deadline - time.monotonic()))
            logger.warning("Database migration attempt failed; retrying for up to %ss: %s", remaining, exc)
            time.sleep(min(retry_seconds, max(0.1, deadline - time.monotonic())))
    logger.error("Database migrations failed after %ss", timeout_seconds, exc_info=last_error)
    raise RuntimeError("Database migrations did not complete within the startup retry window") from last_error


if __name__ == "__main__":
    migrate_with_retry()
    port = os.environ.get("PORT", "8000")
    logger.info("Starting Fortline API on 0.0.0.0:%s", port)
    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", port])
