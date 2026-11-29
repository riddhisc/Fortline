"""Journey projection across the Portline road leg and Fortline legs."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError
from app.models.entities import InboundEvent, PortlineJob, RoadLegSnapshot, Shipment


def get_job_journey(session: Session, job_ref: str) -> dict:
    job = session.scalar(select(PortlineJob).options(selectinload(PortlineJob.legs)).where(PortlineJob.job_ref == job_ref))
    if job is None:
        raise AppError("job_not_found", f"Job {job_ref} was not found in Fortline.", status=404)
    shipment = session.scalar(select(Shipment).where(Shipment.job_ref == job_ref))
    snapshot = session.get(RoadLegSnapshot, job_ref)
    last_event = session.scalar(select(func.max(InboundEvent.occurred_at)).where(InboundEvent.job_ref == job_ref))
    legs = []
    for leg in sorted(job.legs, key=lambda row: row.seq):
        legs.append({
            "seq": leg.seq, "mode": leg.mode, "from_node": leg.from_node, "to_node": leg.to_node,
            "status": leg.status, "source": leg.source_system, "planned_start": _iso(leg.planned_start),
            "planned_end": _iso(leg.planned_end), "actual_start": _iso(leg.actual_start),
            "actual_end": _iso(leg.actual_end), "last_event_time": _iso(last_event), "details": leg.details or {},
        })
    ocean = None
    if shipment:
        ocean = {
            "mode": "ocean", "source": "fortline", "status": shipment.status,
            "from_node": shipment.pol or shipment.origin_port, "to_node": shipment.pod or shipment.destination_port,
            "booking_no": shipment.booking_no, "container_no": shipment.container_no,
            "planned_start": _iso(shipment.etd), "planned_end": _iso(shipment.eta or shipment.expected_arrival_date),
            "gate_cutoff_at": _iso(shipment.gate_cutoff_at), "free_days_end": _iso(shipment.free_days_end),
        }
    return {
        "job_ref": job_ref, "status": job.status, "legs": legs, "ocean": ocean,
        "road_leg_snapshot": None if snapshot is None else {
            "truck_reg_no": snapshot.truck_reg_no, "driver_name": snapshot.driver_name,
            "eta_port": _iso(snapshot.eta_port), "eta_consignee": _iso(snapshot.eta_consignee),
            "status": snapshot.status, "last_event_type": snapshot.last_event_type,
            "last_event_time": _iso(snapshot.last_event_time),
        },
        "last_event_time": _iso(last_event),
    }


def _iso(value):
    return value.isoformat() if value is not None else None
