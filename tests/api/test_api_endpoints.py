"""API endpoint tests against a real test database (auth, roles, CRUD, error handling)."""

from __future__ import annotations

import pytest


def test_public_health_and_ready(client):
    res_health = client.get("/health")
    assert res_health.status_code == 200
    assert res_health.json()["status"] == "ok"
    assert res_health.json()["document_worker"]["status"] in {"unknown", "running", "stale"}

    res_ready = client.get("/ready")
    assert res_ready.status_code == 200
    assert res_ready.json()["status"] == "ready"
    assert res_ready.json()["database"] == "ok"
    assert "document_worker" in res_ready.json()


def test_auth_login_success_and_invalid(client):
    good = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@nexus.local", "password": "nexus-admin"},
    )
    assert good.status_code == 200
    assert "access_token" in good.json()

    bad = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@nexus.local", "password": "wrong-password"},
    )
    assert bad.status_code == 401


def test_seed_and_dashboard_summary(client):
    seed_res = client.post("/api/v1/demo/seed")
    assert seed_res.status_code == 200
    data = seed_res.json()
    assert data["shipments"] == 201

    summary = client.get("/api/v1/dashboard/summary")
    assert summary.status_code == 200
    d = summary.json()
    assert "kpis" in d
    assert d["kpis"]["shipments"] == 201


def test_exceptions_scan_and_list(client):
    client.post("/api/v1/demo/seed")
    scan = client.post("/api/v1/exceptions/scan")
    assert scan.status_code == 200

    exceptions = client.get("/api/v1/exceptions")
    assert exceptions.status_code == 200
    rows = exceptions.json()
    assert len(rows) > 0
    assert "rule_code" in rows[0]
    assert "severity" in rows[0]


def test_exception_patch_optimistic_locking(client):
    client.post("/api/v1/demo/seed")
    client.post("/api/v1/exceptions/scan")
    ex_list = client.get("/api/v1/exceptions").json()
    first_id = ex_list[0]["id"]
    version = ex_list[0]["version"]

    # Valid patch
    patch_res = client.patch(
        f"/api/v1/exceptions/{first_id}",
        json={"version": version, "status": "investigating", "resolution_note": "Investigating"},
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["status"] == "investigating"

    # Stale version patch -> 409 conflict
    conflict_res = client.patch(
        f"/api/v1/exceptions/{first_id}",
        json={"version": version, "status": "resolved"},
    )
    assert conflict_res.status_code == 409


def test_investigate_and_propose_action(client):
    client.post("/api/v1/demo/seed")
    inv = client.post(
        "/api/v1/investigate",
        json={"question": "Why were shipments through Mundra delayed this week?"},
    )
    assert inv.status_code == 200
    inv_data = inv.json()
    assert "claims" in inv_data
    inv_id = inv_data["id"]

    prop = client.post(f"/api/v1/investigations/{inv_id}/propose-action")
    assert prop.status_code == 200
    action = prop.json()
    assert action["status"] == "pending"
    assert "draft_body" in action


def test_rule_settings_and_impact_preview(client):
    settings_res = client.get("/api/v1/rule-settings")
    assert settings_res.status_code == 200

    impact = client.post(
        "/api/v1/rule-settings/impact",
        json={"settings": {"delay_days_medium": "3"}},
    )
    assert impact.status_code == 200
    preview = impact.json()
    assert "before_total" in preview
    assert "after_total" in preview
