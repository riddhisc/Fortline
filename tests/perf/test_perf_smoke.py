"""Performance benchmark and import smoke tests."""

from __future__ import annotations

import io
import time

import pytest


def test_api_health_response_time_smoke(client):
    start = time.perf_counter()
    res = client.get("/health")
    duration = time.perf_counter() - start
    assert res.status_code == 200
    assert duration < 0.200, f"Health check took too long: {duration:.3f}s"


def test_bulk_import_smoke_performance(client):
    header = "reference_no,supplier_name,carrier,origin_port,destination_port,incoterm,expected_arrival_date,status,currency,country,contact_email\n"
    rows = []
    for i in range(100):
        rows.append(f"SHP-PERF-{i:05d},Test Supplier,Oceanic Freight,Mundra,Rotterdam,FOB,15/03/2026,in_transit,USD,IN,ops@test.com\n")
    content = (header + "".join(rows)).encode("utf-8")

    start = time.perf_counter()
    res = client.post(
        "/api/v1/ingest/shipments",
        files={"file": ("bulk_shipments.csv", io.BytesIO(content), "text/csv")},
    )
    duration = time.perf_counter() - start
    assert res.status_code == 200
    assert duration < 10.0, f"Import took too long: {duration:.3f}s"
