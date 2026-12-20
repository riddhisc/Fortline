"""Verify migration 011 (foreign-key indexes) on disposable PostgreSQL databases.

Usage: python scripts/verify_migration_011.py <previous_repo_dir> <admin_url> <db_prefix>
Starts from the real pre-010 schema (previous repo, alembic head 009), so the indexes genuinely do not exist.
"""
from __future__ import annotations

import os
import subprocess
import sys

import psycopg

prev, admin, prefix = sys.argv[1], sys.argv[2], sys.argv[3]
base = admin.rsplit("/", 1)[0]
here = os.getcwd()
results: list[tuple[str, bool]] = []
sys.path.insert(0, os.path.join(here, "alembic", "versions"))
import importlib.util  # noqa: E402

spec = importlib.util.spec_from_file_location("m011", os.path.join(here, "alembic/versions/011_foreign_key_indexes.py"))
m011 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m011)
NAMES = [f"ix_{t}_{c}" for t, c in m011.INDEXES]


def check(name, ok, detail=""):
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name, detail)


def alembic(cwd, *args, url):
    env = {**os.environ, "DATABASE_URL": url.replace("postgresql://", "postgresql+psycopg://"), "PYTHONPATH": cwd}
    return subprocess.run([sys.executable, "-m", "alembic", *args], cwd=cwd, env=env, capture_output=True, text=True)


def q(url, sql, *a):
    with psycopg.connect(url, autocommit=True) as c:
        cur = c.execute(sql, a or None)
        return cur.fetchall() if cur.description else []


def present(url):
    return {r[0] for r in q(url, "select indexname from pg_indexes where indexname = any(%s)", NAMES)}


with psycopg.connect(admin, autocommit=True) as c:
    c.execute(f"drop database if exists {prefix}_a with (force)")
    c.execute(f"create database {prefix}_a")
url = f"{base}/{prefix}_a"

r = alembic(prev, "upgrade", "head", url=url)
check("previous code builds the 009 schema", r.returncode == 0, r.stderr[-150:])
r = alembic(here, "upgrade", "010_document_soft_delete", url=url)
check("upgrade to 010", r.returncode == 0, r.stderr[-150:])
check("none of the 14 indexes exist before 011", len(present(url)) == 0, str(sorted(present(url))[:3]))

# data: one supplier, one user, N shipments owned by one user
q(url, "insert into users(id,email,full_name,password_hash,role,is_active,created_at,updated_at) values (gen_random_uuid(),'u@x','U','h','admin',true,now(),now())")
uid = q(url, "select id from users")[0][0]
cols = q(url, "select column_name,data_type from information_schema.columns where table_name='suppliers' and is_nullable='NO' and column_default is null")


def fill(dtype: str, text: str) -> str:
    if dtype.startswith("timestamp"):
        return "now()"
    if dtype == "uuid":
        return "gen_random_uuid()"
    if dtype == "boolean":
        return "false"
    return f"'{text}'" if dtype in ("text", "character varying") else "0"


q(url, f"insert into suppliers({','.join(c for c,_ in cols)}) values ({','.join(fill(t,'S') for _,t in cols)})")
sid = q(url, "select id from suppliers")[0][0]
cols = q(url, "select column_name,data_type from information_schema.columns where table_name='shipments' and is_nullable='NO' and column_default is null")
vals = []
for name, dtype in cols:
    if name == "supplier_id":
        vals.append("%s")
    elif dtype.startswith("timestamp"):
        vals.append("now()")
    elif dtype == "uuid":
        vals.append("gen_random_uuid()")
    elif dtype in ("text", "character varying"):
        vals.append("'SHP-'||g::text" if name in ("reference_no", "shipment_ref") else "'x'")
    elif dtype == "boolean":
        vals.append("false")
    elif dtype in ("json", "jsonb"):
        vals.append(f"'[]'::{dtype}")
    elif dtype == "date":
        vals.append("current_date")
    else:
        vals.append("0")
names = [c for c, _ in cols] + ["assigned_to"]
sql = f"insert into shipments({','.join(names)}) select {','.join(vals)}, case when g %% 500 = 0 then %s else null end from generate_series(1,50000) g"
try:
    q(url, sql, sid, uid)
    n = q(url, "select count(*) from shipments")[0][0]
    check("loaded 50,000 shipments (100 assigned to one user)", n == 50000, str(n))
except Exception as exc:  # noqa: BLE001
    n = 0
    check("loaded sample shipments", False, str(exc)[:200])
q(url, "analyze shipments")
plan_before = "\n".join(r[0] for r in q(url, "explain select * from shipments where assigned_to = %s", uid))

r = alembic(here, "upgrade", "011_foreign_key_indexes", url=url)
check("upgrade 010 -> 011", r.returncode == 0, r.stderr[-150:])
check("all 14 indexes exist", len(present(url)) == 14, str(len(present(url))))
check("no shipment rows lost or changed", q(url, "select count(*), count(assigned_to) from shipments")[0] == (n, 100), str(q(url, "select count(*), count(assigned_to) from shipments")))
q(url, "analyze shipments")
plan_after = "\n".join(r[0] for r in q(url, "explain select * from shipments where assigned_to = %s", uid))
print("   plan before:", plan_before.splitlines()[0].strip())
print("   plan after: ", plan_after.splitlines()[0].strip())
check("viewer query uses the new index", "ix_shipments_assigned_to" in plan_after and "Seq Scan" in plan_before)

r = alembic(here, "downgrade", "010_document_soft_delete", url=url)
check("downgrade 011 -> 010 drops the indexes", r.returncode == 0 and len(present(url)) == 0, r.stderr[-150:])
check("data preserved after downgrade", q(url, "select count(*) from shipments")[0][0] == n)
r = alembic(here, "upgrade", "head", url=url)
check("re-upgrade to head", r.returncode == 0 and len(present(url)) == 14 and q(url, "select version_num from alembic_version")[0][0] == "011_foreign_key_indexes", r.stderr[-150:])

with psycopg.connect(admin, autocommit=True) as c:
    c.execute(f"drop database if exists {prefix}_b with (force)")
    c.execute(f"create database {prefix}_b")
env = {**os.environ, "DATABASE_URL": f"{base}/{prefix}_b".replace("postgresql://", "postgresql+psycopg://")}
r = subprocess.run([sys.executable, "scripts/check_migrations.py"], env=env, capture_output=True, text=True)
check("fresh database: upgrade, no ORM drift, downgrade to 005, re-upgrade", r.returncode == 0, (r.stdout + r.stderr)[-160:])
check("fresh database has all 14 indexes", len(present(f"{base}/{prefix}_b")) == 14)
print(f"\n{sum(o for _, o in results)}/{len(results)} checks passed")
sys.exit(0 if all(o for _, o in results) else 1)
