import httpx, uuid, json, subprocess
PL,FL='http://127.0.0.1:8101','http://127.0.0.1:8102'
def sql(db,q): return subprocess.run(['su','postgres','-c',f'psql -tA {db} -c "{q}"'],capture_output=True,text=True).stdout.strip()
pt=httpx.post(PL+'/auth/login',json={'email':'admin@portline.demo','password':'AdminDemo!2026'}).json(); ph={'Authorization':'Bearer '+pt.get('access_token',pt.get('access'))}
job=httpx.post(PL+'/jobs',json={'customer_name':'Pickup Co','type':'Import','origin':'JNPT','destination':'Pune','port':'JNPT','container_no':'MSKU1234565'},headers={**ph,'Idempotency-Key':str(uuid.uuid4())}).json()['job_ref']
ft=httpx.post(FL+'/api/v1/auth/login',json={'email':'admin@e2e.local','password':'E2e-admin-pass-123'}).json()['access_token']; fh={'Authorization':'Bearer '+ft}
ref='SHP-PICK-'+uuid.uuid4().hex[:6]
sid=httpx.post(FL+'/api/v1/shipments',headers=fh,json={'shipment_ref':ref,'status':'booked','destination_port':'JNPT','carrier_name':'X'}).json()['id']
sql('fl',f"update shipments set job_ref='{job}', container_no='MSKU1234565' where id='{sid}'")
httpx.post(FL+'/api/v1/exceptions/scan',headers=fh)
ex=[e for e in httpx.get(FL+'/api/v1/exceptions',headers=fh).json() if ref in json.dumps(e)]
print('exception for shipment:',ex[0]['rule_code'] if ex else None)
body={'to_address':'Plot 12, MIDC Chakan, Pune','from_node':'JNPT'}
r1=httpx.post(f"{FL}/api/v1/exceptions/{ex[0]['id']}/request-pickup",json=body,headers=fh,timeout=30); print('first request ->',r1.status_code,r1.text[:160])
r2=httpx.post(f"{FL}/api/v1/exceptions/{ex[0]['id']}/request-pickup",json=body,headers=fh,timeout=30); print('repeat request ->',r2.status_code,r2.text[:120])
print('Portline pickup_requests rows for the job:',sql('pl',f"select count(*) from pickup_requests where job_ref='{job}'"))
print('Portline row:',sql('pl',f"select job_ref,container_no,from_node,to_address,requested_by_system,status from pickup_requests where job_ref='{job}'"))
