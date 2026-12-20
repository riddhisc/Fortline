import hashlib, hmac, json, os, shutil, signal, subprocess, sys, time, uuid
import boto3, fitz, httpx, psycopg

F='/home/claude/Fortline-main'; P='/home/claude/Portline-main/apps/api'; E='/home/claude/e2e'
PL,FL,S3='http://127.0.0.1:8101','http://127.0.0.1:8102','http://127.0.0.1:5055'
results=[]; procs={}; PHASE=sys.argv[1]
def check(name, ok, detail=''):
    results.append((name,bool(ok))); print(('PASS' if ok else 'FAIL'), name, detail, flush=True)
def start(name, cmd, cwd, env=None):
    log=open(f'{E}/{name}.log','a')
    procs[name]=subprocess.Popen(cmd,cwd=cwd,env={**os.environ,**(env or {})},stdout=log,stderr=log,start_new_session=True)
def stop(name, sig=signal.SIGTERM):
    p=procs.pop(name,None)
    if p: os.killpg(p.pid,sig); p.wait(20)
def wait(fn, t=60, every=0.5):
    end=time.time()+t
    while time.time()<end:
        try:
            v=fn()
            if v: return v
        except Exception: pass
        time.sleep(every)
    return None
def sh(cmd): return subprocess.run(cmd,shell=True,capture_output=True,text=True)
def sql(db, q, *a):
    with psycopg.connect(f'postgresql://nexus:nexus@127.0.0.1/{db}', autocommit=True) as c:
        cur=c.execute(q,a or None); return cur.fetchall() if cur.description else []

sh('pg_ctlcluster 16 main start'); wait(lambda: sql('postgres','select 1'))
for d in ('pl','fl'):
    sql('postgres',f'drop database if exists {d} with (force)'); sql('postgres',f'create database {d} owner nexus')
for f in os.listdir(E):
    if f.endswith('.log'): os.remove(f'{E}/{f}')

KEY='fortline-client-api-key-0123456789'; INS='f2p-signing-secret-0123456789abcd'; WHS='p2f-signing-secret-0123456789abcd'; WHK='portline-inbound-api-key-0123456789'
penv=dict(DATABASE_URL='postgresql+psycopg://nexus:nexus@127.0.0.1/pl', JWT_SECRET='portline-e2e-jwt-secret-0123456789abcdef',
  FORTLINE_CLIENT_API_KEY=KEY, FORTLINE_CLIENT_INBOUND_SECRET=INS, FORTLINE_CLIENT_WEBHOOK_SECRET=WHS,
  FORTLINE_WEBHOOK_URL=FL+'/api/integrations/portline/events', FORTLINE_WEBHOOK_API_KEY=WHK,
  OUTBOX_WORKER_ENABLED='true', OUTBOX_WORKER_INTERVAL_SECONDS='1', STORAGE_DIR=E+'/plstore')
fenv=dict(APP_ENV='production', DEMO_MODE='false', ENABLE_SIMULATOR='false', DATABASE_URL='postgresql+psycopg://nexus:nexus@127.0.0.1/fl',
  API_KEY='e2e-api-key-'+'a'*24, JWT_SECRET_KEY='e2e-jwt-'+'b'*32, BOOTSTRAP_ADMIN_EMAIL='admin@e2e.local', BOOTSTRAP_ADMIN_PASSWORD='E2e-admin-pass-123',
  BOOTSTRAP_VIEWER_EMAIL='viewer@e2e.local', BOOTSTRAP_VIEWER_PASSWORD='E2e-viewer-pass-123',
  DOCUMENT_STORAGE_BACKEND='s3', DOCUMENT_STORAGE_BUCKET='docs', DOCUMENT_STORAGE_ENDPOINT=S3, DOCUMENT_STORAGE_REGION='us-east-1',
  DOCUMENT_STORAGE_ACCESS_KEY='test', DOCUMENT_STORAGE_SECRET_KEY='test', CORS_ORIGINS='https://app.example.com',
  PORTLINE_BASE_URL=PL, PORTLINE_API_KEY=KEY, FORTLINE_TO_PORTLINE_SECRET=INS, PORTLINE_TO_FORTLINE_SECRET=WHS, PORTLINE_INBOUND_API_KEY=WHK,
  HMAC_REQUIRE_V2='true', RUN_WORKERS_IN_PROCESS='true', ENABLE_PORTLINE_WORKER='true', POLL_REPAIR_INTERVAL_SECONDS='5', OUTBOX_POLL_INTERVAL_SECONDS='1',
  MALWARE_SCANNER='clamav', CLAMAV_HOST='127.0.0.1', CLAMAV_PORT='3311', PORT='8102', RATE_LIMIT_ENABLED='false', WORKER_LOCK_SECONDS='30')
fpy=F+'/.venv/bin/python'; ppy='/home/claude/plvenv/bin/python'
try:
    start('s3',[F+'/.venv/bin/moto_server','-p','5055'],E)
    s3=boto3.client('s3',endpoint_url=S3,aws_access_key_id='test',aws_secret_access_key='test',region_name='us-east-1')
    wait(lambda: s3.create_bucket(Bucket='docs'))
    open(E+'/clamd.conf','w').write(f'Foreground yes\nTCPSocket 3311\nTCPAddr 127.0.0.1\nDatabaseDirectory {E}/clam\nUser root\n')
    start('clamd',['clamd','-c',E+'/clamd.conf'],E)
    r=subprocess.run([ppy,'-m','alembic','upgrade','head'],cwd=P,env={**os.environ,**penv},capture_output=True,text=True); check('portline migrations on fresh PostgreSQL',r.returncode==0,r.stderr[-300:] if r.returncode else '')
    r=subprocess.run([ppy,'-m','app.seed'],cwd=P,env={**os.environ,**penv},capture_output=True,text=True); check('portline seed',r.returncode==0,r.stderr[-300:] if r.returncode else '')
    start('portline',[ppy,'-m','uvicorn','app.main:app','--port','8101'],P,penv)
    start('fortline',[fpy,'scripts/start_api.py'],F,fenv)
    check('portline healthy', wait(lambda: httpx.get(PL+'/health').status_code==200))
    check('fortline ready in APP_ENV=production', wait(lambda: httpx.get(FL+'/ready').status_code==200))
    h=httpx.get(FL+'/health').json(); print('   health:',h)

    def flogin(e,p):
        t=httpx.post(FL+'/api/v1/auth/login',json={'email':e,'password':p},timeout=30).json()['access_token']
        return {'Authorization':'Bearer '+t}
    admin=flogin('admin@e2e.local','E2e-admin-pass-123'); viewer=flogin('viewer@e2e.local','E2e-viewer-pass-123')
    pt=httpx.post(PL+'/auth/login',json={'email':'admin@portline.demo','password':'AdminDemo!2026'}).json()
    pa={'Authorization':'Bearer '+pt.get('access_token',pt.get('access',''))}
    def pl(method,path,body=None):
        r=httpx.request(method,PL+path,json=body,headers={**pa,'Idempotency-Key':str(uuid.uuid4())},timeout=30)
        if r.status_code>=300: print('   portline',method,path,r.status_code,r.text[:300])
        return r
    def make_job(container):
        return pl('POST','/jobs',{'customer_name':'E2E Exports','type':'Export','origin':'Nashik','destination':'Nhava Sheva','port':'JNPT','container_no':container}).json()['job_ref']
    def ev(job,etype,payload): return pl('POST',f'/jobs/{job}/events',{'type':etype,'source':'driver','payload':payload})
    def journey(job): return httpx.get(f'{FL}/api/jobs/{job}/journey',headers=admin,timeout=30)
    def events(job): return sql('fl','select event_type,status,count(*) from inbound_events where job_ref=%s group by 1,2 order by 1,2',job)

    if PHASE=='sync':
        # ---- lifecycle
        job=make_job('MSKU1234565')
        trucks=pl('GET','/trucks/available').json()
        a=pl('POST',f'/jobs/{job}/assign-truck',{'truck_id':trucks[0]['id'],'force':True}); check('truck assignment accepted',a.status_code<300)
        steps=[('truck.departed_pickup',{'container_no':'MSKU1234565','location':'Nashik'}),('road_leg.delayed',{'reason':'traffic at Kasara'}),
               ('container.gated_in_port',{'container_no':'MSKU1234565','port_node':'JNPT'}),('truck.arrived_consignee',{'consignee_address':'JNPT'}),
               ('delivery.completed',{'delivered_at':'2026-12-17T10:00:00Z','received_by':'Gate clerk'}),('pod.uploaded',{'document_id':str(uuid.uuid4()),'filename':'pod.pdf'})]
        for t,p in steps: check(f'portline accepts {t}', ev(job,t,p).status_code==201)
        got=wait(lambda: {e[0] for e in events(job) if e[1]=='processed'}>={s[0] for s in steps}|{'job.created','truck.assigned'},40)
        check('all lifecycle milestones reach fortline', got, events(job))
        time.sleep(14)  # let at least two poll cycles read the same milestones from the event list
        rows=events(job); processed={e[0]:e[2] for e in rows if e[1]=='processed'}
        check('each milestone recorded exactly once despite webhook + poll', processed and all(v==1 for v in processed.values()), rows)
        j=journey(job).json(); road=[l for l in j['legs'] if l['mode']=='road']
        check('road leg completed and truck recorded', road and road[0]['status']=='completed' and j['road_leg_snapshot']['truck_reg_no'], (road[0]['status'] if road else None, j.get('road_leg_snapshot')))
        check('viewer cannot read unassigned job', httpx.get(f'{FL}/api/jobs/{job}/journey',headers=viewer).status_code==404)

        # ---- outbound: fortline -> portline
        sr=httpx.post(FL+'/api/v1/shipments',headers=admin,json={'shipment_ref':'SHP-E2E-1','status':'arrived','destination_port':'JNPT','carrier_name':'X'}).json()
        sql('fl','update shipments set job_ref=%s where id=%s',job,sr['id'])
        r=httpx.patch(f"{FL}/api/v1/shipments/{sr['id']}",headers=admin,json={'status':'customs_cleared','boe_no':'BOE-E2E-1'}); check('customs clearance saved',r.status_code==200,r.text[:200])
        sent=wait(lambda: sql('fl',"select 1 from outbox_events where event_type='shipment.customs_cleared' and status='delivered'"),30)
        check('customs clearance delivered to portline (HMAC v2)', sent, sql('fl','select event_type,status,attempts,last_error from outbox_events'))
        tbl=sql('pl',"select table_name from information_schema.columns where column_name='payload' and table_schema='public'")
        seen=[t[0] for t in tbl if sql('pl',f"select count(*) from {t[0]} where payload::text like '%BOE-E2E-1%'")[0][0]>0]
        check('portline stored the clearance (boe_no BOE-E2E-1) in: '+','.join(seen), bool(seen))

        # ---- webhook security
        body=json.dumps({'schema_version':'1','event_id':str(uuid.uuid4()),'job_ref':job,'event_type':'shipment.held','occurred_at':'2026-12-17T10:00:00Z','source':'portline','data':{'job_ref':job,'reason':'x'}}).encode()
        def signed(ts,secret=WHS,v1=False):
            path='/api/integrations/portline/events'
            msg=f'{ts}.'.encode()+body if v1 else f'v2.{ts}.POST.{path}.'.encode()+body
            sig=hmac.new(secret.encode(),msg,hashlib.sha256).hexdigest()
            return httpx.post(FL+path,content=body,headers={'X-Api-Key':WHK,'X-Signature':f't={ts},{"v1" if v1 else "v2"}={sig}','Idempotency-Key':json.loads(body)['event_id'],'Content-Type':'application/json'})
        now=int(time.time())
        check('bad signature rejected', signed(now,'wrong-secret').status_code in (401,403))
        check('stale timestamp rejected', signed(now-3600).status_code in (401,403))
        check('v1-only signature rejected when HMAC_REQUIRE_V2', signed(now,v1=True).status_code in (401,403))
        first=signed(now); second=signed(now)
        check('valid event accepted, replay is a no-op', first.status_code==200 and second.json().get('status')=='already_processed', (first.status_code, second.text[:120]))

        # ---- fortline outage and restart
        stop('fortline',signal.SIGKILL)
        job2=make_job('MSKU7654328')
        pl('POST',f'/jobs/{job2}/assign-truck',{'truck_id':trucks[1]['id'],'force':True})
        ev(job2,'truck.departed_pickup',{'container_no':'MSKU7654328','location':'Nashik'}); ev(job2,'delivery.completed',{'delivered_at':'2026-12-17T11:00:00Z','received_by':'x'})
        start('fortline',[fpy,'scripts/start_api.py'],F,fenv); wait(lambda: httpx.get(FL+'/ready').status_code==200)
        want={'job.created','truck.assigned','truck.departed_pickup','delivery.completed'}
        ok=wait(lambda: {e[0] for e in events(job2) if e[1]=='processed'}>=want, 90)
        time.sleep(12)
        rows=events(job2); processed={e[0]:e[2] for e in rows if e[1]=='processed'}
        check('events created during a fortline outage are recovered once each', ok and all(processed.get(k)==1 for k in want), rows)

        # ---- pagination beyond 500
        # Portline's webhook worker is off here, so only polling can bring these jobs across.
        stop('portline'); start('portline',[ppy,'-m','uvicorn','app.main:app','--port','8101'],P,{**penv,'OUTBOX_WORKER_ENABLED':'false','RATE_LIMIT_ENABLED':'false'})
        wait(lambda: httpx.get(PL+'/health').status_code==200)
        with httpx.Client(headers=pa,timeout=30) as c:
            for i in range(520):
                c.post(PL+'/jobs',json={'customer_name':'Bulk','type':'Export','origin':'A','destination':'B','port':'JNPT'},headers={'Idempotency-Key':str(uuid.uuid4())})
        total=sql('pl','select count(*) from shipments')[0][0]
        def full_poll():
            r=httpx.post(FL+'/api/integrations/portline/poll-repair',headers=admin,timeout=240)
            return r if r.status_code==200 and 'skipped' not in r.json() else None
        r=wait(full_poll,150,3)
        known=sql('fl','select count(*) from portline_jobs')[0][0]
        known=sql('fl','select count(*) from portline_jobs')[0][0]
        check('polling alone syncs more than 500 jobs (multi-page)', total>500 and r is not None and known>=total, f'portline={total} fortline={known} {r.text[:200] if r else None}')
        dup=sql('fl',"select count(*) from (select job_ref,event_type from inbound_events where status='processed' and event_type<>'shipment.held' group by 1,2 having count(*)>1) d")[0][0]
        check('no duplicated milestones after repeated full polls', dup==0, dup)
        pass
        check('durable poll cursor stored', sql('fl',"select watermark from integration_cursors where name='portline_jobs' and watermark is not null"))

    if PHASE=='pages':
        stop('portline'); start('portline',[ppy,'-m','uvicorn','app.main:app','--port','8101'],P,{**penv,'OUTBOX_WORKER_ENABLED':'false','RATE_LIMIT_ENABLED':'false'})
        wait(lambda: httpx.get(PL+'/health').status_code==200)
        with httpx.Client(headers=pa,timeout=30) as c:
            for i in range(520):
                c.post(PL+'/jobs',json={'customer_name':'Bulk','type':'Export','origin':'A','destination':'B','port':'JNPT'},headers={'Idempotency-Key':str(uuid.uuid4())})
        total=sql('pl','select count(*) from shipments')[0][0]; t0=time.time()
        done=wait(lambda: sql('fl','select count(*) from portline_jobs')[0][0]>=total, 235, 3)
        known=sql('fl','select count(*) from portline_jobs')[0][0]
        check('polling alone syncs more than 500 jobs (multi-page, rate limited)', total>500 and done, f'portline={total} fortline={known} after {time.time()-t0:.0f}s')
        check('no duplicate job records', sql('fl',"select count(*) from (select job_ref from inbound_events where event_type='job.created' and status='processed' group by 1 having count(*)>1) d")[0][0]==0)
        check('durable poll cursor stored', sql('fl',"select 1 from integration_cursors where name='portline_jobs'"))
    if PHASE=='storage':
        # ---- storage
        def pdf(text):
            d=fitz.open(); d.new_page().insert_text((72,72),text); return d.tobytes(deflate=False)
        def upload(data,name='a.pdf'): return httpx.post(FL+'/api/v1/documents',headers=admin,files={'file':(name,data,'application/pdf')},timeout=60)
        def download(i): return httpx.get(f'{FL}/api/v1/documents/{i}/file',headers=admin,timeout=90)
        data=pdf('Commercial invoice e2e'); u=upload(data); doc=u.json()['id']; check('upload to S3', u.status_code==202, u.text[:200])
        check('download matches byte for byte', download(doc).content==data)
        check('worker parses document', wait(lambda: sql('fl','select 1 from documents where id=%s and status=%s',doc,'parsed'),60), sql('fl','select status,status_message from documents'))
        check('viewer cannot download it', httpx.get(f'{FL}/api/v1/documents/{doc}/file',headers=viewer).status_code==404)
        key=sql('fl','select storage_key from documents where id=%s',doc)[0][0]
        head=s3.head_object(Bucket='docs',Key=key); check('object stored with server-side encryption', head.get('ServerSideEncryption')=='AES256', head.get('ServerSideEncryption'))
        stop('fortline'); start('fortline',[fpy,'scripts/start_api.py'],F,fenv); wait(lambda: httpx.get(FL+'/ready').status_code==200)
        check('download survives API restart', download(doc).content==data)
        os.killpg(procs['s3'].pid,signal.SIGSTOP)
        try: r=download(doc); check('storage outage returns 503', r.status_code==503, r.status_code)
        finally: os.killpg(procs['s3'].pid,signal.SIGCONT)
        check('download recovers after outage', wait(lambda: download(doc).content==data, 60, 3))
        bad=pdf('x')+b'\nMARITERA-TEST-MALWARE\n'
        wait(lambda: subprocess.run(['bash','-c','</dev/tcp/127.0.0.1/3311']).returncode==0,60)
        r=upload(bad,'bad.pdf'); check('real clamd rejects a matching file', r.status_code==422 and 'malware_detected' in r.text, r.text[:160])
        stop('clamd'); r=upload(pdf('clean two'),'c.pdf'); check('upload fails closed when clamd is down', r.status_code==503, r.status_code)

        # ---- backup / restore
        r=sh(f'PGPASSWORD=nexus pg_dump -h 127.0.0.1 -U nexus -Fc fl -f {E}/fl.dump'); check('pg_dump', r.returncode==0, r.stderr[:200])
        backup={o['Key']:s3.get_object(Bucket='docs',Key=o['Key'])['Body'].read() for o in s3.list_objects_v2(Bucket='docs')['Contents']}
        counts=sql('fl','select (select count(*) from documents),(select count(*) from portline_jobs),(select count(*) from inbound_events)')
        stop('fortline')
        for k in backup: s3.delete_object(Bucket='docs',Key=k)
        sql('postgres','drop database fl with (force)'); sql('postgres','create database fl owner nexus')
        r=sh(f'PGPASSWORD=nexus pg_restore -h 127.0.0.1 -U nexus -d fl --no-owner {E}/fl.dump'); check('pg_restore', r.returncode==0, r.stderr[:200])
        for k,v in backup.items(): s3.put_object(Bucket='docs',Key=k,Body=v,ServerSideEncryption='AES256')
        start('fortline',[fpy,'scripts/start_api.py'],F,fenv); check('api starts on restored data', wait(lambda: httpx.get(FL+'/ready').status_code==200))
        check('row counts match after restore', sql('fl','select (select count(*) from documents),(select count(*) from portline_jobs),(select count(*) from inbound_events)')==counts, counts)
        check('restored document matches', download(doc).content==data)
        r=subprocess.run([fpy,'scripts/reconcile_storage.py'],cwd=F,env={**os.environ,**fenv,'PYTHONPATH':F},capture_output=True,text=True)
        check('reconcile reports no missing objects', r.returncode==0, r.stdout[-250:]+r.stderr[-300:])

        # ---- database interruption
        sh('pg_ctlcluster 16 main stop -m fast')
        check('readiness fails while database is down', wait(lambda: httpx.get(FL+'/ready',timeout=20).status_code==503, 30))
        time.sleep(5); sh('pg_ctlcluster 16 main start')
        check('readiness recovers without restart', wait(lambda: httpx.get(FL+'/ready').status_code==200, 60))
        stop('fortline'); 
        start('clamd',['clamd','-c',E+'/clamd.conf'],E); wait(lambda: subprocess.run(['bash','-c','</dev/tcp/127.0.0.1/3311']).returncode==0,60)
        start('fortline',[fpy,'scripts/start_api.py'],F,fenv); wait(lambda: httpx.get(FL+'/ready').status_code==200)
        sh('pg_ctlcluster 16 main stop -m fast'); time.sleep(4); sh('pg_ctlcluster 16 main start'); wait(lambda: httpx.get(FL+'/ready').status_code==200)
        d3=upload(pdf('after database interruption'),'d.pdf').json().get('id')
        check('background worker still processes after database interruption', d3 and wait(lambda: sql('fl','select 1 from documents where id=%s and status=%s',d3,'parsed'),60))
        logs=open(E+'/fortline.log').read()
        check('no configured secret appears in API logs', not any(s in logs for s in (KEY,INS,WHS,WHK,'E2e-admin-pass-123',fenv['JWT_SECRET_KEY'])))
finally:
    for n in list(procs): stop(n, signal.SIGKILL)
    print(f'\n{sum(o for _,o in results)}/{len(results)} checks passed')
