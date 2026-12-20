#!/usr/bin/env bash
# Backup and restore drill. Takes a custom-format dump of the database, restores it into a SCRATCH database
# and proves the copy matches: alembic version, row count of every table, foreign keys, optional storage reconcile.
#
#   scripts/backup_restore_drill.sh <source_url> <admin_url_for_scratch_server>
#   e.g. scripts/backup_restore_drill.sh "postgresql://u:p@prod-host/maritera" "postgresql://admin:p@scratch-host/postgres"
#
# Never point the second argument at the production server. The scratch database is dropped at the end.
set -euo pipefail
SRC="${1:?source database URL}"; ADMIN="${2:?admin URL of a scratch PostgreSQL server}"
BASE="${ADMIN%/*}"; DB="drill_$(date +%Y%m%d%H%M%S)"; DUMP="$(mktemp -t maritera_dump.XXXXXX)"
trap 'rm -f "$DUMP"; psql "$ADMIN" -qc "drop database if exists $DB with (force)" >/dev/null 2>&1 || true' EXIT
counts() { psql "$1" -tA -c "select string_agg(format('%I=%s', relname, n), ',' order by relname) from (select c.relname, (xpath('/row/n/text()', query_to_xml(format('select count(*) as n from %I', c.relname), false, true, '')))[1]::text::int as n from pg_class c join pg_namespace s on s.oid=c.relnamespace where s.nspname='public' and c.relkind='r') t"; }
echo "1. dumping $(echo "$SRC" | sed 's#//[^@]*@#//***@#')"; START=$(date +%s)
pg_dump "$SRC" -Fc --no-owner -f "$DUMP"; echo "   dump: $(du -h "$DUMP" | cut -f1) in $(( $(date +%s) - START ))s"
echo "2. restoring into scratch database $DB"; START=$(date +%s)
psql "$ADMIN" -qc "create database $DB" ; pg_restore -d "$BASE/$DB" --no-owner "$DUMP"; echo "   restore took $(( $(date +%s) - START ))s (this is your recovery time for this data size)"
echo "3. comparing"
A="$(counts "$SRC")"; B="$(counts "$BASE/$DB")"
[ "$A" = "$B" ] && echo "   PASS row counts identical for every table" || { echo "   FAIL row counts differ"; echo "$A"; echo "$B"; exit 1; }
VA="$(psql "$SRC" -tA -c 'select version_num from alembic_version')"; VB="$(psql "$BASE/$DB" -tA -c 'select version_num from alembic_version')"
[ "$VA" = "$VB" ] && echo "   PASS alembic version $VB" || { echo "   FAIL alembic version $VA vs $VB"; exit 1; }
BAD="$(psql "$BASE/$DB" -tA -c "select count(*) from pg_constraint where contype='f' and not convalidated")"
[ "$BAD" = "0" ] && echo "   PASS all foreign keys validated" || { echo "   FAIL $BAD unvalidated foreign keys"; exit 1; }
echo "4. now run on the restored copy:  DATABASE_URL=<restored> python scripts/reconcile_storage.py   (documents vs bucket)"
echo "DRILL PASSED"
