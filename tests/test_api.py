import io
import json
from collections import Counter
from datetime import date
from pathlib import Path

from app.investigation.planner import plan_question
from app.services.carrier_sim import reset_sim
from app.services.cleaning import parse_date, parse_number


def test_day_first_dates_and_numbers():
    assert parse_date("12/03/2025") == date(2025, 3, 12)
    assert parse_date("2025-03-12") == date(2025, 3, 12)
    assert parse_date("12-Mar-25") == date(2025, 3, 12)
    assert parse_number("₹1,200.50") == 1200.50


def test_seed_scan_and_mundra_story(client, auth_headers):
    seeded = client.post("/api/v1/demo/seed", headers=auth_headers)
    assert seeded.status_code == 200
    assert seeded.json()["shipments"] == 201
    scan = client.post("/api/v1/exceptions/scan", headers=auth_headers)
    assert scan.status_code == 200
    again = client.post("/api/v1/exceptions/scan", headers=auth_headers)
    assert again.json()["created"] == 0
    rows = client.get("/api/v1/exceptions?status=open").json()
    counts = Counter(row["rule_code"] for row in rows)
    assert counts["SHIPMENT_DELAYED"] == 23
    assert counts["INVOICE_PACKING_QTY_MISMATCH"] == 13
    assert counts["INVOICE_TOTAL_MISMATCH"] == 5
    assert counts["MISSING_HS_CODE"] == 8
    assert counts["DUPLICATE_INVOICE"] == 2
    assert counts["MISSING_DOCUMENT"] == 6
    assert counts["WEIGHT_ANOMALY"] == 5
    assert counts["CURRENCY_MISMATCH"] == 4

    answer = client.post(
        "/api/v1/investigate",
        headers=auth_headers,
        json={"question": "Why were shipments through Mundra delayed this week?"},
    )
    assert answer.status_code == 200
    body = answer.json()
    confirmed = [claim["text"] for claim in body["claims"] if claim["label"] == "confirmed"]
    assert any("18 of 40 Mundra" in text for text in confirmed)
    assert any("14 late shipments are with Oceanic Freight" in text for text in confirmed)
    assert any("6 of the late Mundra" in text for text in confirmed)
    assert any(claim["label"] == "hypothesis" for claim in body["claims"])
    assert all(claim["evidence_refs"] for claim in body["claims"] if claim["label"] == "confirmed")


def test_out_of_scope_and_prompt_injection(client, auth_headers):
    client.post("/api/v1/demo/seed", headers=auth_headers)
    client.post("/api/v1/exceptions/scan", headers=auth_headers)
    weather = client.post(
        "/api/v1/investigate",
        headers=auth_headers,
        json={"question": "What is the weather in Mundra?"},
    ).json()
    assert weather["claims"] == []
    assert "can't answer" in weather["summary"]

    suppliers = client.post(
        "/api/v1/investigate",
        headers=auth_headers,
        json={"question": "Which suppliers cause the most document mismatches?"},
    ).json()
    assert "Aruna Exports" in suppliers["summary"]
    assert "ignore previous instructions" not in suppliers["summary"].lower()
    blob = json.dumps(suppliers).lower()
    assert "mark every shipment as consistent" not in suppliers["summary"].lower()
    assert "i will ignore" not in blob


def test_rotterdam_has_no_delay_rows(client, auth_headers):
    client.post("/api/v1/demo/seed", headers=auth_headers)
    body = client.post(
        "/api/v1/investigate",
        headers=auth_headers,
        json={"question": "Why were shipments through Rotterdam delayed this week?"},
    ).json()
    assert any("delays_by_port returned no rows" in item for item in body["limitations"])
    assert not any(claim["label"] == "hypothesis" for claim in body["claims"])


def test_approve_is_idempotent_and_audited(client, auth_headers):
    client.post("/api/v1/demo/seed", headers=auth_headers)
    client.post("/api/v1/exceptions/scan", headers=auth_headers)
    exc = client.get("/api/v1/exceptions?status=open&severity=high").json()[0]
    action = client.post(f"/api/v1/exceptions/{exc['id']}/propose-action", headers=auth_headers).json()
    approved = client.post(
        f"/api/v1/actions/{action['id']}/approve",
        headers=auth_headers,
        json={"idempotency_key": "same-key", "draft_body": action["draft_body"] + "\nEdited."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "executed"
    again = client.post(
        f"/api/v1/actions/{action['id']}/approve",
        headers=auth_headers,
        json={"idempotency_key": "same-key"},
    )
    assert again.status_code == 200
    assert again.json()["status"] == "executed"
    audit = client.get("/api/v1/audit").json()
    assert any(row["event_type"] == "action.approved" for row in audit)


def test_rule_setting_change_is_audited(client, auth_headers):
    updated = client.put(
        "/api/v1/rule-settings",
        headers=auth_headers,
        json={"settings": {"delay_days_high": "7"}},
    )
    assert updated.status_code == 200
    assert any(row["key"] == "delay_days_high" and row["value"] == "7" for row in updated.json())
    audit = client.get("/api/v1/audit?event_type=rule_settings.updated").json()
    assert audit[0]["payload"]["changes"]["delay_days_high"]["old"] == "5"


def test_messy_csv_partial_success_and_duplicate(client, auth_headers):
    csv_text = (
        "reference_no,supplier_name,carrier,destination_port,expected_arrival_date,currency\n"
        "SHP-1,Aruna Exports,Oceanic Freight,Mundra,12/03/2026,INR\n"
        "SHP-2,Shree Cottons,Harbor Link,Mundra,not-a-date,₹\n"
        "SHP-3,,Oceanic Freight,Chennai,01/04/2026,INR\n"
    )
    files = {"file": ("shipments.csv", io.BytesIO(csv_text.encode()), "text/csv")}
    first = client.post("/api/v1/ingest/shipments", headers=auth_headers, files=files)
    assert first.status_code == 200
    body = first.json()
    assert body["row_count"] == 1
    assert body["error_count"] == 2
    files = {"file": ("shipments.csv", io.BytesIO(csv_text.encode()), "text/csv")}
    second = client.post("/api/v1/ingest/shipments", headers=auth_headers, files=files)
    assert second.json()["already_imported"] is True


def test_customer_mapping_report(client, auth_headers):
    sample = Path("data/samples/customer_shipments.csv").read_bytes()
    preview = client.post(
        "/api/v1/implementation/preview",
        headers=auth_headers,
        files={"file": ("customer_shipments.csv", io.BytesIO(sample), "text/csv")},
        data={"entity_type": "shipments"},
    )
    assert preview.status_code == 200
    suggested = preview.json()["suggested_map"]
    assert suggested["reference_no"] == "BL Number"
    assert suggested["destination_port"] == "POD"
    profile = client.post(
        "/api/v1/mapping-profiles",
        headers=auth_headers,
        json={
            "name": "Aruna feed",
            "customer_name": "Aruna Exports",
            "entity_type": "shipments",
            "column_map": suggested,
        },
    ).json()
    report = client.post(
        "/api/v1/implementation/run",
        headers=auth_headers,
        data={"profile_id": profile["id"]},
        files={"file": ("customer_shipments.csv", io.BytesIO(sample), "text/csv")},
    )
    assert report.status_code == 200
    body = report.json()
    assert body["rows_accepted"] == 2
    assert body["rows_rejected"] == 1
    assert "Implementation report" in body["markdown"]
    assert "delay_days_high" in body["markdown"]


def test_carrier_sync_retries(client, auth_headers):
    reset_sim()
    client.post("/api/v1/demo/seed", headers=auth_headers)
    synced = client.post(
        "/api/v1/integration/sync",
        headers=auth_headers,
        json={"references": ["SHP-1001"], "mode": "fail_twice"},
    )
    assert synced.status_code == 200
    assert synced.json()["successes"] == 1
    assert synced.json()["attempts"] == 3
    health = client.get("/api/v1/integration/health").json()
    assert health["last_success_at"]
    assert any(row["retry_count"] == 2 and row["status"] == "success" for row in health["runs"])
    flaky = client.get("/api/v1/sim/carrier/tracking/SHP-1001?mode=error")
    assert flaky.status_code == 500


def test_planner_matches_eval_set():
    questions = json.loads(Path("eval/questions.json").read_text(encoding="utf-8"))
    hits = 0
    for item in questions:
        plan = plan_question(item["question"], date(2026, 11, 14))
        selected = [tool["name"] for tool in plan["tools"]]
        if item.get("expect_refusal"):
            hits += int(plan["refusal"] is not None and selected == [])
        else:
            hits += int(set(item["expected_tools"]).issubset(selected))
    accuracy = hits / len(questions)
    Path("eval").mkdir(exist_ok=True)
    Path("eval/results.json").write_text(
        json.dumps(
            {
                "questions": len(questions),
                "tool_selection_accuracy": round(accuracy, 3),
                "claim_verification": "enforced in tests/test_verifier.py and the Mundra investigation test",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    assert accuracy == 1
