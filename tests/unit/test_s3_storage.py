"""S3 provider contract tests (moto + fakes). Real-bucket verification is a deployment check."""

import io

import boto3
import pytest
from botocore.exceptions import ClientError
from moto import mock_aws
from sqlalchemy import text

from app.core.config import get_settings
from app.storage.hooks import after_commit, on_rollback
from app.storage.s3 import S3Storage, StorageUnavailable, validate_key

BAD_KEYS = ["", "/abs", "a/../b", "../x", "a//b", "a\\b", "a/./b", "a/\x00b", "a/" + "x" * 1100, "a/"]


def _env(monkeypatch, **extra):
    monkeypatch.setenv("DOCUMENT_STORAGE_BUCKET", "private-bucket")
    monkeypatch.setenv("DOCUMENT_STORAGE_ACCESS_KEY", "test")
    monkeypatch.setenv("DOCUMENT_STORAGE_SECRET_KEY", "test")
    monkeypatch.setenv("DOCUMENT_STORAGE_REGION", "us-east-1")
    for k, v in extra.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()


class BrokenS3:
    """Provider that is unreachable / rejects credentials."""

    def __init__(self, code="InternalError"):
        self.code = code

    def _boom(self, *a, **k):
        raise ClientError({"Error": {"Code": self.code, "Message": "boom"}}, "Op")

    put_object = get_object = head_object = delete_object = head_bucket = _boom


@mock_aws
def test_round_trip_private_and_sse(monkeypatch):
    _env(monkeypatch)
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="private-bucket")
    storage = S3Storage()
    storage.put("user/file.pdf", b"private bytes")
    assert storage.exists("user/file.pdf") and storage.read("user/file.pdf") == b"private bytes"
    head = storage.client.head_object(Bucket="private-bucket", Key="user/file.pdf")
    assert head["ServerSideEncryption"] == "AES256"
    acl = storage.client.get_object_acl(Bucket="private-bucket", Key="user/file.pdf")
    assert not [g for g in acl["Grants"] if "AllUsers" in g.get("Grantee", {}).get("URI", "")]
    assert storage.health() == {"backend": "s3", "status": "ok"}
    storage.delete("user/file.pdf")
    assert not storage.exists("user/file.pdf")
    with pytest.raises(FileNotFoundError):
        storage.read("user/file.pdf")


@mock_aws
def test_missing_bucket_is_unavailable_not_missing_file(monkeypatch):
    _env(monkeypatch)
    storage = S3Storage()
    with pytest.raises(StorageUnavailable):
        storage.health()


def test_sse_none_omits_header(monkeypatch):
    _env(monkeypatch, DOCUMENT_STORAGE_SSE="none")
    seen = {}

    class C:
        def put_object(self, **kw):
            seen.update(kw)

    S3Storage(C()).put("a/b", b"x")
    assert "ServerSideEncryption" not in seen


@pytest.mark.parametrize("code", ["InternalError", "AccessDenied", "SlowDown", "RequestTimeout"])
def test_provider_errors_are_not_reported_as_missing(monkeypatch, code):
    _env(monkeypatch)
    storage = S3Storage(BrokenS3(code))
    for call in (lambda: storage.read("a/b"), lambda: storage.exists("a/b"), lambda: storage.put("a/b", b"x"),
                 lambda: storage.delete("a/b"), storage.health):
        with pytest.raises(StorageUnavailable) as err:
            call()
        assert err.value.status == 503


def test_not_found_codes_map_to_missing(monkeypatch):
    _env(monkeypatch)
    storage = S3Storage(BrokenS3("NoSuchKey"))
    with pytest.raises(FileNotFoundError):
        storage.read("a/b")
    assert storage.exists("a/b") is False


@pytest.mark.parametrize("key", BAD_KEYS)
def test_key_validation_rejects_unsafe_keys(monkeypatch, key):
    _env(monkeypatch)
    with pytest.raises(ValueError):
        validate_key(key)
    storage = S3Storage(type("C", (), {"get_object": lambda *a, **k: {"Body": io.BytesIO(b"")}})())
    with pytest.raises(ValueError):
        storage.read(key)


def test_generated_key_shape_is_valid():
    validate_key("0123abcd/4567ef01.pdf")


def _prod(**over):
    from app.core.config import Settings

    base = dict(app_env="production", jwt_secret_key="j" * 40, api_key="k" * 30, portline_inbound_api_key="p" * 30,
                portline_to_fortline_secret="a" * 30, fortline_to_portline_secret="b" * 30,
                bootstrap_admin_password="Adm1n-" + "x" * 20, bootstrap_viewer_password="V1ew-" + "x" * 20,
                database_url="postgresql+psycopg://u:p@h/db", demo_mode=False, enable_simulator=False,
                demo_login_enabled=False, document_storage_backend="s3", document_storage_bucket="b",
                document_storage_access_key="ak", document_storage_secret_key="sk")
    base.update(over)
    return Settings(_env_file=None, **base)


def test_production_accepts_complete_s3_config():
    assert _prod().document_storage_bucket == "b"


@pytest.mark.parametrize("over", [
    {"document_storage_bucket": ""}, {"document_storage_access_key": ""}, {"document_storage_secret_key": ""},
    {"document_storage_backend": "local"},
])
def test_production_fails_closed_without_s3_config(over):
    with pytest.raises(ValueError, match="DOCUMENT_STORAGE"):
        _prod(**over)


class _Session:
    """Minimal real SQLAlchemy session on in-memory SQLite to exercise commit/rollback hooks."""

    @staticmethod
    def make():
        from sqlalchemy import create_engine, text
        from sqlalchemy.orm import Session

        s = Session(create_engine("sqlite://"))
        s.execute(text("select 1"))  # begin a real transaction so commit/rollback emit events
        return s


def test_on_rollback_runs_only_on_rollback():
    s, calls = _Session.make(), []
    on_rollback(s, lambda: calls.append("cleanup"))
    s.commit()
    assert calls == []
    s.execute(text("select 1"))
    on_rollback(s, lambda: calls.append("cleanup"))
    s.rollback()
    assert calls == ["cleanup"]


def test_after_commit_runs_only_on_commit():
    s, calls = _Session.make(), []
    after_commit(s, lambda: calls.append("delete"))
    s.rollback()
    assert calls == []
    s.execute(text("select 1"))
    after_commit(s, lambda: calls.append("delete"))
    s.commit()
    assert calls == ["delete"]
