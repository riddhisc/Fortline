"""Compare the documents table with object storage.

Reports orphaned objects (stored, no row) and missing objects (row, no stored bytes).
Nothing is changed unless a flag is given:

    python scripts/reconcile_storage.py                      # report only
    python scripts/reconcile_storage.py --delete-orphans     # remove orphans older than one hour
    python scripts/reconcile_storage.py --purge-deleted 30   # purge soft-deletes older than 30 days

Exit code 1 means a live document is missing its bytes.
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.db.session import get_session_factory
from app.models.entities import Document
from app.storage.local import get_storage

ORPHAN_MIN_AGE = timedelta(hours=1)  # never race an upload that has not committed yet


def reconcile(delete_orphans: bool = False, purge_deleted_days: int | None = None) -> dict:
    storage = get_storage()
    now = datetime.now(UTC)
    purged: list[str] = []
    with get_session_factory()() as session:
        if purge_deleted_days is not None:
            cutoff = now - timedelta(days=purge_deleted_days)
            doomed = session.scalars(select(Document).where(Document.deleted_at < cutoff)).all()
            keys = [row.storage_key for row in doomed]
            for row in doomed:
                session.delete(row)
            session.commit()  # rows first: a failed object delete leaves an orphan, never a dangling row
            for key in keys:
                storage.delete(key)
                purged.append(key)
        objects = dict(storage.list_objects())  # list before reading rows so new uploads are not orphans
        rows = session.execute(select(Document.storage_key, Document.deleted_at)).all()
    known = {key for key, _ in rows}
    orphans = sorted(key for key, modified in objects.items() if key not in known and now - modified > ORPHAN_MIN_AGE)
    missing = sorted(key for key, deleted_at in rows if key not in objects and deleted_at is None)
    if delete_orphans:
        for key in orphans:
            storage.delete(key)
    return {"objects": len(objects), "rows": len(rows), "orphans": orphans, "missing": missing,
            "orphans_deleted": delete_orphans, "purged": purged}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delete-orphans", action="store_true")
    parser.add_argument("--purge-deleted", type=int, metavar="DAYS")
    args = parser.parse_args()
    report = reconcile(args.delete_orphans, args.purge_deleted)
    print(json.dumps(report, indent=2))
    return 1 if report["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
