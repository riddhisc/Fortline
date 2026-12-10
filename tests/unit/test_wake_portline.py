import asyncio

from app.core.config import get_settings


def test_wake_is_skipped_for_a_local_portline(monkeypatch):
    from app.main import _wake_portline

    monkeypatch.setenv("PORTLINE_BASE_URL", "http://localhost:8080")
    get_settings.cache_clear()
    try:
        # Returns straight away without any network call, so it cannot hang a developer's startup.
        asyncio.run(asyncio.wait_for(_wake_portline(asyncio.Event()), timeout=2))
    finally:
        get_settings.cache_clear()
