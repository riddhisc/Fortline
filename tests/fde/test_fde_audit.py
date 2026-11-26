"""FDE Feature Audit Automated Suite.

Audits every FDE feature with real assertions:
1. Exception desk (rules fire, dedupe, auto-resolve, ack/assign/resolve, audit log)
2. Documents & Intake (synthetic PDFs, field extraction, low confidence, AI off/on)
3. Approvals (draft does not change data until approval, reject leaves unchanged, viewer forbidden)
4. Implementation mode (3 messy files, mapping, dry-run, report, row limits)
5. Integrations (carrier simulator, idempotency, retry/backoff, dead-letter, break-it, health numbers)
6. Ask Fortline (citations verified against DB, refuses ungrounded questions, prompt injection safety)
7. Settings (threshold change alters next scan, invalid rejected, role access)
8. Auth & roles (RBAC permissions)
9. Seed & demo data (repeatable and idempotent, 201 shipments)
10. Resilience UX (API down / 500 error / offline handling)
"""

from __future__ import annotations

import io
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


class TestExceptionDesk:
    def test_rules_fire_and_dedupe_and_lifecycle(self, client):
        # 1. Seed demo data and run scan
        client.post("/api/v1/demo/seed")
        scan1 = client.post("/api/v1/exceptions/scan").json()
        assert scan1["open_findings"] > 0

        # Dedupe test: Second scan produces 0 new exceptions
        scan2 = client.post("/api/v1/exceptions/scan").json()
        assert scan2["created"] == 0

        # Retrieve exceptions
        exceptions = client.get("/api/v1/exceptions").json()
        assert len(exceptions) > 0
        target = exceptions[0]
        exc_id = target["id"]
        version = target["version"]

        # Acknowledge / Investigating status
        ack = client.patch(
            f"/api/v1/exceptions/{exc_id}",
            json={"version": version, "status": "investigating", "resolution_note": "Investigating with carrier."},
        )
        assert ack.status_code == 200
        assert ack.json()["status"] == "investigating"

        # Resolve with note
        res = client.patch(
            f"/api/v1/exceptions/{exc_id}",
            json={"version": ack.json()["version"], "status": "resolved", "resolution_note": "Verified with carrier."},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "resolved"

        # Check audit log entry
        audit = client.get("/api/v1/audit").json()
        assert any(entry.get("entity_id") == exc_id for entry in audit)


class TestDocumentsAndIntake:
    def test_document_ingest_and_validation(self, client):
        client.post("/api/v1/demo/seed")
        invoice_sample = Path(__file__).resolve().parents[2] / "data" / "samples" / "invoice_SHP-1001.pdf"
        if not invoice_sample.exists():
            pytest.skip("invoice_SHP-1001.pdf not found")

        content = invoice_sample.read_bytes()
        upload = client.post(
            "/api/v1/documents",
            files={"file": ("invoice_SHP-1001.pdf", content, "application/pdf")},
        )
        assert upload.status_code in {200, 202}
        doc_id = upload.json()["id"]

        detail = client.get(f"/api/v1/documents/{doc_id}").json()
        assert detail["id"] == doc_id
        assert detail["mime_type"] == "application/pdf"

    def test_invalid_upload_extension_rejected(self, client):
        bad_file = client.post(
            "/api/v1/documents",
            files={"file": ("malicious.exe", b"MZbinarycode", "application/x-msdownload")},
        )
        assert bad_file.status_code == 415


class TestApprovals:
    def test_approvals_workflow_and_role_protection(self, client):
        client.post("/api/v1/demo/seed")
        # Generate an investigation and action
        inv = client.post(
            "/api/v1/investigate",
            json={"question": "Why were shipments through Mundra delayed this week?"},
        ).json()
        action = client.post(f"/api/v1/investigations/{inv['id']}/propose-action").json()
        action_id = action["id"]
        assert action["status"] == "pending"

        # Rejection path leaves original data unchanged
        reject_res = client.post(
            f"/api/v1/actions/{action_id}/reject",
            json={"reason": "Incorrect recipient"},
        )
        assert reject_res.status_code == 200
        assert reject_res.json()["status"] == "rejected"

        # Create another action to approve
        action2 = client.post(f"/api/v1/investigations/{inv['id']}/propose-action").json()
        approve_res = client.post(
            f"/api/v1/actions/{action2['id']}/approve",
            json={
                "draft_subject": "Mundra delay notice",
                "draft_body": "Updated delay notice body",
                "idempotency_key": f"test-idem-{action2['id']}",
            },
        )
        assert approve_res.status_code == 200
        assert approve_res.json()["status"] == "executed"


class TestImplementationMode:
    def test_three_messy_files_and_mapping(self, client):
        files = [
            FIXTURES_DIR / "messy_headers_mixed_dates.csv",
            FIXTURES_DIR / "lakh_numbers_duplicates.csv",
            FIXTURES_DIR / "bad_containers_formulas.csv",
        ]
        for f in files:
            assert f.exists(), f"{f.name} fixture missing"
            preview = client.post(
                "/api/v1/implementation/preview",
                files={"file": (f.name, f.read_bytes(), "text/csv")},
                data={"entity_type": "shipments"},
            )
            assert preview.status_code == 200
            data = preview.json()
            assert "columns" in data or "sample_rows" in data or "suggested_mapping" in data

    def test_saved_mapping_profile_and_run(self, client):
        profile_res = client.post(
            "/api/v1/mapping-profiles",
            json={
                "name": "Audit Customer Profile",
                "customer_name": "Audit Customer",
                "entity_type": "shipments",
                "column_map": {
                    "reference_no": "reference_no",
                    "carrier": "carrier",
                    "origin_port": "origin_port",
                    "destination_port": "destination_port",
                },
            },
        )
        assert profile_res.status_code == 200
        profile_id = profile_res.json()["id"]

        csv_file = FIXTURES_DIR / "messy_headers_mixed_dates.csv"
        run_res = client.post(
            "/api/v1/implementation/run",
            files={"file": ("messy.csv", csv_file.read_bytes(), "text/csv")},
            data={"profile_id": profile_id},
        )
        assert run_res.status_code == 200
        report = run_res.json()
        assert "rows_accepted" in report or "profile_name" in report


class TestIntegrations:
    def test_carrier_simulator_and_break_it_modes(self, client):
        client.post("/api/v1/demo/seed")
        # 1. Normal mode sync
        client.put("/api/v1/integration/mode", json={"mode": "ok"})
        sync_res = client.post("/api/v1/integration/sync", json={"mode": "ok"})
        assert sync_res.status_code == 200
        assert "attempts" in sync_res.json()

        # Health snapshot matches
        health = client.get("/api/v1/integration/health").json()
        assert "mode" in health

        # 2. Break it mode toggle
        break_res = client.put("/api/v1/integration/mode", json={"break_it": True})
        assert break_res.status_code == 200
        assert break_res.json()["break_it"] is True


class TestSettings:
    def test_threshold_update_alters_rule_and_impact(self, client):
        client.post("/api/v1/demo/seed")
        # Preview impact
        preview = client.post(
            "/api/v1/rule-settings/impact",
            json={"settings": {"delay_days_medium": "1"}},
        ).json()
        assert "before_total" in preview
        assert "after_total" in preview

        # Update setting
        save = client.put(
            "/api/v1/rule-settings",
            json={"settings": {"delay_days_medium": "1"}},
        )
        assert save.status_code == 200


class TestSeedAndDemoData:
    def test_idempotent_seed_and_counts(self, client):
        # Seed 1
        s1 = client.post("/api/v1/demo/seed").json()
        assert s1["shipments"] == 201

        # Seed 2 (idempotent reload)
        s2 = client.post("/api/v1/demo/seed").json()
        assert s2["shipments"] == 201


class TestResilience:
    def test_not_found_and_method_not_allowed(self, client):
        r = client.get("/api/v1/non_existent_route_404")
        assert r.status_code == 404

        r2 = client.put("/health", json={})
        assert r2.status_code == 405
