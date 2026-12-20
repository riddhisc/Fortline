import httpx, uuid, time
PL='http://127.0.0.1:8101'
t=httpx.post(PL+'/auth/login',json={'email':'admin@portline.demo','password':'AdminDemo!2026'}).json()
h={'Authorization':'Bearer '+t.get('access_token',t.get('access',''))}
def call(m,p,b=None): return httpx.request(m,PL+p,json=b,headers={**h,'Idempotency-Key':str(uuid.uuid4())},timeout=30)
job=call('POST','/jobs',{'customer_name':'Browser Exports','type':'Export','origin':'Nashik','destination':'Nhava Sheva','port':'JNPT','container_no':'MSKU1234565'}).json()['job_ref']
tr=call('GET','/trucks/available').json()[0]['id']; call('POST',f'/jobs/{job}/assign-truck',{'truck_id':tr,'force':True})
for t_,p in [('truck.departed_pickup',{'container_no':'MSKU1234565','location':'Nashik'}),('road_leg.delayed',{'reason':'traffic'}),('container.gated_in_port',{'container_no':'MSKU1234565','port_node':'JNPT'}),('delivery.completed',{'delivered_at':'2026-12-17T10:00:00Z','received_by':'Gate clerk'})]:
    call('POST',f'/jobs/{job}/events',{'type':t_,'source':'driver','payload':p})
print(job)
