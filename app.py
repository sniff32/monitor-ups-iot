import os, math, time, secrets, threading
from datetime import datetime, timezone
from flask import Flask, render_template, request, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
lock = threading.RLock()
users = {'dayala@gmail.com': {'password': generate_password_hash(os.getenv('DEMO_PASSWORD','123456789')), 'admin': True, 'org': None}}
tokens = {}
catalog = {'organizations': [{'id':'demo','name':'Cliente demostración','business_description':'Datos simulados'}], 'projects':[{'id':'demo','organization_id':'demo','name':'Proyecto UPS'}], 'members':[], 'devices':[{'device_id':f'UPS-{i:03}','project_id':'demo','display_name':f'UPS {i:02}','description':'Equipo simulado'} for i in range(1,5)] + [{'device_id':'102026568942','project_id':'demo','display_name':'102026568942','description':'Equipo simulado - red estable'}]}
def user():
    return users.get(tokens.get(request.headers.get('Authorization','').removeprefix('Bearer ')))
@app.get('/')
def index():
    return render_template('index.html',supabase_url='',supabase_publishable_key='',configuration_error='')
@app.get('/health')
def health():
    return jsonify(ok=True,mode='simulation')
@app.post('/api/demo/login')
def login():
    d=request.get_json(); email=d.get('email','').lower(); u=users.get(email)
    if not u or not check_password_hash(u['password'],d.get('password','')):
        return jsonify(error='Credenciales incorrectas'),401
    token=secrets.token_urlsafe(32); tokens[token]=email
    return jsonify(access_token=token,user={'email':email})
@app.post('/api/demo/logout')
def logout():
    tokens.pop(request.headers.get('Authorization','').removeprefix('Bearer '),None)
    return jsonify(ok=True)
@app.get('/api/demo/session')
def session():
    u=user()
    return jsonify(ok=True) if u else (jsonify(error='Sesión inválida'),401)
@app.post('/api/demo/rpc/<name>')
def rpc(name):
    u=user()
    if not u: return jsonify(error='Sin sesión'),401
    d=request.get_json() or {}
    with lock:
        projects=[dict(p,devices=[v for v in catalog['devices'] if v['project_id']==p['id']]) for p in catalog['projects'] if u['admin'] or p['organization_id']==u['org']]
        if name=='get_my_workspace': return jsonify(is_platform_admin=u['admin'],projects=projects)
        if name=='client_update_device_name':
            for p in projects:
                for v in p['devices']:
                    if v['device_id']==d.get('p_device_id'): v['display_name']=d.get('p_display_name'); return jsonify(ok=True)
        if not u['admin']: return jsonify(error='Acceso denegado'),403
        if name=='admin_get_catalog': return jsonify(catalog)
        if name=='admin_update_client':
            for o in catalog['organizations']:
                if o['id']==d.get('p_organization_id'): o.update(name=d.get('p_name'),business_description=d.get('p_business_description'))
        elif name=='admin_save_device':
            v=next((v for v in catalog['devices'] if v['device_id']==d.get('p_device_id')),None)
            if v is None:
                v={'device_id':d.get('p_device_id')}; catalog['devices'].append(v)
            v.update(project_id=d.get('p_project_id') or None,display_name=d.get('p_display_name'),description=d.get('p_description'))
        elif name=='admin_unassign_device':
            for v in catalog['devices']:
                if v['device_id']==d.get('p_device_id'): v['project_id']=None
        else: return jsonify(error='Operación desconocida'),400
        return jsonify(ok=True)
@app.post('/api/admin/clients')
def create_client():
    u=user()
    if not u or not u['admin']: return jsonify(error='Acceso denegado'),403
    d=request.get_json(); email=d['email'].lower()
    with lock:
        if email in users: return jsonify(error='Correo existente'),409
        oid=secrets.token_hex(8)
        users[email]={'password':generate_password_hash(d['password']),'admin':False,'org':oid}
        catalog['organizations'].append(dict(id=oid,name=d['company_name'],business_description=d.get('business_description','')))
        catalog['projects'].append(dict(id=oid,organization_id=oid,name=d['company_name']))
        catalog['members'].append(dict(organization_id=oid,email=email,display_name=d.get('display_name'),role='client'))
    return jsonify(ok=True)
@app.get('/api/demo/telemetry')
def telemetry():
    u=user()
    if not u: return jsonify(error='Sin sesión'),401
    with lock:
        ids={p['id'] for p in catalog['projects'] if p['organization_id']==u['org']}
        devices=[v.copy() for v in catalog['devices'] if u['admin'] or v['project_id'] in ids]
    now=int(time.time()//5); rows=[]
    for j in range(1250):
        t=now-j
        for i,v in enumerate(devices):
            phase=t/15+i*2; outage=(t+i*37)%240<12
            stable=v['device_id']=='102026568942'
            abnormal=v['device_id']=='UPS-004'
            if stable: outage=False
            if abnormal: outage=t%180<65
            rows.append(dict(id=f"{v['device_id']}-{t}",device_id=v['device_id'],sequence=t,received_at=datetime.fromtimestamp(t*5,timezone.utc).isoformat(),status='ON_BATTERY' if outage else 'ONLINE',input_voltage=0 if outage else round(127+(0.15 if stable else 19 if abnormal else 3)*math.sin(phase),1),output_voltage=round(120+(0.08 if stable else 7 if abnormal else 1)*math.sin(phase),1),battery_voltage=round(27.2+0.02*math.sin(phase/80) if stable else (25.8-5.5*(t%180)/65 if outage else 25.8-5.5*(180-t%180)/115) if abnormal else 25.5+math.sin(phase/4)-(2 if outage else 0),2),load_percent=round(32+0.3*math.sin(phase/20) if stable else 91+8*math.sin(phase/3) if abnormal else 45+20*math.sin(phase/3),1),temperature_c=round(26+0.2*math.sin(phase/30) if stable else 48+7*math.sin(phase/5) if abnormal else 29+3*math.sin(phase/5),1),frequency=60,alarm=int(outage or abnormal)))
    start=max(0,int(request.args.get('start',0))); end=min(start+1000,int(request.args.get('end',999))+1)
    return jsonify(rows[start:end])
