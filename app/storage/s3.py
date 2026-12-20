"""Private S3-compatible object storage for production document bytes.

Error contract (relied on by the API and workers):
* a missing object raises ``FileNotFoundError``;
* any other provider failure (credentials, throttling, timeout, outage) raises
  ``StorageUnavailable`` (HTTP 503) so an outage is never reported as "file missing".
"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings
from app.core.errors import AppError

_NOT_FOUND_CODES = {"NoSuchKey", "NotFound", "404"}
_MAX_KEY_LENGTH = 1024


class StorageUnavailable(AppError):
    def __init__(self, message: str = "Document storage is temporarily unavailable"):
        super().__init__(code="storage_unavailable", message=message, status=503)


def validate_key(key: str) -> str:
    """Reject keys that could escape the intended namespace or confuse providers."""
    if not isinstance(key, str) or not key or len(key) > _MAX_KEY_LENGTH:
        raise ValueError("Invalid storage key")
    if key.startswith("/") or "\\" in key or "//" in key or any(ord(c) < 32 or ord(c) == 127 for c in key):
        raise ValueError("Invalid storage key")
    if any(part in {"", ".", ".."} for part in key.split("/")):
        raise ValueError("Invalid storage key")
    return key


def _error_code(exc: Exception) -> str:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        return str(response.get("Error", {}).get("Code", ""))
    return ""


class S3Storage:
    def __init__(self, client=None):
        settings = get_settings()
        if not settings.document_storage_bucket:
            raise RuntimeError("DOCUMENT_STORAGE_BUCKET is required for S3 document storage")
        self.bucket = settings.document_storage_bucket
        sse = (settings.document_storage_sse or "").strip()
        self.sse = None if sse.lower() in {"", "none"} else sse
        if client is not None:
            self.client = client
        else:
            try:
                import boto3
                from botocore.config import Config
            except ImportError as exc:
                raise RuntimeError("boto3 is required for S3 document storage") from exc
            self.client = boto3.client(
                "s3",
                endpoint_url=settings.document_storage_endpoint or None,
                region_name=settings.document_storage_region,
                aws_access_key_id=settings.document_storage_access_key or None,
                aws_secret_access_key=settings.document_storage_secret_key or None,
                config=Config(
                    signature_version="s3v4",
                    connect_timeout=3,
                    read_timeout=10,
                    retries={"max_attempts": 3, "mode": "standard"},
                ),
            )

    def put(self, key: str, data: bytes) -> None:
        validate_key(key)
        kwargs = {"Bucket": self.bucket, "Key": key, "Body": data}
        if self.sse:
            kwargs["ServerSideEncryption"] = self.sse
        try:
            self.client.put_object(**kwargs)
        except Exception as exc:
            raise StorageUnavailable() from exc

    def read(self, key: str) -> bytes:
        validate_key(key)
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except Exception as exc:
            if _error_code(exc) in _NOT_FOUND_CODES:
                raise FileNotFoundError(key) from exc
            raise StorageUnavailable() from exc

    def delete(self, key: str) -> None:
        validate_key(key)
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except Exception as exc:
            raise StorageUnavailable() from exc

    def exists(self, key: str) -> bool:
        validate_key(key)
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception as exc:
            if _error_code(exc) in _NOT_FOUND_CODES:
                return False
            raise StorageUnavailable() from exc

    def list_objects(self) -> list[tuple[str, datetime]]:
        try:
            pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.bucket)
            return [(obj["Key"], obj["LastModified"]) for page in pages for obj in page.get("Contents", [])]
        except Exception as exc:
            raise StorageUnavailable() from exc

    def path(self, key: str) -> Path:
        raise RuntimeError("S3 objects do not have local paths")

    def health(self) -> dict:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception as exc:
            raise StorageUnavailable() from exc
        return {"backend": "s3", "status": "ok"}


_cached: tuple[tuple, S3Storage] | None = None
_lock = threading.Lock()


def cached_s3_storage() -> S3Storage:
    """Reuse one boto3 client per settings fingerprint (clients are thread-safe)."""
    global _cached
    s = get_settings()
    fingerprint = (s.document_storage_bucket, s.document_storage_endpoint, s.document_storage_region,
                   s.document_storage_access_key, s.document_storage_secret_key, s.document_storage_sse)
    with _lock:
        if _cached is None or _cached[0] != fingerprint:
            _cached = (fingerprint, S3Storage())
        return _cached[1]
