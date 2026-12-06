"""Test migration 005_portline_integration: schema verification, CRUD, and constraints."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import inspect, select

from app.db.session import get_engine, get_session_factory
from app.models.entities import (
    InboundEvent,
    Leg,
    OutboxEvent,
    PortlineJob,
    RoadLegSnapshot,
)


def test_schema_has_portline_tables_and_columns():
    engine = get_engine()
    PortlineJob.metadata.create_all(engine)
    inspector = inspect(engine)
    tables = inspector.get_table_names()

    assert "portline_jobs" in tables
    assert "document_jobs" in tables
    assert "legs" in tables
    assert "road_leg_snapshot" in tables
    assert "outbox_events" in tables
    assert "inbound_events" in tables

    shipment_cols = {c["name"] for c in inspector.get_columns("shipments")}
    for ocean_col in ["job_ref", "booking_no", "pol", "pod", "etd", "gate_cutoff_at", "doc_cutoff_at", "container_no", "seal_no", "free_days_end"]:
        assert ocean_col in shipment_cols, f"Missing ocean column: {ocean_col}"


def test_portline_entities_crud(client):
    session = get_session_factory()()
    try:
        now = datetime.now(UTC)
        job_ref = f"JOB-2026-{uuid.uuid4().hex[:6]}"

        # 1. Create PortlineJob
        job = PortlineJob(
            job_ref=job_ref,
            customer_id="CUST-001",
            kind="export",
            status="in_progress",
        )
        session.add(job)
        session.flush()

        # 2. Add Legs
        leg1 = Leg(
            job_id=job.id,
            seq=1,
            mode="road",
            from_node="Factory-Pune",
            to_node="Port-NhavaSheva",
            status="completed",
            source_system="portline",
            details={"truck": "MH-12-AB-1234"},
        )
        leg2 = Leg(
            job_id=job.id,
            seq=2,
            mode="ocean",
            from_node="Port-NhavaSheva",
            to_node="Port-Rotterdam",
            status="pending",
            source_system="fortline",
            details={"vessel": "Ocean Voyager"},
        )
        session.add_all([leg1, leg2])

        # 3. Create RoadLegSnapshot (without driver_phone)
        snapshot = RoadLegSnapshot(
            job_ref=job_ref,
            truck_reg_no="MH-12-AB-1234",
            driver_name="Rajesh Kumar",
            status="gated_in",
            last_event_type="container.gated_in_port",
            last_event_time=now,
        )
        session.add(snapshot)

        # 4. Create OutboxEvent in same transaction
        event_id = uuid.uuid4()
        outbox = OutboxEvent(
            event_id=event_id,
            job_ref=job_ref,
            event_type="shipment.customs_cleared",
            payload={"job_ref": job_ref, "status": "cleared"},
            status="pending",
        )
        session.add(outbox)

        # 5. Create InboundEvent with idempotency
        inbound = InboundEvent(
            event_id=uuid.uuid4(),
            job_ref=job_ref,
            event_type="container.gated_in_port",
            occurred_at=now,
            source="portline",
            payload={"job_ref": job_ref, "container_no": "MSKU1234567"},
            status="processed",
        )
        session.add(inbound)
        session.commit()

        # Query and verify relationships
        saved_job = session.scalar(select(PortlineJob).where(PortlineJob.job_ref == job_ref))
        assert saved_job is not None
        assert len(saved_job.legs) == 2
        assert saved_job.legs[0].mode == "road"
        assert saved_job.legs[1].mode == "ocean"

        saved_snapshot = session.get(RoadLegSnapshot, job_ref)
        assert saved_snapshot is not None
        assert saved_snapshot.driver_name == "Rajesh Kumar"

        saved_outbox = session.scalar(select(OutboxEvent).where(OutboxEvent.event_id == event_id))
        assert saved_outbox is not None
        assert saved_outbox.status == "pending"
    finally:
        session.close()
