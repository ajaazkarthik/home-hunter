"""Conservative official development/street-address recovery; not unit/title clearance."""
import re,json,sqlite3,gzip,collections,datetime,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from listing_facts import address_key
import official_site_address_recovery as ar
import official_site_context as site
ROOT=Path(__file__).resolve().parent; DB=site.DB
TABLE='monitor_address_scope_recovery'
def forms(a):
 # Keep street and suburb intact, including verified alternate locality annotations.
 a=re.sub(r'\s+',' ',a.strip());front,sep,sub=a.rpartition(',')
 if not sep:return {},set()
 front=front.strip();sub=sub.strip()
 locs={sub}
 m=re.search(r'\(([^)]+)\)',front)
 if m:locs.add(m[1]);front=re.sub(r'\s*\([^)]*\)','',front)
 base=front.split('/',1)[-1].strip()
 m=re.match(r'^(\d+[A-Za-z]?(?:\s*(?:-|&)\s*\d+[A-Za-z]?)*)\s+(.+)$',base)
 if not m:return {},set()
 number,street=m.groups()
 nums=[re.sub(r'\s+','',number)]
 if '-' in number or '&' in number:nums+=re.split(r'\s*[-&]\s*',number)
 if re.fullmatch(r'\d+[A-Za-z]',number):nums.append(number[:-1])
 d={}
 for locality in locs:
  for n in nums:
   for st in ar.variants(n+' '+street+' '+locality):
    d[address_key(st)]='PARENT_OR_SITE'
  for st in ar.variants(front+' '+locality):d[address_key(st)]='EXACT_MATCH'
  # spelling variants not asserted as exact without normalized verification
  for n in nums:
   for v in (street.replace('Saint ','St '),street.replace('Boulevarde','Boulevard')):
    for st in ar.variants(n+' '+v+' '+locality):d.setdefault(address_key(st),'PARENT_OR_SITE')
 strings=set()
 # Generate the actual query strings, not normalized keys with spaces around slash.
 for locality in locs:
  for v in [front]+[n+' '+street for n in nums]+[n+' '+street.replace('Saint ','St ').replace('Boulevarde','Boulevard') for n in nums]:
   strings.update(ar.variants(v+' '+locality))
 return d,strings
def load(c):
 if not c.execute("select 1 from sqlite_master where name=?",(TABLE,)).fetchone():return {}
 return {k:json.loads(p) for k,p in c.execute('select dwelling_key,payload from '+TABLE)}
def run():
 with sqlite3.connect(DB) as c:
  state=dict(c.execute('select name,value from monitor_state'));rid=state['inventory_review_id'];run=state['current_search_run']
  ds=json.loads(gzip.decompress(c.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(rid,)).fetchone()[0]))['dossiers']
  prior=load(c)
  targets={k:d for k,d in ds.items() if not site.point(d) and k not in prior}
  intake=c.execute("select listing_id,address,price_low,price_high from monitor_intake_gate where run_at=? and reason='NO_USABLE_ADDRESS'",(run,)).fetchall()
  # Reuse all prior official address query documents; no re-fetch of known responses.
  docs=c.execute('select digest,response_gzip from monitor_site_source_documents where source_url=?',(ar.URL,)).fetchall()
 cache=collections.defaultdict(dict)
 def ingest(data,ref):
  if data.get('exceededTransferLimit') or data.get('spatialReference',{}).get('wkid')!=4326:return
  for f in data.get('features',[]):
   a=f.get('attributes',{});g=f.get('geometry',{});k=address_key(a.get('address'))
   if g.get('x') and g.get('y'):cache[k][(g['x'],g['y'])]=dict(official_address=a['address'],xy=[g['x'],g['y']],gurasid=a.get('gurasid'),receipt=ref)
 for h,z in docs:ingest(json.loads(gzip.decompress(z)),h)
 for p in (ROOT/'data/building_age_unit_points').glob('*.json'):
  try:ingest(json.loads(p.read_bytes()),str(p.relative_to(ROOT)))
  except Exception:pass
 spec={k:forms(d['address']) for k,d in targets.items()}
 def result(k):
  options=spec[k][0];exact=[];parent=[]
  for a,scope in options.items():
   for z in cache.get(a,{}).values():
    (exact if scope=='EXACT_MATCH' and a==k else parent).append(z)
  exact={tuple(z['xy']):z for z in exact};parent={tuple(z['xy']):z for z in parent}
  if len(exact)==1:return dict(status='EXACT_ADDRESS_POINT',point=next(iter(exact.values())),matches=list(exact.values()))
  # Prefer exact parent range over endpoints, never assert exact unit/title.
  matches=list(parent.values())+list(exact.values())
  if not matches:return dict(status='LOCATION_UNVERIFIED',matches=[])
  import hazard_rail as rail
  spread=max((rail.distance(x['xy'][1],x['xy'][0],y['xy'][1],y['xy'][0]) for x in matches for y in matches),default=0)
  if spread>.12:return dict(status='AMBIGUOUS_LOCATION',matches=matches,spread_km=spread)
  base=targets[k]['address'].split('/',1)[-1]
  chosen=next((z for z in matches if address_key(z['official_address'])==address_key(base)),matches[0])
  return dict(status='DEVELOPMENT_OR_STREET_NUMBER_MATCH',point=chosen,matches=matches,spread_km=spread)
 todo=[k for k in targets if result(k)['status'] in ('LOCATION_UNVERIFIED','AMBIGUOUS_LOCATION')]
 groups=[todo[i:i+12] for i in range(0,len(todo),12)]
 def fetch(group):
  strings=set().union(*(spec[k][1] for k in group))
  if not strings:return None
  where='UPPER(address) IN ('+','.join("'"+x.replace("'","''")+"'" for x in sorted(strings))+')'
  try:
   d,h=site.request(ar.URL,dict(where=where,outFields='address,gurasid,housenumber,addresspointtype',returnGeometry='true',outSR=4326,resultRecordCount=1000))
   return d,h
  except Exception as e:print('official batch failed',str(e)[:180],flush=True);return None
 print('targets',len(targets),'local evidence recovered',len(targets)-len(todo),'query batches',len(groups),flush=True)
 # Save cache-backed findings before slower requests; retry unresolved only on explicit new evidence.
 def save(keys,attempted=False):
  rows=[]
  for k in keys:
   z=result(k);z.update(address=targets[k]['address'],source=ar.URL,review=rid,checked_at=site.now(),network_attempted=attempted,scope='Site or street-number location only; unit/title and parcel-level safety not verified' if z['status']=='DEVELOPMENT_OR_STREET_NUMBER_MATCH' else z['status'])
   rows.append((k,z['status'],json.dumps(z)))
  with sqlite3.connect(DB,timeout=30) as c,c:
   c.execute('create table if not exists '+TABLE+'(dwelling_key text primary key,status text,payload text)')
   c.executemany('insert or replace into '+TABLE+' values(?,?,?)',rows)
   for k,st,p in rows:
    if st=='EXACT_ADDRESS_POINT':
     z=json.loads(p);pt=z['point'];ar.put(c,k,'EXACT_MATCH',dict(pt,scope='EXACT_NORMALIZED_ADDRESS_POINT',source=ar.URL))
 save([k for k in targets if k not in todo])
 with ThreadPoolExecutor(max_workers=3) as pool:
  for group,res in zip(groups,pool.map(fetch,groups)):
   if res:ingest(*res)
   save(group,True);print('batch',len(group),'statuses',dict(collections.Counter(result(k)['status'] for k in group)),flush=True)
 with sqlite3.connect(DB) as c:
  allr=load(c)
  report={'review':rid,'inventory_run':run,'results':{k:v for k,v in allr.items() if k in ds},'intake_unusable_count':len(intake),'intake_reasons':dict(collections.Counter('Withheld address' if 'address available on request' in (a or '').lower() else 'Lot/proposed address' if (a or '').lower().startswith('lot ') else 'Other incomplete address' for _,a,_,_ in intake))}
 (ROOT/'reports/address_scope_recovery_20261215.json').write_text(json.dumps(report,indent=2))
 print('FINAL',collections.Counter(x['status'] for x in report['results'].values()),report['intake_reasons'],flush=True)
if __name__=='__main__':run()
