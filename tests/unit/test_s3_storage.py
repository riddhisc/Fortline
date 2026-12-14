"""S3 provider contract tests; real bucket verification is a deployment check."""

import io

from app.storage.s3 import S3Storage


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, **kwargs):
        self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs["Body"]

    def get_object(self, **kwargs):
        return {"Body": io.BytesIO(self.objects[(kwargs["Bucket"], kwargs["Key"])])}

    def head_object(self, **kwargs):
        if (kwargs["Bucket"], kwargs["Key"]) not in self.objects:
            raise KeyError(kwargs["Key"])

    def delete_object(self, **kwargs):
        self.objects.pop((kwargs["Bucket"], kwargs["Key"]), None)

    def head_bucket(self, **kwargs):
        return {}


def test_s3_storage_round_trip_and_private_key(monkeypatch):
    monkeypatch.setenv("DOCUMENT_STORAGE_BUCKET", "private-bucket")
    storage = S3Storage(FakeS3())
    storage.put("user/file.pdf", b"private bytes")
    assert storage.exists("user/file.pdf")
    assert storage.read("user/file.pdf") == b"private bytes"
    assert storage.health()["status"] == "ok"
    storage.delete("user/file.pdf")
    assert not storage.exists("user/file.pdf")
