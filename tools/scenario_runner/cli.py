"""Drive Portline's public API for repeatable Fortline demonstrations."""

import argparse
import uuid
from datetime import UTC, datetime, timedelta

from app.services.portline_client import PortlineClient


def run(scenario: str, client: PortlineClient) -> str:
    now = datetime.now(UTC)
    kind = "Import" if scenario in {"import-pickup", "customs-hold"} else "Export"
    job = client.request("POST", "/api/jobs", json_data={
        "customer_name": "Fortline Demo Customer", "type": kind, "origin": "Nhava Sheva",
        "destination": "Nashik", "port": "JNPT", "cargo": "Scenario cargo",
        "container_no": f"FRTN{uuid.uuid4().hex[:7].upper()}", "eta": (now + timedelta(hours=8)).isoformat(),
    }, idempotency_key=str(uuid.uuid4()))
    job_ref = job["job_ref"]
    print(f"created {job_ref} through Portline")
    if scenario == "import-pickup":
        client.post_event({"schema_version": "1", "event_id": str(uuid.uuid4()), "job_ref": job_ref, "event_type": "shipment.customs_cleared", "occurred_at": now.isoformat(), "source": "fortline", "data": {"job_ref": job_ref, "cleared_at": now.isoformat()}})
        print("customs-cleared event sent; Fortline can now create a pickup request")
        return job_ref
    trucks = client.request("GET", "/api/trucks/available")
    if trucks:
        client.request("POST", f"/api/jobs/{job_ref}/assign-truck", json_data={"truck_id": trucks[0]["id"]}, idempotency_key=str(uuid.uuid4()))
    event_type = "road_leg.delayed" if scenario == "late-truck" else "truck.assigned"
    client.request("POST", f"/api/jobs/{job_ref}/events", json_data={"type": event_type, "event_type": event_type, "occurred_at": now.isoformat(), "source": "driver", "payload": {"scenario": scenario}}, idempotency_key=str(uuid.uuid4()))
    if scenario == "customs-hold":
        client.post_event({"schema_version": "1", "event_id": str(uuid.uuid4()), "job_ref": job_ref, "event_type": "shipment.held", "occurred_at": now.isoformat(), "source": "fortline", "data": {"job_ref": job_ref, "reason": "customs hold"}})
    print(f"scenario {scenario} advanced job {job_ref}")
    return job_ref


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=["happy-export", "late-truck", "import-pickup", "customs-hold"])
    args = parser.parse_args()
    run(args.scenario, PortlineClient())
