"""Cache-first land, internal floor, strata lot and unspecified advertised area evidence.
Never assign a shared parcel to an individual strata dwelling. No new building-year work.
"""
import json,sqlite3,re,math,pathlib,datetime,hashlib,collections,time
from contextlib import closing
from listing_facts import address_key
from nsw_official_parcels import LOT,arc
ROOT=pathlib.Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
DATA=ROOT/'data/search_twice_weekly'
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_size_observations(dwelling_key TEXT,field TEXT,value_m2 REAL,source TEXT,observed_on TEXT,basis TEXT,reference TEXT,fingerprint TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS monitor_size_evidence_quarantine(fingerprint TEXT PRIMARY KEY,quarantined_at TEXT,reason TEXT,payload TEXT);
CREATE TABLE IF NOT EXISTS monitor_parcel_area_cache(lot_id TEXT PRIMARY KEY,object_id INTEGER,status TEXT NOT NULL,area_m2 REAL,checked_at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_property_size(dwelling_key TEXT PRIMARY KEY,address TEXT,land_m2 REAL,floor_m2 REAL,strata_lot_m2 REAL,advertised_area_m2 REAL,status TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_size_address_attempts(dwelling_key TEXT PRIMARY KEY,status TEXT NOT NULL,payload TEXT NOT NULL,checked_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_size_source_attempts(dwelling_key TEXT,source TEXT,checked_on TEXT,status TEXT,payload TEXT,PRIMARY KEY(dwelling_key,source));
CREATE TABLE IF NOT EXISTS monitor_listing_size(run_at TEXT,listing_id TEXT,dwelling_key TEXT,status TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_at,listing_id));
"""
FIELDS=('land','floor','strata_lot','advertised_area','historical_area')
def connect():
 c=sqlite3.connect(DB,timeout=30);c.executescript(SCHEMA);return c
def now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def read(p):return json.loads(p.read_text())
def number(v):
 try:
  x=float(str(v).replace(',',''));return round(x,1) if math.isfinite(x) and 5<=x<=1000000 else None
 except (ValueError,TypeError):return None
def add(c,a,field,v,source,basis,reference,date=None):
 v=number(v)
 if not v:return
 k=address_key(a);sig=hashlib.sha256(json.dumps([k,field,v,source,basis,reference],sort_keys=True).encode()).hexdigest()
 c.execute('INSERT OR IGNORE INTO monitor_size_observations VALUES(?,?,?,?,?,?,?,?)',(k,field,v,source,date or now(),basis,reference,sig))
def parse_area(s):
 m=re.search(r'([\d,]+(?:\.\d+)?)\s*(?:m²|m2\b|sqm\b|sq\.?\s*m\b|square metres\b|square meters\b)',str(s or ''),re.I)
 return number(m[1]) if m else None
def text_areas(text):
 # Require explicit semantics; don't treat a room size, garden, building complex or total as floor area.
 units=r'([\d,]+(?:\.\d+)?)\s*(?:m²|m2\b|sqm\b|sq\.?\s*m\b|square metres\b|square meters\b)'
 labels={'land':r'(?:land size|land area|block size|lot size|land on title|land of|parcel of land)','floor':r'(?:internal floor area|internal area|internal living area|internal living space|internal size|living area|living space|floor area|floor size)','strata_lot':r'(?:strata lot area|strata lot size|total area on title)'}
 for field,label in labels.items():
  for pat in (label+r'\s*(?:of|is|:|approx\.?|approximately|circa|~|\()?[ ]*'+units,units+r'\s*(?:\(?approx\.?\)?\s*)?(?:of\s+)?'+label):
   for m in re.finditer(pat,text or '',re.I):
    if v:=number(m[1]):yield field,v
def parcel_candidates(d):
 a=d['address'];street=a.split(',')[0]
 # Units, multi-address/range advertisements, and a known strata scheme are not standalone land.
 if '/' in street or not re.match(r'^\d+[A-Za-z]?\s+',street):return []
 sp=(d.get('market') or {}).get('strata_plan') or {}
 if str(sp.get('plan','')).upper().startswith('SP'):return []
 out={}
 for n in d.get('notes',[]):
  if n['check']!='parcel' or not isinstance(n.get('summary'),dict):continue
  q=n['summary'];lots=q.get('cadastre_parcels',[])
  if q.get('verification')!='ADDRESS_POINT_MATCHED__CADASTRE_PARCELS_FOUND' or len(lots)!=1:continue
  lot=lots[0];lid=lot.get('lotidstring')
  if not lid or not str(lot.get('planlabel','')).startswith('DP'):continue
  if address_key(q.get('address'))!=address_key(a):continue
  out[lid]=lot
 return list(out.values()) if len(out)==1 else []
def geometry_area(g):
 # MGA2020 Zone 56 (metres), use translated coordinates to reduce numerical cancellation.
 total=0
 for ring in g.get('rings',[]):
  if len(ring)<4 or ring[0]!=ring[-1]:return None
  x0,y0=ring[0][:2]
  total+=sum((a[0]-x0)*(b[1]-y0)-(b[0]-x0)*(a[1]-y0) for a,b in zip(ring,ring[1:]))/2
 return number(abs(total))
def fetch_geometry(lots):
 # Batch unique official object IDs; require the returned lot identifier to match.
 with closing(connect()) as c,c:
  have={x[0] for x in c.execute('SELECT lot_id FROM monitor_parcel_area_cache')}
  todo={x['lotidstring']:x for x in lots if x.get('cadastre_object_id') and x['lotidstring'] not in have}
 print('geometry missing unique lots',len(todo),flush=True)
 byid={int(x['cadastre_object_id']):lid for lid,x in todo.items()}
 ids=list(byid)
 for i in range(0,len(ids),40):
  group=ids[i:i+40]
  try:
   r=arc(LOT,{'objectIds':','.join(map(str,group)),'outFields':'OBJECTID,lotnumber,planlabel,lotidstring,planlotarea,planlotareaunits','returnGeometry':'true','outSR':'7856'})
   if r.get('spatialReference',{}).get('wkid')!=7856 or r.get('exceededTransferLimit'):raise ValueError('Unexpected spatial reference or incomplete batch')
   matches={}
   for f in r.get('features',[]):
    at=f['attributes'];oid=at['OBJECTID'];lid=byid.get(oid)
    if lid and lid==at.get('lotidstring') and str(at.get('planlabel','')).startswith('DP'):matches[lid]=f
   with closing(connect()) as c,c:
    for oid in group:
     lid=byid[oid];f=matches.get(lid);v=geometry_area(f.get('geometry',{})) if f else None
     c.execute('INSERT OR REPLACE INTO monitor_parcel_area_cache VALUES(?,?,?,?,?,?)',(lid,oid,'MAPPED_ESTIMATE' if v else 'NO_VERIFIED_GEOMETRY',v,now(),json.dumps(f or {})))
   print('geometry batch',i//40+1,'matched',len(matches),'valid',sum(bool(geometry_area(f.get('geometry',{}))) for f in matches.values()),flush=True)
  except Exception as e:
   print('geometry batch unavailable',type(e).__name__,str(e)[:140],flush=True)
   # Record the failed attempt; no blind retries.
   with closing(connect()) as c,c:
    for oid in group:c.execute('INSERT OR IGNORE INTO monitor_parcel_area_cache VALUES(?,?,?,?,?,?)',(byid[oid],oid,'UNAVAILABLE',None,now(),json.dumps({'error':str(e)[:200]})))
  time.sleep(.4)
def collect_local(c,d):
 a=d['address'];k=address_key(a);lots=parcel_candidates(d)
 for lot in lots:
  lid=lot['lotidstring'];v=lot.get('planlotarea')
  if lot.get('planlotareaunits')=='Meters' and number(v):add(c,a,'land',v,'NSW Spatial Services','Official plan lot area, not registered title certification',LOT+' lot '+lid)
  else:
   r=c.execute('SELECT status,area_m2 FROM monitor_parcel_area_cache WHERE lot_id=?',(lid,)).fetchone()
   if r and r[1]:add(c,a,'land',r[1],'NSW Spatial Services','Approximate mapped DP parcel area (MGA2020 Zone 56); not survey-certified',LOT+' lot '+lid)
 for q in d.get('campaigns',[]):
  lid=q['listing_id'];p=DATA/'details'/f'{lid}.json'
  for field in ('land','floor'):
   if number(q.get(field+'_m2')):add(c,a,field,q[field+'_m2'],'REA search card','Explicitly labelled advertised '+field+' area',q.get('url') or lid)
  if not p.exists():continue
  det=read(p)
  if str(det.get('listing_id'))!=str(lid):continue
  url=det.get('url') or q.get('url') or str(p)
  # Old scraper extracted first area token; no semantic assumption.
  if v:=parse_area(det.get('land_size_text')):add(c,a,'advertised_area',v,'REA cached listing','Unlabelled advertised area; land vs floor not established',url,det.get('read_at'))
  for field,v in text_areas(det.get('description') or det.get('description_excerpt','')):
   if field=='land' and '/' in a.split(',')[0]:basis='Agent-reported land area for exact unit; private title scope unverified'
   else:basis='Agent-reported explicit '+field+' area'
   add(c,a,field,v,'REA cached listing',basis,url,det.get('read_at'))
 # Registered-sale mirror: preserve exact-unit historical area separately, never promote to current floor/land.
 from property_incremental import own_sales
 for o in own_sales(a):
  if number(o.get('area_m2')):
   add(c,a,'historical_area',o['area_m2'],'NSW Valuer General sales mirror','Historical registered-sale area; '+('strata lot area scope unverified' if o.get('strata') else 'historical parcel, current title unverified'),'data/search_twice_weekly/vg_sales.sqlite; contract '+o['contract'],o['contract'])
 # A targeted exact-address cadastral recheck can add a new independently verified parcel.
 r=c.execute('SELECT status,payload FROM monitor_size_address_attempts WHERE dwelling_key=?',(k,)).fetchone()
 if r and r[0]=='MATCHED':
  x=json.loads(r[1]);l=x['lot'];lid=l['lotidstring']
  if l.get('planlotareaunits')=='Meters' and number(l.get('planlotarea')):
   add(c,a,'land',l['planlotarea'],'NSW Spatial Services','Official plan lot area; exact normalized address match, not title certification',LOT+' lot '+lid)
  elif v:=x.get('area_m2'):
   add(c,a,'land',v,'NSW Spatial Services','Approximate mapped DP parcel area (MGA2020 Zone 56); not survey-certified',LOT+' lot '+lid)
def assess(c,a):
 rows=[dict(zip(('field','value_m2','source','observed_on','basis','reference'),r)) for r in c.execute('SELECT field,value_m2,source,observed_on,basis,reference FROM monitor_size_observations WHERE dwelling_key=? AND NOT EXISTS (SELECT 1 FROM monitor_size_evidence_quarantine q WHERE q.fingerprint=monitor_size_observations.fingerprint) ORDER BY observed_on DESC',(address_key(a),))]
 q={'standard':'PROPERTY_SIZE_M2_V1','observations':rows}
 for f in FIELDS:
  rs=[r for r in rows if r['field']==f];v=None;status='UNAVAILABLE';basis=None;ref=None
  if rs:
   # Prefer plan over geometry over reported. Conflicting material values remain flagged.
   rs.sort(key=lambda r:0 if r['basis'].startswith('Official plan') else 1 if r['basis'].startswith('Approximate mapped') else 2)
   v=rs[0]['value_m2'];basis=rs[0]['basis'];ref=rs[0]['reference'];status='AVAILABLE'
   if f!='historical_area' and any(abs(r['value_m2']-v)>max(10,v*.05) for r in rs):status='CONFLICT_REVIEW'
  q[f]=dict(m2=v,basis=basis,reference=ref,status=status)
 q['status']='AVAILABLE' if any(q[f]['m2'] for f in ('land','floor','strata_lot')) else 'ADVERTISED_UNCLASSIFIED' if q['advertised_area']['m2'] else 'HISTORICAL_ONLY' if q['historical_area']['m2'] else 'UNAVAILABLE'
 attempts=[dict(source=src,checked_on=day,status=status) for src,day,status in c.execute("SELECT source,checked_on,status FROM monitor_size_source_attempts WHERE dwelling_key=? AND source IN ('REA_NATIVE_BRAVE_SIZE','REA_CACHED_FULL_PAGE_SIZE','OWNER_MANUAL_REA_SIZE')",(address_key(a),))]
 q['rea_size_attempts']=attempts
 statuses={r['status'] for r in attempts}
 if statuses & {'SIZE_CLUE','SIZE_CONFIRMED'}:state='SIZE_FOUND'
 elif 'SIZE_CLUE_PENDING_REVIEW' in statuses:state='MEASUREMENT_REVIEW_PENDING'
 elif statuses & {'NO_SIZE_VISIBLE','NO_SIZE_IN_EXISTING_CACHED_TEXT'}:state='CHECKED_NOT_AVAILABLE'
 elif attempts:state='ATTEMPT_INCOMPLETE'
 else:state='NOT_CHECKED'
 q['rea_size_review_status']=state
 q['size_availability']='AVAILABLE' if q['status']=='AVAILABLE' else 'ADVERTISED_UNCLASSIFIED' if q['status']=='ADVERTISED_UNCLASSIFIED' else 'HISTORICAL_ONLY' if q['status']=='HISTORICAL_ONLY' else 'CHECKED_NOT_AVAILABLE' if state=='CHECKED_NOT_AVAILABLE' else 'NOT_CHECKED' if state=='NOT_CHECKED' else 'REVIEW_PENDING'
 return q
def store(c,a,q):
 c.execute('INSERT OR REPLACE INTO monitor_property_size VALUES(?,?,?,?,?,?,?,?)',(address_key(a),a,*(q[f]['m2'] for f in FIELDS[:4]),q['status'],json.dumps(q)))
def current_review():
 with closing(sqlite3.connect(DB)) as c:rid=c.execute("SELECT value FROM monitor_state WHERE name='published_review_id'").fetchone()[0]
 return read(ROOT/'reports/housing_reviews'/rid/'review.json')
def recheck_abbreviations(ds):
 from nsw_official_parcels import query
 expansions={'cres':'Crescent','st':'Street','dr':'Drive','rd':'Road','ave':'Avenue','pl':'Place','ct':'Court','cl':'Close','blvd':'Boulevard','cct':'Circuit','pde':'Parade','gld':'Glade','tce':'Terrace'}
 with closing(connect()) as c:
  done={r[0] for r in c.execute('SELECT dwelling_key FROM monitor_size_address_attempts')}
  known={r[0] for r in c.execute('SELECT dwelling_key FROM monitor_property_size WHERE land_m2 IS NOT NULL')}
 todo=[]
 for d in ds:
  a=d['address'];key=address_key(a);street,sep,sub=a.partition(',')
  if key in done or key in known or d['category']!='house' or not re.match(r'^\d+[A-Za-z]?\s+',street) or '/' in street or '&' in street or '(' in a or (d['market'].get('strata_plan') or {}).get('plan'):continue
  tail=street.split()[-1].lower().rstrip('.')
  if tail not in expansions:continue
  b=' '.join(street.split()[:-1]+[expansions[tail]])+','+sub
  if address_key(b)!=key and tail not in ('cl','blvd','cct','tce','gld'):continue
  todo.append((a,b))
 print('abbreviation-only rechecks',len(todo),flush=True)
 for a,b in todo:
  result={};status='NO_MATCH'
  try:
   r=query(b);lots=r.get('cadastre_parcels',[])
   if r.get('verification')=='ADDRESS_POINT_MATCHED__CADASTRE_PARCELS_FOUND' and len(lots)==1 and str(lots[0].get('planlabel','')).startswith('DP'):
    l=lots[0];result={'lot':l,'official_address':r.get('official_address'),'expanded_address':b};status='MATCHED'
    if not (l.get('planlotareaunits')=='Meters' and number(l.get('planlotarea'))):
     fetch_geometry([l])
     with closing(connect()) as c:
      v=c.execute('SELECT area_m2 FROM monitor_parcel_area_cache WHERE lot_id=?',(l['lotidstring'],)).fetchone()
     result['area_m2']=v[0] if v else None
  except Exception as e:status='UNAVAILABLE';result={'error':str(e)[:200]}
  with closing(connect()) as c,c:c.execute('INSERT OR REPLACE INTO monitor_size_address_attempts VALUES(?,?,?,?)',(address_key(a),status,json.dumps(result),now()))
  print('size address recheck',a,status,flush=True);time.sleep(.4)
def backfill():
 d=current_review();ds=list(d['dossiers'].values());lots=[]
 for x in ds:
  lots.extend(l for l in parcel_candidates(x) if not (l.get('planlotareaunits')=='Meters' and number(l.get('planlotarea'))))
 fetch_geometry(lots)
 recheck_abbreviations(ds)
 from property_incremental import own_sales
 for x in ds:own_sales(x['address'])
 with closing(connect()) as c,c:
  for x in ds:
   a=x['address'];collect_local(c,x);q=assess(c,a);store(c,a,q)
  # Known explicit third-party land measurements only from exact previously reviewed property records.
  addresses={address_key(x['address']):x['address'] for x in ds}
  for name in ['cross_source_evidence_20261117.json','attached_dwelling_evidence.json']:
   p=ROOT/'data'/name;src=read(p)
   for r in src.get('properties',src.get('rows',[])):
    a=addresses.get(address_key(r.get('address')))
    if not a:continue
    for field,k in [('land','land_m2'),('floor','floor_m2'),('strata_lot','strata_lot_m2')]:
     if number(r.get(k)):add(c,a,field,r[k],'Prior exact-address research','Reported '+field+' area; title/scope unverified',str(p.relative_to(ROOT)))
  for x in ds:
   a=x['address'];store(c,a,assess(c,a))
  print('SIZE BACKFILL',c.execute('SELECT status,count(*) FROM monitor_property_size GROUP BY status').fetchall(),flush=True)
  print('land floor strata advertised',c.execute('SELECT count(land_m2),count(floor_m2),count(strata_lot_m2),count(advertised_area_m2) FROM monitor_property_size').fetchone(),flush=True)
def for_dossier(d):
 # Local report generation is offline. New parcel plan values are automatically ingested; geometry stage is separate.
 from property_incremental import own_sales
 own_sales(d['address'])
 with closing(connect()) as c,c:
  collect_local(c,d);q=assess(c,d['address']);store(c,d['address'],q);return q
def sync_listing_sizes(report):
 run=report.get('inventory_run')
 if not run:return
 with closing(connect()) as c,c:
  for d in report['dossiers'].values():
   q=d.get('market',{}).get('property_size') or assess(c,d['address'])
   for camp in d.get('campaigns',[]):c.execute('INSERT OR REPLACE INTO monitor_listing_size VALUES(?,?,?,?,?)',(run,camp['listing_id'],address_key(d['address']),q['status'],json.dumps(q)))
  # All eligible campaigns receive a disposition, including unresolved identity rows.
  for lid,a in c.execute("SELECT listing_id,address FROM monitor_intake_gate WHERE run_at=? AND eligible=1",(run,)).fetchall():
   c.execute('INSERT OR IGNORE INTO monitor_listing_size VALUES(?,?,?,?,?)',(run,lid,address_key(a),'IDENTITY_REVIEW',json.dumps({'status':'IDENTITY_REVIEW','reason':'No resolved exact dwelling; area withheld'})))

def pending_geometry():
 # From new official checks already cached this run. No repeated geometry fetch for known parcel IDs.
 from property_incremental import plan
 cards,_=plan();cache=read(DATA/'framework_checks.json');lots=[]
 for x in cards:
  if x['_work_lane']=='IDENTITY_REVIEW':continue
  d=dict(address=x['address'],notes=cache.get(x['address'],{}).get('notes',[]),market={})
  # For attached property types without slash, only accept DP where no existing SP evidence.
  import building_age as a
  with a.connect() as c:sp=a.assess(a.records(c,x['address']),x.get('property_type') or '',x['address']).get('strata_age_proxy') or {}
  from twice_weekly import strata_register
  sr=strata_register.cached(x['address']) or {}
  if sp.get('plan') or sr.get('plan'):d['market']['strata_plan']={'plan':sp.get('plan') or sr.get('plan')}
  lots.extend(l for l in parcel_candidates(d) if not(l.get('planlotareaunits')=='Meters' and number(l.get('planlotarea'))))
 fetch_geometry(lots)
if __name__=='__main__':
 import sys
 if '--new' in sys.argv:pending_geometry()
 else:backfill()
