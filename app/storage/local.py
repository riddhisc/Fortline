from datetime import UTC, datetime
from pathlib import Path

from app.core.config import get_settings


class LocalStorage:
    def __init__(self, root: str | None = None):
        self.root = Path(root or get_settings().document_storage_path).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if self.root not in candidate.parents:
            raise ValueError("Storage key escapes the document storage root")
        return candidate

    def put(self, key: str, data: bytes) -> None:
        target = self.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read(self, key: str) -> bytes:
        return self.path(key).read_bytes()

    def delete(self, key: str) -> None:
        target = self.path(key)
        if target.exists():
            target.unlink()

    def exists(self, key: str) -> bool:
        return self.path(key).is_file()

    def list_objects(self) -> list[tuple[str, datetime]]:
        return [(p.relative_to(self.root).as_posix(), datetime.fromtimestamp(p.stat().st_mtime, UTC))
                for p in self.root.rglob("*") if p.is_file()]

    def health(self) -> dict:
        self.root.mkdir(parents=True, exist_ok=True)
        return {"backend": "local", "status": "ok"}


def get_storage():
    settings = get_settings()
    if settings.document_storage_backend.lower() == "s3":
        from app.storage.s3 import cached_s3_storage

        return cached_s3_storage()
    return LocalStorage()
