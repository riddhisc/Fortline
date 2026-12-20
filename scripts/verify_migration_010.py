"""Verify migration 010 (document soft delete) on disposable PostgreSQL databases.

Usage: python scripts/verify_migration_010.py <previous_repo_dir> <admin_url> <db_prefix>
  previous_repo_dir  checkout of the code BEFORE migration 010 (its alembic head is 009)
  admin_url          postgresql://user:pass@host/postgres (needs CREATE DATABASE)

Checks: upgrade from the real 009 schema with existing data, downgrade + re-upgrade, refusal to
downgrade while soft-deleted documents exist, and that no foreign key has orphan rows.
"""
from __future__ import annotations

import os
import subprocess
import sys

import psycopg

prev, admin, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
base = admin.rsplit("/", 1)[0]
results: list[tuple[str, bool]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name, detail)


def run(cwd: str, *args: str, url: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "DATABASE_URL": url.replace("postgresql://", "postgresql+psycopg://"), "PYTHONPATH": cwd}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=cwd, env=env, capture_output=True, text=True)


def q(url: str, sql: str, *a):
    with psycopg.connect(url, autocommit=True) as c:
        cur = c.execute(sql, a or None)
        return cur.fetchall() if cur.description else []


def fresh(name: str) -> str:
    with psycopg.connect(admin, autocommit=True) as c:
        c.execute(f"drop database if exists {name} with (force)")
        c.execute(f"create database {name}")
    return f"{base}/{name}"


# 1. real previous schema, with data
old = fresh(f"{prefix}_old")
r = run(prev, "upgrade", "head", url=old)
check("previous code upgrades a fresh DB to 009", r.returncode == 0 and q(old, "select version_num from alembic_version")[0][0] == "009_refresh_tokens", r.stderr[-200:])
check("previous schema has no deleted_at", not q(old, "select 1 from information_schema.columns where table_name='documents' and column_name='deleted_at'"))


def insert_row(url: str, table: str, **given) -> None:
    """Insert one row, filling every NOT NULL column that has no default from the live schema."""
    cols = q(url, "select column_name, data_type from information_schema.columns where table_name=%s and is_nullable='NO' and column_default is null", table)
    fill = {"uuid": "gen_random_uuid()", "boolean": "false", "integer": "0", "bigint": "0", "numeric": "0",
            "jsonb": "'{}'::jsonb", "json": "'{}'::json"}
    names, values, args = [], [], []
    for name, dtype in cols:
        names.append(f'"{name}"')
        if name in given:
            values.append("%s")
            args.append(given[name])
        elif dtype.startswith("timestamp"):
            values.append("now()")
        else:
            values.append(fill.get(dtype, "'x'"))
    q(url, f"insert into {table} ({','.join(names)}) values ({','.join(values)})", *args)


insert_row(old, "users", email="u@x", role="admin")
uid = q(old, "select id from users")[0][0]
insert_row(old, "documents", uploaded_by=uid, sha256="abc", status="parsed", storage_key="k/a", doc_type="other", doc_type_source="system", mime_type="application/pdf", version=1)

# 2. upgrade to current head
here = os.getcwd()
r = run(here, "upgrade", "head", url=old)
check("upgrade 009 -> 010 keeps existing rows", r.returncode == 0 and q(old, "select count(*) from documents where deleted_at is null")[0][0] == 1, r.stderr[-200:])
check("alembic_version is 010", q(old, "select version_num from alembic_version")[0][0] == "010_document_soft_delete")

# 3. soft delete blocks downgrade, restore allows it
q(old, "update documents set deleted_at=now()")
r = run(here, "downgrade", "009_refresh_tokens", url=old)
check("downgrade refused while a soft-deleted document exists", r.returncode != 0 and "soft-deleted" in r.stderr)
q(old, "update documents set deleted_at=null")
r = run(here, "downgrade", "009_refresh_tokens", url=old)
check("downgrade 010 -> 009 after restore", r.returncode == 0 and not q(old, "select 1 from information_schema.columns where table_name='documents' and column_name='deleted_at'"), r.stderr[-200:])
r = run(here, "upgrade", "head", url=old)
check("re-upgrade to 010", r.returncode == 0 and q(old, "select count(*) from documents")[0][0] == 1, r.stderr[-200:])

# 4. fresh database to head, drift check, deeper rollback
new = fresh(f"{prefix}_new")
env = {**os.environ, "DATABASE_URL": new.replace("postgresql://", "postgresql+psycopg://")}
r = subprocess.run([sys.executable, "scripts/check_migrations.py"], env=env, capture_output=True, text=True)
check("fresh DB: upgrade, no ORM drift, downgrade to 005, re-upgrade", r.returncode == 0, (r.stdout + r.stderr)[-250:])

# 5. foreign keys: constraints present and validated, no orphan rows
fks = q(new, """select c.conrelid::regclass::text, c.conname, a.attname, c.confrelid::regclass::text, c.convalidated
  from pg_constraint c join pg_attribute a on a.attrelid=c.conrelid and a.attnum=c.conkey[1]
  where c.contype='f' and array_length(c.conkey,1)=1""")
check("foreign keys exist and are validated", len(fks) > 10 and all(f[4] for f in fks), f"{len(fks)} foreign keys")
orphans = 0
for table, _name, col, ref, _ in fks:
    n = q(new, f'select count(*) from {table} t where t."{col}" is not null and not exists (select 1 from {ref} r where r.id = t."{col}")')[0][0]
    orphans += n
check("no orphaned rows in any foreign-keyed column (fresh)", orphans == 0, str(orphans))
unindexed = [f for f in fks if not q(new, """select 1 from pg_index i join pg_class t on t.oid=i.indrelid join pg_attribute a on a.attrelid=t.oid and a.attnum=i.indkey[0]
   where t.oid=%s::regclass and a.attname=%s""", f[0], f[2])]
print("INFO foreign-key columns without a leading index:", [(f[0], f[2]) for f in unindexed])
print(f"\n{sum(o for _, o in results)}/{len(results)} checks passed")
sys.exit(0 if all(o for _, o in results) else 1)
