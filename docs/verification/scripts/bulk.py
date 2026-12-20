import httpx, uuid, time
PL='http://127.0.0.1:8101'
t=httpx.post(PL+'/auth/login',json={'email':'admin@portline.demo','password':'AdminDemo!2026'}).json()
h={'Authorization':'Bearer '+t.get('access_token',t.get('access',''))}
ok=bad=0
with httpx.Client(headers=h,timeout=30) as c:
    for i in range(520):
        r=c.post(PL+'/jobs',json={'customer_name':'Bulk','type':'Export','origin':'A','destination':'B','port':'JNPT'},headers={'Idempotency-Key':str(uuid.uuid4())})
        if r.status_code<300: ok+=1
        else:
            bad+=1
            if r.status_code==429: time.sleep(int(r.headers.get('Retry-After','5'))); 
print('created',ok,'failed',bad)
