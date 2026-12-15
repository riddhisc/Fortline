"""Durable Portline pagination and restart-resume coverage."""

import os
from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.db.session import get_engine, get_session_factory, reset_engine
from app.models.entities import Base, IntegrationCursor, PortlineJob
from app.services.portline_outbox import poll_repair_portline_jobs


@pytest.fixture
def poll_db(tmp_path, monkeypatch):
    # Set POLL_TEST_DATABASE_URL to a DISPOSABLE PostgreSQL database to run these against PostgreSQL.
    pg_url = os.environ.get("POLL_TEST_DATABASE_URL", "")
    monkeypatch.setenv("DATABASE_URL", pg_url or f"sqlite:///{(tmp_path / 'poll.db').as_posix()}")
    get_settings.cache_clear()
    reset_engine()
    if pg_url:
        Base.metadata.drop_all(get_engine())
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


# ---- resume, outage, invalid-cursor, truncation and lease behaviour -------------------------

from datetime import timedelta  # noqa: E402

from app.core.errors import AppError  # noqa: E402
from app.services.portline_client import CircuitBreakerOpenError  # noqa: E402


def _utc(value):
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _cursor(session):
    session.expire_all()
    return session.scalar(select(IntegrationCursor).where(IntegrationCursor.name == "portline_jobs"))


class FailOnPage2:
    def __init__(self, exc):
        self.exc, self.calls = exc, []

    def get_jobs(self, updated_since=None, limit=50, cursor=None):
        self.calls.append((updated_since, cursor))
        if cursor:
            raise self.exc
        return {"items": [_job(i) for i in range(3)], "next_cursor": "page-2"}

    def get_job_events(self, _ref):
        return []


def test_outage_keeps_durable_cursor_and_resume_uses_original_since(poll_db):
    since = datetime(2026, 1, 1, tzinfo=UTC)
    with pytest.raises(AppError):
        poll_repair_portline_jobs(poll_db, client=FailOnPage2(AppError("portline_request_failed", "down", 502, {})), updated_since=since)
    row = _cursor(poll_db)
    assert row.next_cursor == "page-2" and row.query_since is not None and row.locked_until is None
    started_at = row.query_started_at
    saved_since = row.query_since

    class Resume(FailOnPage2):
        def get_jobs(self, updated_since=None, limit=50, cursor=None):
            self.calls.append((updated_since, cursor))
            return {"items": [_job(10)]}

    c = Resume(None)
    result = poll_repair_portline_jobs(poll_db, client=c)
    assert c.calls == [(saved_since, "page-2")]
    assert _utc(saved_since) == since
    assert result["jobs_inspected"] == 1
    done = _cursor(poll_db)
    assert done.next_cursor is None and done.query_since is None
    assert _utc(done.watermark) == _utc(started_at)  # watermark is the ORIGINAL query start, not the resumed run's


def test_circuit_open_keeps_cursor(poll_db):
    with pytest.raises(CircuitBreakerOpenError):
        poll_repair_portline_jobs(poll_db, client=FailOnPage2(CircuitBreakerOpenError()))
    assert _cursor(poll_db).next_cursor == "page-2"


def test_invalid_cursor_rejection_restarts_query_once(poll_db):
    class Expired:
        def __init__(self):
            self.calls = []

        def get_jobs(self, updated_since=None, limit=50, cursor=None):
            self.calls.append(cursor)
            if cursor == "stale":
                raise AppError("portline_request_failed", "rejected 410", 502, {"upstream_status": 410})
            return {"items": [_job(1)]}

        def get_job_events(self, _ref):
            return []

    row = _cursor_seed(poll_db, "stale")
    c = Expired()
    assert poll_repair_portline_jobs(poll_db, client=c)["jobs_inspected"] == 1
    assert c.calls == ["stale", None]
    assert _cursor(poll_db).next_cursor is None
    assert row is not None


def _cursor_seed(session, cursor):
    now = datetime.now(UTC)
    row = IntegrationCursor(name="portline_jobs", next_cursor=cursor, query_started_at=now, query_since=None, updated_at=now)
    session.add(row)
    session.commit()
    return row


def test_page_failure_midway_does_not_advance_watermark(poll_db):
    with pytest.raises(AppError):
        poll_repair_portline_jobs(poll_db, client=FailOnPage2(AppError("portline_request_failed", "down", 502, {})))
    assert _cursor(poll_db).watermark is None


def test_full_page_without_cursor_is_flagged_truncated_and_keeps_watermark(poll_db):
    class Bare:
        def get_jobs(self, **_k):
            return [_job(i) for i in range(500)]

        def get_job_events(self, _ref):
            return []

    result = poll_repair_portline_jobs(poll_db, client=Bare())
    assert result["truncated"] is True
    assert _cursor(poll_db).watermark is None


def test_short_list_advances_watermark(poll_db):
    class Short:
        def get_jobs(self, **_k):
            return [_job(1)]

        def get_job_events(self, _ref):
            return []

    poll_repair_portline_jobs(poll_db, client=Short())
    assert _cursor(poll_db).watermark is not None


def test_active_lease_skips_concurrent_poll_and_stale_lease_is_taken_over(poll_db):
    now = datetime.now(UTC)
    poll_db.add(IntegrationCursor(name="portline_jobs", locked_until=now + timedelta(minutes=5), updated_at=now))
    poll_db.commit()
    assert poll_repair_portline_jobs(poll_db, client=PagedClient())["skipped"] == "poll_in_progress"
    row = _cursor(poll_db)
    row.locked_until = now - timedelta(minutes=1)
    poll_db.commit()
    assert poll_repair_portline_jobs(poll_db, client=PagedClient())["jobs_inspected"] == 501
    assert _cursor(poll_db).locked_until is None


def test_cursor_survives_new_session_and_engine(poll_db):
    with pytest.raises(AppError):
        poll_repair_portline_jobs(poll_db, client=FailOnPage2(AppError("x", "down", 502, {})))
    poll_db.close()
    reset_engine()  # simulates an application restart
    fresh = get_session_factory()()
    try:
        assert _cursor(fresh).next_cursor == "page-2"
    finally:
        fresh.close()
