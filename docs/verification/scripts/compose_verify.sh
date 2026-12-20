#!/bin/bash
cd /home/claude/Fortline-main
out=/home/claude/e2e/compose_verify.out; : > $out
r() { echo "$*" | tee -a $out; }
setsid nohup dockerd >/tmp/dockerd.log 2>&1 & sleep 10
export PORTLINE_BASE_URL=http://host.docker.internal:8101 PORTLINE_API_KEY=fortline-client-api-key-0123456789 PORTLINE_INBOUND_API_KEY=portline-inbound-api-key-0123456789 PORTLINE_TO_FORTLINE_SECRET=p2f-signing-secret-0123456789abcd FORTLINE_TO_PORTLINE_SECRET=f2p-signing-secret-0123456789abcd POLL_REPAIR_INTERVAL_SECONDS=10
DC="docker compose -f docker-compose.yml -f /home/claude/e2e/docker-compose.verify.yml"
$DC down -v >/dev/null 2>&1; $DC build api worker >/dev/null 2>&1; $DC up -d >/dev/null 2>&1
for i in $(seq 1 60); do sleep 3; curl -sf localhost:8000/ready | grep -q '"running"' && break; done
r "ps: $($DC ps --format '{{.Service}}={{.Status}}' | paste -sd' ' | cut -c1-260)"
r "ready: $(curl -s localhost:8000/ready | head -c 200)"
r "health: $(curl -s localhost:8000/health | head -c 200)"
r "frontend index: $(curl -s -o /dev/null -w '%{http_code}' localhost:5173/)  nginx->api /ready: $(curl -s -o /dev/null -w '%{http_code}' localhost:5173/ready)"
tok() { curl -s -X POST localhost:8000/api/v1/auth/login -H 'content-type: application/json' -d '{"email":"admin@nexus.local","password":"Docker-admin-pass-123"}' | python3 -c "import sys,json;print(json.load(sys.stdin).get('access_token',''))"; }
T=$(tok); r "login: $([ -n "$T" ] && echo ok || echo FAILED)"
DID=$(curl -s -X POST localhost:8000/api/v1/documents -H "Authorization: Bearer $T" -F "file=@/home/claude/e2e/browser/sample.pdf;type=application/pdf" | python3 -c "import sys,json;print(json.load(sys.stdin).get('id',''))")
for i in $(seq 1 30); do sleep 2; S=$(curl -s localhost:8000/api/v1/documents/$DID -H "Authorization: Bearer $T" | python3 -c "import sys,json;print(json.load(sys.stdin).get('status'))"); [ "$S" = parsed ] && break; done
r "document uploaded to api container, parsed by SEPARATE worker container: $S"
SZ=$(curl -s localhost:8000/api/v1/documents/$DID/file -H "Authorization: Bearer $T" | wc -c); r "download bytes: $SZ (source $(stat -c %s /home/claude/e2e/browser/sample.pdf))"
JR=$(curl -s localhost:8000/api/jobs/JOB-2026-000014/journey -H "Authorization: Bearer $T" | head -c 100); r "journey via compose api -> Portline: $JR"
r "journey for a job Portline does not have: $(curl -s localhost:8000/api/jobs/JOB-2026-999999/journey -H "Authorization: Bearer $T" | head -c 110)"
J=$(curl -s -o /dev/null -w '%{http_code}' localhost:8000/api/integrations/portline/jobs -H "Authorization: Bearer $T"); r "portline jobs endpoint: $J"
sleep 25; r "portline jobs synced into compose db by poller: $($DC exec -T db psql -h 127.0.0.1 -p 5432 -U nexus -d nexus -tAc 'select count(*) from portline_jobs' 2>&1 | head -1)"
# recovery
$DC restart api worker >/dev/null 2>&1
for i in $(seq 1 40); do sleep 3; curl -sf localhost:8000/ready | grep -q '"running"' && break; done
r "after restarting api+worker containers, ready: $(curl -s localhost:8000/ready | head -c 120)"
T=$(tok); r "download after container restart: $(curl -s localhost:8000/api/v1/documents/$DID/file -H "Authorization: Bearer $T" | wc -c) bytes"
docker kill fortline-main-db-1 >/dev/null 2>&1; sleep 3; r "db killed -> /ready HTTP: $(curl -s -o /dev/null -w '%{http_code}' localhost:8000/ready)"
$DC start db >/dev/null 2>&1; for i in $(seq 1 40); do sleep 3; curl -sf localhost:8000/ready >/dev/null && break; done
r "db restarted -> /ready HTTP: $(curl -s -o /dev/null -w '%{http_code}' localhost:8000/ready) (no api restart)"
T=$(tok); r "data persisted in volume, document still listed: $(curl -s localhost:8000/api/v1/documents -H "Authorization: Bearer $T" | grep -c sample.pdf)"
D2=$(curl -s -X POST localhost:8000/api/v1/documents -H "Authorization: Bearer $T" -F "file=@/tmp/s2.pdf;type=application/pdf" | python3 -c "import sys,json;print(json.load(sys.stdin).get('id',''))"); for i in $(seq 1 25); do sleep 2; S=$(curl -s localhost:8000/api/v1/documents/$D2 -H "Authorization: Bearer $T" | python3 -c "import sys,json;print(json.load(sys.stdin).get('status'))"); [ "$S" = parsed ] && break; done; r "new upload after db outage parsed by worker: $S"
r "api/worker error-level log lines: api=$(docker logs fortline-main-api-1 2>&1 | grep -ci traceback) worker=$(docker logs fortline-main-worker-1 2>&1 | grep -ci traceback)"
r "--- distinct error lines (api): "; docker logs fortline-main-api-1 2>&1 | grep -E "^(psycopg|sqlalchemy|app\.|[A-Za-z_.]+Error|[A-Za-z_.]+Exception)" | sed -E 's/[0-9a-f-]{36}//g' | cut -c1-140 | sort | uniq -c | sort -rn | head -6 | tee -a $out
r "--- distinct error lines (worker): "; docker logs fortline-main-worker-1 2>&1 | grep -E "^(psycopg|sqlalchemy|app\.|[A-Za-z_.]+Error|[A-Za-z_.]+Exception)" | cut -c1-140 | sort | uniq -c | sort -rn | head -6 | tee -a $out
r DONE
