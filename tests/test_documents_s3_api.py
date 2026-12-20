"""End-to-end document API behaviour on the S3 backend (moto-simulated S3, NOT a real provider)."""

import io

import boto3
import pytest
from moto import mock_aws
from reportlab.pdfgen import canvas


def _pdf(tag: str) -> bytes:
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf)
    pdf.drawString(72, 760, f"Commercial Invoice {tag}")
    pdf.save()
    return buf.getvalue()


@pytest.fixture
def s3_env(monkeypatch):
    with mock_aws():
        for k, v in {"DOCUMENT_STORAGE_BACKEND": "s3", "DOCUMENT_STORAGE_BUCKET": "maritera-test",
                     "DOCUMENT_STORAGE_ACCESS_KEY": "t", "DOCUMENT_STORAGE_SECRET_KEY": "t",
                     "DOCUMENT_STORAGE_REGION": "us-east-1"}.items():
            monkeypatch.setenv(k, v)
        raw = boto3.client("s3", region_name="us-east-1", aws_access_key_id="t", aws_secret_access_key="t")
        raw.create_bucket(Bucket="maritera-test")
        yield raw


def _keys(raw):
    return [o["Key"] for o in raw.list_objects_v2(Bucket="maritera-test").get("Contents", [])]


def test_upload_download_delete_cycle(s3_env, client):
    created = client.post("/api/v1/documents", files={"file": ("a.pdf", _pdf("one"), "application/pdf")})
    assert created.status_code == 202, created.text
    assert len(_keys(s3_env)) == 1
    doc_id = created.json()["id"]
    got = client.get(f"/api/v1/documents/{doc_id}/file")
    assert got.status_code == 200 and got.content.startswith(b"%PDF")
    assert "attachment" in got.headers["content-disposition"]
    assert client.get(f"/api/v1/documents/{doc_id}/file", headers={"Authorization": "Bearer nope"}).status_code in {401, 403}
    # Default delete is recoverable: hidden from the API, bytes kept.
    assert client.delete(f"/api/v1/documents/{doc_id}").status_code == 204
    assert client.get(f"/api/v1/documents/{doc_id}/file").status_code == 404
    assert len(_keys(s3_env)) == 1
    assert client.post(f"/api/v1/documents/{doc_id}/restore").status_code == 200
    assert client.get(f"/api/v1/documents/{doc_id}/file").content == got.content
    # Purge removes the bytes for good.
    assert client.delete(f"/api/v1/documents/{doc_id}?purge=true").status_code == 204
    assert _keys(s3_env) == []


def test_provider_outage_is_503_not_file_missing(s3_env, client, monkeypatch):
    doc_id = client.post("/api/v1/documents", files={"file": ("b.pdf", _pdf("two"), "application/pdf")}).json()["id"]
    from app.storage import s3 as s3mod

    def boom(*a, **k):
        raise RuntimeError("connection reset")

    monkeypatch.setattr(s3mod.cached_s3_storage().client, "get_object", boom)
    res = client.get(f"/api/v1/documents/{doc_id}/file")
    assert res.status_code == 503
    assert "storage_unavailable" in res.text


def test_missing_object_is_404(s3_env, client):
    doc_id = client.post("/api/v1/documents", files={"file": ("c.pdf", _pdf("three"), "application/pdf")}).json()["id"]
    for k in _keys(s3_env):
        s3_env.delete_object(Bucket="maritera-test", Key=k)
    assert client.get(f"/api/v1/documents/{doc_id}/file").status_code == 404


def test_failed_enqueue_leaves_no_orphan_object(s3_env, client, monkeypatch):
    import app.api.v1.router as router_mod

    def fail(*a, **k):
        raise RuntimeError("db write failed after object put")

    monkeypatch.setattr(router_mod, "enqueue_document", fail)
    with pytest.raises(RuntimeError):  # TestClient re-raises the unhandled server error
        client.post("/api/v1/documents", files={"file": ("d.pdf", _pdf("four"), "application/pdf")})
    assert _keys(s3_env) == []


def test_health_does_not_leak_bucket_or_errors(s3_env, client):
    body = client.get("/health").json()
    assert body["storage"] == {"backend": "s3", "status": "ok"}
    assert "maritera-test" not in client.get("/ready").text
