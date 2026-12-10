from app.core.errors import AppError
from app.db.session import get_session_factory
from app.services.journey import get_job_journey
from app.services.portline_outbox import poll_repair_portline_jobs, sync_job_from_portline


class FakeClient:
    def get_job(self, ref):
        if ref != "JOB-2026-000047":
            raise AppError("portline_request_failed", "404", 502)
        return {
            "job_ref": ref, "customer_name": "Acme", "type": "Export", "origin": "Nashik",
            "destination": "JNPT", "port": "JNPT", "container_no": "ABCD1234567", "cargo": "Grapes",
            "eta": None, "created_at": "2026-12-01T10:00:00Z",
        }

    def get_job_events(self, ref):
        return [{
            "id": "11111111-1111-1111-1111-111111111111", "type": "truck.assigned",
            "occurred_at": "2026-12-01T11:00:00Z",
            "payload": {"truck_name": "MH04AB1234", "driver_name": "Ramesh"},
        }]

    def get_jobs(self, updated_since=None):
        return [self.get_job("JOB-2026-000047")]


def test_on_demand_sync_and_idempotent_poll():
    session = get_session_factory()()
    client = FakeClient()
    assert sync_job_from_portline(session, "JOB-2026-000099", client) is False
    assert sync_job_from_portline(session, "JOB-2026-000047", client) is True
    journey = get_job_journey(session, "JOB-2026-000047")
    assert journey["legs"][0]["from_node"] == "Nashik"
    first = poll_repair_portline_jobs(session, client=client)
    second = poll_repair_portline_jobs(session, client=client)
    assert first["events_ingested"] == 0 and second["events_ingested"] == 0  # no duplicates on re-poll
