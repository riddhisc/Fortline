"""Contract validation tests for pinned Portline contract and event schemas."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

CONTRACT_DIR = Path(__file__).resolve().parents[2] / "contracts" / "vendor" / "portline"
SCHEMAS_DIR = CONTRACT_DIR / "schemas" / "events"

EXPECTED_EVENTS = [
    # Outbound from Portline
    "job_created.json",
    "truck_assigned.json",
    "truck_departed_pickup.json",
    "container_gated_in_port.json",
    "road_leg_delayed.json",
    "truck_arrived_consignee.json",
    "delivery_completed.json",
    "pod_uploaded.json",
    "truck_compliance_issue.json",
    # Inbound from Fortline
    "shipment_customs_cleared.json",
    "container_released.json",
    "shipment_held.json",
    "vessel_departed.json",
    "cutoff_at_risk.json",
    "free_days_running_out.json",
    "exception_opened.json",
    "exception_resolved.json",
    "document_approved.json",
]


def test_portline_openapi_contract_structure():
    openapi_file = CONTRACT_DIR / "openapi.json"
    assert openapi_file.exists(), f"Missing {openapi_file}"
    spec = json.loads(openapi_file.read_text(encoding="utf-8-sig"))
    assert "paths" in spec
    paths = spec["paths"]
    assert "/api/contract-version" in paths
    assert "/api/jobs" in paths
    assert "/api/jobs/{job_ref}" in paths
    assert "/api/jobs/{job_ref}/legs" in paths
    assert "/api/integrations/fortline/events" in paths


def test_all_18_event_schemas_exist_and_are_valid_json():
    envelope_file = SCHEMAS_DIR / "envelope.json"
    assert envelope_file.exists(), "Missing envelope.json"
    envelope = json.loads(envelope_file.read_text(encoding="utf-8-sig"))
    assert "required" in envelope
    assert "event_id" in envelope["required"]
    assert "job_ref" in envelope["required"]

    for filename in EXPECTED_EVENTS:
        schema_file = SCHEMAS_DIR / filename
        assert schema_file.exists(), f"Missing event schema {filename}"
        schema = json.loads(schema_file.read_text(encoding="utf-8-sig"))
        assert "type" in schema
