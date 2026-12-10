import uuid
from app.services.portline_outbox import sync_job_from_portline, poll_repair_portline_jobs
from app.services.journey import get_job_journey
from app.core.errors import AppError

class FakeClient:
    def get_job(self, ref):
        if ref != "JOB-2026-000047": raise AppError("portline_request_failed","404",502)
        return {"job_ref":ref,"customer_name":"Acme","type":"Export","origin":"Nashik","destination":"JNPT","port":"JNPT","container_no":"ABCD1234567","cargo":"Grapes","eta":None,"created_at":"2026-12-01T10:00:00Z"}
    def get_job_events(self, ref):
        return [{"id":"11111111-1111-1111-1111-111111111111","type":"truck.assigned","occurred_at":"2026-12-01T11:00:00Z","payload":{"truck_name":"MH04AB1234","driver_name":"Ramesh"}}]
    def get_jobs(self, updated_since=None): return [self.get_job("JOB-2026-000047")]

def test_on_demand_and_idempotent(db_session=None):
    from app.db.session import get_session_factory
    s = get_session_factory()()
    c = FakeClient()
    assert sync_job_from_portline(s, "JOB-2026-000099", c) is False
    assert sync_job_from_portline(s, "JOB-2026-000047", c) is True
    j = get_job_journey(s, "JOB-2026-000047")
    assert j["legs"][0]["from_node"] == "Nashik"
    r1 = poll_repair_portline_jobs(s, client=c)
    r2 = poll_repair_portline_jobs(s, client=c)
    assert r1["events_ingested"] == 0 and r2["events_ingested"] == 0  # no duplicates on re-poll
