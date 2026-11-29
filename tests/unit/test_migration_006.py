"""Regression coverage for the Portline/document worker table separation."""

from sqlalchemy import inspect

from app.db.session import get_engine


def test_portline_jobs_is_separate_from_document_jobs(client):
    tables = set(inspect(get_engine()).get_table_names())
    assert "portline_jobs" in tables
    assert "document_jobs" in tables
    assert "jobs" not in tables
