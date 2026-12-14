"""Durable Portline pagination and restart-resume coverage."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_engine, get_session_factory, reset_engine
from app.models.entities import Base, IntegrationCursor, PortlineJob
from app.services.portline_outbox import poll_repair_portline_jobs


@pytest.fixture
def poll_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{(tmp_path / 'poll.db').as_posix()}")
    get_settings.cache_clear()
    reset_engine()
    Base.metadata.create_all(get_engine())
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()
        reset_engine()
        get_settings.cache_clear()


def _job(index: int) -> dict:
    return {
        "job_ref": f"JOB-2026-{index:06d}", "customer_name": "Customer", "type": "Export",
        "origin": "Nashik", "destination": "JNPT", "port": "JNPT", "container_no": f"CONT{index:07d}",
        "cargo": "Cargo", "eta": "2026-12-20T10:00:00Z", "created_at": datetime.now(UTC).isoformat(),
    }


class PagedClient:
    def __init__(self):
        self.calls = []
        self.pages = [[_job(i) for i in range(500)], [_job(500)]]

    def get_jobs(self, updated_since=None, limit=50, cursor=None):
        self.calls.append((updated_since, limit, cursor))
        page = self.pages[1] if cursor == "page-2" else self.pages[0]
        return {"items": page, "next_cursor": "page-2"} if cursor is None else {"items": page}

    def get_job_events(self, _job_ref):
        return []


def test_poll_paginates_501_jobs_and_persists_cursor(poll_db):
    client = PagedClient()
    result = poll_repair_portline_jobs(poll_db, client=client)
    assert result["jobs_inspected"] == 501
    assert len(client.calls) == 2
    assert client.calls[1][2] == "page-2"
    assert poll_db.scalar(select(IntegrationCursor).where(IntegrationCursor.name == "portline_jobs")).next_cursor is None
    assert poll_db.scalar(select(PortlineJob.id).where(PortlineJob.job_ref == "JOB-2026-000500")) is not None


def test_duplicate_page_is_idempotent(poll_db):
    client = PagedClient()
    first = poll_repair_portline_jobs(poll_db, client=client)
    second = poll_repair_portline_jobs(poll_db, client=client)
    assert first["jobs_created"] == 501
    assert second["jobs_created"] == 0
