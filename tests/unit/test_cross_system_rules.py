from datetime import UTC, datetime, timedelta

from app.rules.cross_system import CrossSystemView, evaluate_cross_system


NOW = datetime(2026, 11, 29, 12, tzinfo=UTC)


def test_cutoff_risk_boundary_is_strict():
    cutoff = NOW + timedelta(hours=8)
    exact = CrossSystemView("s", "JOB-2026-000001", NOW, gate_cutoff_at=cutoff, road_eta_at_port=NOW + timedelta(hours=4))
    above = CrossSystemView("s", "JOB-2026-000001", NOW, gate_cutoff_at=cutoff, road_eta_at_port=NOW + timedelta(hours=4, seconds=1))
    assert not evaluate_cross_system(exact, {"cutoff_buffer_hours": 4})
    assert {row["rule_code"] for row in evaluate_cross_system(above, {"cutoff_buffer_hours": 4})} == {"cutoff_risk"}


def test_all_cross_system_rules_include_both_systems_and_job_ref():
    view = CrossSystemView(
        "s", "JOB-2026-000002", NOW,
        gate_cutoff_at=NOW + timedelta(hours=8), road_eta_at_port=NOW + timedelta(hours=5),
        vessel_etd=NOW + timedelta(hours=2), road_delayed=True,
        free_days_end=NOW + timedelta(days=1), pickup_assigned=False, customs_hold=True, truck_status="assigned",
        lorry_weight_kg=12000, invoice_weight_kg=10000, packing_weight_kg=10000,
        booking_container_no="MSCU1111111", gated_container_no="MSCU2222222",
        planned_handoff_at=NOW - timedelta(hours=5), delivery_completed_at=NOW - timedelta(days=2),
    )
    findings = evaluate_cross_system(view, {})
    codes = {row["rule_code"] for row in findings}
    assert codes == {"cutoff_risk", "road_delay_vessel_impact", "free_days_pickup_gap", "hold_blocks_dispatch", "weight_mismatch_cross_doc", "container_mismatch", "handoff_stalled", "pod_missing"}
    for finding in findings:
        assert finding["evidence"]["job_ref"] == "JOB-2026-000002"
        assert finding["evidence"]["fortline"]
        assert finding["evidence"]["portline"]
        assert finding["evidence"]["suggested_action"]
