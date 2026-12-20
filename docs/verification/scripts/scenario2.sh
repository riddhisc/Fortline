#!/bin/bash
cd /home/claude/e2e
log() { echo "$(date +%T) $*" >> scenario2.out; }
: > scenario2.out
./stack.sh stop_fortline; sleep 1
su postgres -c "psql -qc 'drop database fl with (force)'"; su postgres -c "psql -qc 'create database fl owner nexus'"
./stack.sh start_fortline; log "fresh Fortline DB, started (final code, 90s lease)"
sleep 45; log "before kill: $(./mon.sh)"
./stack.sh stop_fortline; log "KILLED fortline with SIGKILL mid-poll"; sleep 3; ./stack.sh start_fortline; log "restarted"
base=$(su postgres -c "psql -tAc 'select count(*) from portline_jobs' fl")
for i in $(seq 1 90); do sleep 10; n=$(su postgres -c "psql -tAc 'select count(*) from portline_jobs' fl"); if [ "$n" -gt "$base" ]; then log "RESUMED: $n jobs (was $base at restart) after ~$((i*10))s"; break; fi; done
for i in $(seq 1 60); do sleep 10; r=$(./mon.sh); echo "$r" | grep -q "fortline jobs: 532 " && { log "$r"; break; }; done
sleep 15; log "final: $(./mon.sh)"
log "events per milestone type (processed): $(su postgres -c "psql -tAc \"select event_type||'='||count(*) from inbound_events where status='processed' group by 1\" fl" | paste -sd' ')"
log "DONE"
