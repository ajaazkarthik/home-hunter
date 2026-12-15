"""Watch an explicitly authorized local drop folder for legitimate first-party email export JSON."""
import hashlib,json,pathlib
from import_rea_alerts import merge
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';DROP=D/'authorized_alert_email_drops';DROP.mkdir(exist_ok=True)
state=D/'alert_import_receipts.json';done=json.loads(state.read_text()) if state.exists() else {}
n=0;errors=[]
for p in sorted(DROP.glob('*.json')):
 try:
  raw=p.read_bytes()
  if len(raw)>18_000_000:raise ValueError('oversize')
  digest=hashlib.sha256(raw).hexdigest()
  if digest in done:continue
  d=json.loads(raw)
  if d.get('permission')!='OWNER_AUTHORIZED_FIRST_PARTY_ALERT_EXPORT' or not isinstance(d.get('emails'),list):raise ValueError('missing authorization or emails')
  merge(d['emails']);done[digest]={'file':p.name,'messages':len(d['emails'])};n+=1
  tmp=state.with_suffix('.tmp');tmp.write_text(json.dumps(done,indent=2));tmp.replace(state)
 except Exception as e:errors.append(p.name+': '+type(e).__name__)
print('ALERT_DROPS imported',n,'prior receipts',len(done),'errors',errors,'unattended Gmail connector not configured',flush=True)
if errors:raise SystemExit(1)
