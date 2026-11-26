"""Integration tests for multi-component flows: import -> exceptions -> approval -> audit."""

from __future__ import annotations

from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


def test_full_operational_cycle(client):
    # Step 1: Seed base shipments
    seed = client.post("/api/v1/demo/seed")
    assert seed.status_code == 200

    # Step 2: Run exception detection scan
    scan = client.post("/api/v1/exceptions/scan")
    assert scan.status_code == 200
    assert scan.json()["open_findings"] > 0

    # Step 3: Run AI investigation
    inv = client.post(
        "/api/v1/investigate",
        json={"question": "Why were shipments through Mundra delayed this week?"},
    )
    assert inv.status_code == 200
    inv_data = inv.json()
    assert len(inv_data["claims"]) > 0

    # Step 4: Propose action draft
    proposal = client.post(f"/api/v1/investigations/{inv_data['id']}/propose-action")
    assert proposal.status_code == 200
    action = proposal.json()
    assert action["status"] == "pending"

    # Step 5: Human approval (simulated send)
    approve = client.post(
        f"/api/v1/actions/{action['id']}/approve",
        json={
            "draft_subject": "Delay Notification: Mundra",
            "draft_body": "Carrier notice regarding delayed arrivals.",
            "idempotency_key": f"idem-{action['id']}",
        },
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "executed"

    # Step 6: Verify audit trail
    audit = client.get("/api/v1/audit")
    assert audit.status_code == 200
    entries = audit.json()
    assert any(e.get("action_type") in {"approve", "investigate", "scan", "action_approved"} or e.get("entity_id") == action["id"] for e in entries)
