"""Deterministic rules that compare Fortline shipment data with Portline road data."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any


@dataclass
class CrossSystemView:
    shipment_id: Any
    job_ref: str
    now: datetime
    gate_cutoff_at: datetime | None = None
    road_eta_at_port: datetime | None = None
    vessel_etd: datetime | None = None
    road_delayed: bool = False
    free_days_end: datetime | None = None
    pickup_assigned: bool = False
    customs_hold: bool = False
    truck_status: str = ""
    lorry_weight_kg: float | None = None
    invoice_weight_kg: float | None = None
    packing_weight_kg: float | None = None
    booking_container_no: str = ""
    gated_container_no: str = ""
    planned_handoff_at: datetime | None = None
    handoff_event_at: datetime | None = None
    delivery_completed_at: datetime | None = None
    pod_uploaded_at: datetime | None = None


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def evaluate_cross_system(view: CrossSystemView, params: dict[str, float]) -> list[dict]:
    """Return rule findings; strict boundaries are intentional and documented."""
    findings: list[dict] = []
    now = _utc(view.now) or datetime.now(UTC)

    def add(code: str, action: str, evidence: dict) -> None:
        findings.append({"rule_code": code, "severity": RULE_SEVERITY[code], "evidence": {
            "job_ref": view.job_ref, "fortline": evidence.get("fortline", {}),
            "portline": evidence.get("portline", {}), "suggested_action": action,
        }})

    buffer_h = params.get("cutoff_buffer_hours", 4.0)
    if view.gate_cutoff_at and view.road_eta_at_port:
        cutoff = _utc(view.gate_cutoff_at); eta = _utc(view.road_eta_at_port)
        if eta and cutoff and eta > cutoff - __import__("datetime").timedelta(hours=buffer_h):
            add("cutoff_risk", "Escalate the road leg and confirm a recovery truck before gate cut-off.", {
                "fortline": {"gate_cutoff_at": cutoff.isoformat()}, "portline": {"road_eta_at_port": eta.isoformat()}})

    vessel_h = params.get("vessel_impact_hours", 12.0)
    if view.road_delayed and view.vessel_etd:
        etd = _utc(view.vessel_etd); hours = (etd - now).total_seconds() / 3600 if etd else 999999
        if 0 <= hours <= vessel_h:
            add("road_delay_vessel_impact", "Notify the carrier and vessel planner; prioritize the road handoff.", {
                "fortline": {"vessel_etd": etd.isoformat(), "hours_to_sailing": hours}, "portline": {"road_delayed": True}})

    free_days = params.get("free_days_warning_days", 2.0)
    if view.free_days_end and not view.pickup_assigned:
        end = _utc(view.free_days_end); days = (end - now).total_seconds() / 86400 if end else 999999
        if 0 <= days <= free_days:
            add("free_days_pickup_gap", "Request an available Portline truck and release the container for pickup.", {
                "fortline": {"free_days_end": end.isoformat(), "days_remaining": days}, "portline": {"pickup_assigned": False}})

    if view.customs_hold and view.truck_status.lower() in {"assigned", "en_route", "en-route", "in_transit", "in-transit"}:
        add("hold_blocks_dispatch", "Place the road dispatch on hold and confirm customs release before movement.", {
            "fortline": {"customs_hold": True}, "portline": {"truck_status": view.truck_status}})

    tolerance = params.get("weight_tolerance_pct", 5.0) / 100
    if view.lorry_weight_kg and view.lorry_weight_kg > 0:
        refs = [v for v in (view.invoice_weight_kg, view.packing_weight_kg) if v and v > 0]
        if refs and max(abs(view.lorry_weight_kg - ref) / ref for ref in refs) > tolerance:
            add("weight_mismatch_cross_doc", "Hold document approval and reconcile the lorry receipt against invoice and packing list.", {
                "fortline": {"invoice_weight_kg": view.invoice_weight_kg, "packing_weight_kg": view.packing_weight_kg}, "portline": {"lorry_weight_kg": view.lorry_weight_kg}})

    if view.booking_container_no and view.gated_container_no and view.booking_container_no != view.gated_container_no:
        add("container_mismatch", "Stop the handoff and verify the container and booking with the terminal.", {
            "fortline": {"booking_container_no": view.booking_container_no}, "portline": {"gated_container_no": view.gated_container_no}})

    handoff_h = params.get("handoff_grace_hours", 4.0)
    if view.planned_handoff_at and not view.handoff_event_at:
        planned = _utc(view.planned_handoff_at)
        if planned and now > planned + __import__("datetime").timedelta(hours=handoff_h):
            add("handoff_stalled", "Contact the road carrier and confirm the missing handoff event.", {
                "fortline": {"planned_handoff_at": planned.isoformat()}, "portline": {"handoff_event_received": False}})

    pod_days = params.get("pod_missing_days", 1.0)
    if view.delivery_completed_at and not view.pod_uploaded_at:
        completed = _utc(view.delivery_completed_at)
        if completed and now > completed + __import__("datetime").timedelta(days=pod_days):
            add("pod_missing", "Request the proof of delivery from the transporter and attach it to the shipment.", {
                "fortline": {"pod_required_after": completed.isoformat()}, "portline": {"delivery_completed_at": completed.isoformat(), "pod_uploaded": False}})
    return findings


RULE_SEVERITY = {
    "cutoff_risk": "high", "road_delay_vessel_impact": "high", "free_days_pickup_gap": "high",
    "hold_blocks_dispatch": "high", "weight_mismatch_cross_doc": "medium", "container_mismatch": "high",
    "handoff_stalled": "medium", "pod_missing": "low",
}
