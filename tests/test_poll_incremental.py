from app.services import portline_outbox
from app.services.portline_outbox import poll_repair_portline_jobs


class _Recorder:
    def __init__(self):
        self.calls = []

    def get_jobs(self, updated_since=None, limit=50):
        self.calls.append((updated_since, limit))
        return []


def test_first_poll_is_full_then_incremental_then_periodic_full(monkeypatch):
    monkeypatch.setattr(portline_outbox, "_POLL_STATE", {"watermark": None, "polls": 0})
    monkeypatch.setattr(portline_outbox, "FULL_RECONCILE_EVERY", 3)
    client = _Recorder()
    for _ in range(4):
        poll_repair_portline_jobs(None, client=client)
    since = [c[0] for c in client.calls]
    assert since[0] is None            # nothing seen yet: look at everything
    assert since[1] is not None        # then only what changed recently
    assert since[2] is None            # every 3rd poll re-checks everything
    assert since[3] is not None
    from app.services.portline_outbox import POLL_PAGE_LIMIT
    assert all(c[1] == POLL_PAGE_LIMIT for c in client.calls)


def test_explicit_full_ignores_the_watermark(monkeypatch):
    monkeypatch.setattr(portline_outbox, "_POLL_STATE", {"watermark": None, "polls": 0})
    client = _Recorder()
    poll_repair_portline_jobs(None, client=client)
    poll_repair_portline_jobs(None, client=client, full=True)
    assert client.calls[1][0] is None
