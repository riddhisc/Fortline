"""Verify Alembic on a FRESH PostgreSQL database: upgrade, schema drift vs the ORM, supported rollback, re-upgrade.

Usage: DATABASE_URL=postgresql+psycopg://... python scripts/check_migrations.py
Rollback is verified only down to 005_portline_integration (older downgrades are unsupported; see docs).
"""

from __future__ import annotations

import os
import sys

from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

from alembic import command

ROLLBACK_FLOOR = "005_portline_integration"


def main() -> int:
    url = os.environ.get("DATABASE_URL", "")
    if not url.startswith("postgres"):
        print("DATABASE_URL must point at a disposable PostgreSQL database", file=sys.stderr)
        return 2
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")

    import app.models.entities  # noqa: F401
    from app.db.base import Base

    engine = create_engine(url)
    with engine.connect() as conn:
        drift = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    if drift:
        print("Schema drift between migrations and ORM models:", *drift, sep="\n  ", file=sys.stderr)
        return 1
    command.downgrade(cfg, ROLLBACK_FLOOR)
    command.upgrade(cfg, "head")
    print("migrations OK: upgrade, no drift, downgrade to", ROLLBACK_FLOOR, "and re-upgrade")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
