"""Private S3-compatible object storage for production document bytes."""

from __future__ import annotations

from pathlib import Path

from app.core.config import get_settings


class S3Storage:
    def __init__(self, client=None):
        settings = get_settings()
        if not settings.document_storage_bucket:
            raise RuntimeError("DOCUMENT_STORAGE_BUCKET is required for S3 document storage")
        self.bucket = settings.document_storage_bucket
        if client is not None:
            self.client = client
        else:
            try:
                import boto3
            except ImportError as exc:
                raise RuntimeError("boto3 is required for S3 document storage") from exc
            self.client = boto3.client(
                "s3",
                endpoint_url=settings.document_storage_endpoint or None,
                region_name=settings.document_storage_region,
                aws_access_key_id=settings.document_storage_access_key or None,
                aws_secret_access_key=settings.document_storage_secret_key or None,
            )

    def put(self, key: str, data: bytes) -> None:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ServerSideEncryption="AES256")

    def read(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        except Exception as exc:
            raise FileNotFoundError(key) from exc

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except Exception:
            return False

    def path(self, key: str) -> Path:
        raise RuntimeError("S3 objects do not have local paths")

    def health(self) -> dict:
        self.client.head_bucket(Bucket=self.bucket)
        return {"backend": "s3", "status": "ok", "bucket": self.bucket}
