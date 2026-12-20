#!/bin/bash
# usage: stack.sh init | start_portline [extra env] | start_fortline | stop_fortline | stop_portline
E=/home/claude/e2e; F=/home/claude/Fortline-main; P=/home/claude/Portline-main/apps/api
KEY=fortline-client-api-key-0123456789; INS=f2p-signing-secret-0123456789abcd; WHS=p2f-signing-secret-0123456789abcd; WHK=portline-inbound-api-key-0123456789
penv() { echo DATABASE_URL=postgresql+psycopg://nexus:nexus@127.0.0.1/pl JWT_SECRET=portline-e2e-jwt-secret-0123456789abcdef FORTLINE_CLIENT_API_KEY=$KEY FORTLINE_CLIENT_INBOUND_SECRET=$INS FORTLINE_CLIENT_WEBHOOK_SECRET=$WHS FORTLINE_WEBHOOK_URL=http://127.0.0.1:8102/api/integrations/portline/events FORTLINE_WEBHOOK_API_KEY=$WHK OUTBOX_WORKER_INTERVAL_SECONDS=1 STORAGE_DIR=$E/plstore; }
fenv() { echo APP_ENV=production DEMO_MODE=false ENABLE_SIMULATOR=false DATABASE_URL=postgresql+psycopg://nexus:nexus@127.0.0.1/fl API_KEY=e2e-api-key-aaaaaaaaaaaaaaaaaaaaaaaa JWT_SECRET_KEY=e2e-jwt-bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb BOOTSTRAP_ADMIN_EMAIL=admin@e2e.local BOOTSTRAP_ADMIN_PASSWORD=E2e-admin-pass-123 BOOTSTRAP_VIEWER_EMAIL=viewer@e2e.local BOOTSTRAP_VIEWER_PASSWORD=E2e-viewer-pass-123 DOCUMENT_STORAGE_BACKEND=s3 DOCUMENT_STORAGE_BUCKET=docs DOCUMENT_STORAGE_ENDPOINT=http://127.0.0.1:5055 DOCUMENT_STORAGE_REGION=us-east-1 DOCUMENT_STORAGE_ACCESS_KEY=test DOCUMENT_STORAGE_SECRET_KEY=test CORS_ORIGINS=https://app.example.com PORTLINE_BASE_URL=http://127.0.0.1:8101 PORTLINE_API_KEY=$KEY FORTLINE_TO_PORTLINE_SECRET=$INS PORTLINE_TO_FORTLINE_SECRET=$WHS PORTLINE_INBOUND_API_KEY=$WHK RUN_WORKERS_IN_PROCESS=true ENABLE_PORTLINE_WORKER=true POLL_REPAIR_INTERVAL_SECONDS=5 OUTBOX_POLL_INTERVAL_SECONDS=1 PORT=8102 RATE_LIMIT_ENABLED=false; }
case $1 in
init)
  pg_ctlcluster 16 main start 2>/dev/null; sleep 2
  for d in pl fl; do su postgres -c "psql -qc 'drop database if exists $d with (force)'" ; su postgres -c "psql -qc 'create database $d owner nexus'"; done
  setsid nohup $F/.venv/bin/moto_server -p 5055 >$E/s3.log 2>&1 &
  sleep 3; $F/.venv/bin/python -c "import boto3;boto3.client('s3',endpoint_url='http://127.0.0.1:5055',aws_access_key_id='t',aws_secret_access_key='t',region_name='us-east-1').create_bucket(Bucket='docs')"
  (cd $P; env $(penv) /home/claude/plvenv/bin/python -m alembic upgrade head >/dev/null 2>&1; env $(penv) /home/claude/plvenv/bin/python -m app.seed >/dev/null 2>&1) ;;
start_portline) shift; (cd $P; env $(penv) "$@" setsid nohup /home/claude/plvenv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8101 >>$E/portline.log 2>&1 &) ;;
start_fortline) (cd $F; env $(fenv) "${@:2}" setsid nohup .venv/bin/python scripts/start_api.py >>$E/fortline.log 2>&1 &) ;;
stop_fortline) pkill -9 -f "[s]tart_api.py"; pkill -9 -f "[p]ort 8102" ;;
stop_portline) pkill -9 -f "[p]ort 8101" ;;
esac
