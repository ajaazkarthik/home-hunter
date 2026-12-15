"""Local authorised sales-feed intake, no portal access. Undated records never enter sales volumes."""
import json,sqlite3
from pathlib import Path
from urllib.parse import urlparse
import market_liquidity_agent as m
from listing_facts import address_key
from market_context import suburb_of
ROOT=Path(__file__).resolve().parent
DROP=ROOT/'data/authorized_sold_feed_drops'
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_authorized_sold_feed_evidence(
 evidence_id TEXT PRIMARY KEY,dwelling_key TEXT NOT NULL,payload TEXT NOT NULL);"""
def normalize(batch):
 if batch.get('permission')!='AUTHORIZED_SOLD_DATA_FEED' or not str(batch.get('authorization_reference','')).strip() or not str(batch.get('provider','')).strip():raise PermissionError('Documented permission for sold-data retention required')
 observed=m.day(batch.get('observed_on'))
 if not observed or observed>m.now().date():raise ValueError('Invalid observation date')
 if not isinstance(batch.get('sales'),list):raise ValueError('Sales list required')
 out=[]
 for r in batch['sales']:
  a=str(r.get('address','')).strip();kind=m.kind(r.get('kind'))
  source=str(r.get('source','')).strip()
  u=urlparse(source)
  if r.get('status')!='SOLD' or not a or not suburb_of(a) or not kind or u.scheme!='https' or not u.netloc:raise ValueError('Explicit sold status, address, type and HTTPS evidence required')
  sold=m.day(r.get('sold_date'))
  if r.get('sold_date') is not None and (not sold or sold>observed):raise ValueError('Invalid sale date')
  price=r.get('price')
  if price is not None and not m.money(price):raise ValueError('Invalid reported sold price')
  lid=r.get('listing_id')
  if lid is not None and (str(lid)!=m.lid(source) or u.hostname not in ('www.realestate.com.au','realestate.com.au')):raise ValueError('REA campaign identity needs exact REA source URL')
  q=dict(address=a,kind=kind,sold_date=str(sold) if sold else None,price=price,source=source,listing_id=str(lid) if lid else None,observed_on=str(observed),provider=batch['provider'],authorization_reference=batch['authorization_reference'],scope='Authorized provider-reported sale; registration not implied',layout_verified=False,guide_qualified=False)
  for k in ('beds','baths','cars'):
   v=r.get(k)
   if v is not None and (type(v) is not int or not 0<=v<=20):raise ValueError('Invalid '+k)
   q[k]=v
  for k in ('land_m2','building_m2'):
   v=r.get(k)
   if v is not None and (type(v) not in (int,float) or not 0<v<=1000000):raise ValueError('Invalid '+k)
   q[k]=v
  out.append(q)
 return out
def intake(c,drop=DROP):
 c.executescript(SCHEMA+m.SCHEMA)
 counts=dict(files=0,new_source_rows=0,new_dated_rows=0,undated_source_rows=0,rejected_files=[])
 for f in sorted(drop.glob('*.json')):
  counts['files']+=1
  try:
   if f.stat().st_size>10_000_000:raise ValueError('File too large')
   rows=normalize(json.loads(f.read_text()))
  except (ValueError,PermissionError,TypeError,AttributeError,KeyError) as e:
   counts['rejected_files'].append(dict(file=f.name,reason=str(e)));continue
  with c:
   for q in rows:
    k=address_key(q['address']);sig=m.digest(q)
    n=c.execute('insert or ignore into monitor_authorized_sold_feed_evidence values(?,?,?)',(sig,k,m.canonical(q))).rowcount
    counts['new_source_rows']+=n
    if q['sold_date']:
     counts['new_dated_rows']+=c.execute('insert or ignore into monitor_liquidity_sale_evidence values(?,?,?,?)',(sig,k,q['sold_date'],m.canonical(q))).rowcount
 counts['undated_source_rows']=c.execute("select count(*) from monitor_authorized_sold_feed_evidence where json_extract(payload,'$.sold_date') is null").fetchone()[0]
 counts['status']='INPUT_REJECTED' if counts['rejected_files'] else 'NO_AUTHORIZED_FEED_RECEIVED' if not counts['files'] else 'IMPORTED_AUTHORIZED_LOCAL_FEED'
 return counts
