"""Contract tests: Request/response schema and OpenAPI contract validation."""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_health_contract(client):
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, dict)
    assert "status" in data
    assert data["status"] == "ok"


def test_ready_contract(client):
    res = client.get("/ready")
    assert res.status_code == 200
    data = res.json()
    assert data.get("status") == "ready"
    assert data.get("database") == "ok"


def test_auth_login_contract(client):
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@nexus.local", "password": "nexus-admin"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "access_token" in data
    assert data.get("token_type") == "bearer"


def test_dashboard_summary_contract(client):
    client.post("/api/v1/demo/seed")
    res = client.get("/api/v1/dashboard/summary")
    assert res.status_code == 200
    data = res.json()
    assert "kpis" in data
    kpis = data["kpis"]
    for field in ["open_exceptions", "high_severity", "shipments", "sync_failures"]:
        assert field in kpis


def test_exception_list_contract(client):
    client.post("/api/v1/demo/seed")
    client.post("/api/v1/exceptions/scan")
    res = client.get("/api/v1/exceptions")
    assert res.status_code == 200
    items = res.json()
    assert isinstance(items, list)
    if items:
        item = items[0]
        assert "id" in item
        assert "rule_code" in item
        assert "severity" in item
        assert "status" in item
        assert "version" in item


def test_investigation_contract(client):
    client.post("/api/v1/demo/seed")
    res = client.post(
        "/api/v1/investigate",
        json={"question": "What needs attention today?"},
    )
    assert res.status_code == 200
    data = res.json()
    assert "id" in data
    assert "question" in data
    assert "claims" in data
    assert isinstance(data["claims"], list)
