"""Independent public NSW terrain and principal planning evidence.
No private provider reports, REA or third-party browser collection.
Versioned per address/point; raw responses gzip+SHA; no zoning/title clearance.
"""
import collections,concurrent.futures,datetime,fcntl,functools,gzip,hashlib,json,math,pathlib,sqlite3,sys,time,urllib.request,urllib.parse
from contextlib import closing
import property_size as s
from listing_facts import address_key
ROOT=s.ROOT;DB=s.DB
DEM='https://maps.six.nsw.gov.au/arcgis/rest/services/public/NSW_5M_Elevation/ImageServer'
PLANNING='https://mapprod3.environment.nsw.gov.au/arcgis/rest/services/ePlanning/Planning_Portal_Principal_Planning/MapServer'
LAYERS={'zoning':19,'height_control':14,'minimum_lot_size':22,'floor_space_ratio':11,'epi_heritage':16,'state_heritage':221}
VERSION='NSW_SITE_CONTEXT_V1'
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_site_source_documents(digest TEXT PRIMARY KEY,source_url TEXT,retrieved_at TEXT,request_json TEXT,response_gzip BLOB NOT NULL,uncompressed_bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_site_context_evidence(dwelling_key TEXT,field TEXT,version TEXT,point_key TEXT,status TEXT NOT NULL,checked_at TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(dwelling_key,field,version,point_key));
CREATE TABLE IF NOT EXISTS monitor_site_context_current(dwelling_key TEXT,field TEXT,status TEXT,payload TEXT,PRIMARY KEY(dwelling_key,field));
"""
def connect():
 c=sqlite3.connect(DB,timeout=30);c.execute('PRAGMA busy_timeout=30000');c.executescript(SCHEMA);return c
@functools.lru_cache(maxsize=1)
def recovered_points():
 with closing(connect()) as c:
  if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='monitor_site_address_evidence'").fetchone():return {}
  return {k:json.loads(p) for k,p in c.execute("SELECT dwelling_key,payload FROM monitor_site_address_evidence WHERE status='EXACT_MATCH'")}
def point(d):
 ps={}
 for n in d.get('notes',[]):
  p=n.get('summary')
  if n.get('check')=='parcel' and isinstance(p,dict) and p.get('lat') and p.get('lon') and p.get('verification','').startswith('ADDRESS_POINT_MATCHED'):
   if p.get('address') and address_key(p['address'])!=address_key(d['address']):continue
   ps.setdefault((float(p['lon']),float(p['lat'])),set()).add(str(p.get('official_address') or ''))
 if len(ps)!=1:return recovered_points().get(address_key(d['address']))
 xy,labels=next(iter(ps.items()));return dict(xy=xy,official_addresses=sorted(labels),scope='EXACT_NORMALIZED_ADDRESS_POINT' if any(address_key(x)==address_key(d['address']) for x in labels) else 'MATCHED_LOCATION_NOT_UNIT_OR_TITLE_VERIFIED')
def now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def request(url,params):
 params=dict(params,f='json');raw=urllib.parse.urlencode(params).encode();req=urllib.request.Request(url,data=raw,headers={'User-Agent':'NSWFirstHomeHunter/1.0 public open-data personal research'})
 with urllib.request.urlopen(req,timeout=65) as f:body=f.read(48*1024*1024+1)
 if len(body)>48*1024*1024:raise ValueError('response exceeds resource limit')
 d=json.loads(body)
 if 'error' in d:raise ValueError(str(d['error'])[:250])
 digest=hashlib.sha256(body).hexdigest()
 with closing(connect()) as c,c:c.execute('INSERT OR IGNORE INTO monitor_site_source_documents VALUES(?,?,?,?,?,?)',(digest,url,now(),json.dumps(params),gzip.compress(body,compresslevel=3,mtime=0),len(body)))
 return d,digest
def geom(pts):
 return json.dumps({'points':pts,'spatialReference':{'wkid':4326}},separators=(',',':'))
def store(ds,field,results,missing='NO_EXACT_LOCATION'):
 with closing(connect()) as c,c:
  for d in ds:
   p=point(d);xy=tuple(p['xy']) if p else None;key=address_key(d['address']);pk=json.dumps(xy) if xy else 'NO_POINT'
   q=dict(results.get(xy,dict(status='SOURCE_UNAVAILABLE' if p else missing)),point=p,version=VERSION,checked_at=now())
   raw=json.dumps(q,ensure_ascii=False)
   c.execute('INSERT OR REPLACE INTO monitor_site_context_evidence VALUES(?,?,?,?,?,?,?)',(key,field,VERSION,pk,q['status'],q['checked_at'],raw))
   c.execute('INSERT OR REPLACE INTO monitor_site_context_current VALUES(?,?,?,?)',(key,field,q['status'],raw))
 print('STORED',field,collections.Counter(results.get(tuple(point(d)['xy']),{}).get('status','SOURCE_UNAVAILABLE') if point(d) else missing for d in ds),flush=True)
def offsets(xy):
 x,y=xy;dx=10/(111320*math.cos(math.radians(y)));dy=10/111132
 return [xy,(x-dx,y),(x+dx,y),(x,y-dy),(x,y+dy)]
def terrain(ds,pts):
 result={}
 for i in range(0,len(pts),40):
  group=pts[i:i+40];samples=[p for xy in group for p in offsets(xy)]
  try:
   d,h=request(DEM+'/getSamples',dict(geometry=geom(samples),geometryType='esriGeometryMultipoint',returnFirstValueOnly='true',interpolation='RSP_BilinearInterpolation'))
   values=collections.defaultdict(list)
   for a in d.get('samples',[]):
    j=a.get('locationId');loc=a.get('location') or {}
    if not isinstance(j,int) or not 0<=j<len(samples):continue
    if abs(loc.get('x',999)-samples[j][0])>0.000001 or abs(loc.get('y',999)-samples[j][1])>0.000001:continue
    try:v=float(a['value'])
    except (TypeError,ValueError,KeyError):continue
    if not math.isfinite(v) or not -50<=v<=1500:continue
    values[j].append((v,a.get('rasterId'),a.get('resolution')))
   for j,xy in enumerate(group):
    a=[values.get(5*j+k,[]) for k in range(5)]
    q=dict(status='NO_VALID_CENTRE_SAMPLE',source=DEM,document_digest=h,sample_spacing_m=10,method='5m nominal DEM; samples at centre and 10m cardinal offsets; neighbourhood not lot or street survey',samples=a)
    if len(a[0])==1:
     q.update(status='ELEVATION_ONLY',elevation_m=round(a[0][0][0],2))
     if all(len(x)==1 for x in a):
      z,w,e,so,n=[x[0][0] for x in a];gx=(e-w)/20;gy=(n-so)/20;slope=math.hypot(gx,gy)
      q.update(status='ELEVATION_AND_LOCAL_GRADIENT',local_gradient_pct=round(slope*100,1),local_gradient_deg=round(math.degrees(math.atan(slope)),1),sample_relief_m=round(max(z,w,e,so,n)-min(z,w,e,so,n),2),downslope_bearing_deg=round(math.degrees(math.atan2(-gx,-gy))%360,1) if slope>=.01 else None)
    result[xy]=q
   print('TERRAIN',min(i+len(group),len(pts)),'/',len(pts),flush=True)
  except Exception as e:
   print('TERRAIN_STOP',type(e).__name__,str(e)[:200],flush=True)
   for xy in group:result[xy]=dict(status='SOURCE_ERROR',reason=str(e)[:200],source=DEM)
   break
  time.sleep(.3)
 store(ds,'terrain',result)
def ring_prepare(r):
 xs=[p[0] for p in r];ys=[p[1] for p in r]
 return (min(xs),min(ys),max(xs),max(ys)),r
def contains(rings,xy):
 x,y=xy;inside=False
 for (xmin,ymin,xmax,ymax),ring in rings:
  if not (xmin<=x<=xmax and ymin<=y<=ymax):continue
  yes=False
  for a,b in zip(ring,ring[1:]):
   if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:yes=not yes
  if yes:inside=not inside
 return inside
def layer(ds,pts,field,lid):
 url=f'{PLANNING}/{lid}/query';result={};raw=[]
 try:
  ids,h=request(url,dict(geometry=geom(pts),geometryType='esriGeometryMultipoint',inSR=4326,spatialRel='esriSpatialRelIntersects',returnIdsOnly='true'))
  if ids.get('exceededTransferLimit') or 'objectIds' not in ids:raise ValueError('incomplete object ID result')
  expected=sorted(set(ids['objectIds'] or []));got=set();refs=[h]
  def load(group):
   d,h=request(url,dict(objectIds=','.join(map(str,group)),outFields='*',returnGeometry='true',outSR=4326))
   if d.get('exceededTransferLimit') or {f['attributes']['OBJECTID'] for f in d.get('features',[])}!=set(group):
    # Server advertised response truncation: use smaller ID batches, never accept partial geometry.
    if len(group)>1:
     mid=len(group)//2;load(group[:mid]);load(group[mid:]);return
    raise ValueError('single feature incomplete')
   if d.get('spatialReference',{}).get('wkid')!=4326:raise ValueError('unexpected spatial reference')
   refs.append(h)
   for f in d['features']:
    a=f['attributes'];rings=f.get('geometry',{}).get('rings')
    if not rings or not all(len(r)>=4 and r[0]==r[-1] for r in rings):raise ValueError('invalid polygon')
    raw.append((a,[ring_prepare(r) for r in rings],h));got.add(a['OBJECTID'])
  for i in range(0,len(expected),20):
   load(expected[i:i+20]);time.sleep(.15)
  assert got==set(expected)
  for xy in pts:
   matches=[dict(attributes=a,document_digest=h) for a,rings,h in raw if contains(rings,xy)]
   status='POINT_INTERSECTION' if matches else 'NO_POINT_INTERSECTION'
   if len(matches)>1:status='MULTIPLE_POINT_INTERSECTIONS'
   result[xy]=dict(status=status,source=url,id_query_digest=refs[0],matches=matches,method='Matched official address point intersecting published principal planning polygons; not whole lot, title, applicable SEPP review or planning certificate.')
  print('LAYER',field,'features',len(raw),'matches',sum(bool(q['matches']) for q in result.values()),flush=True)
 except Exception as e:
  print('LAYER_FAILED',field,type(e).__name__,str(e)[:250],flush=True)
  result={xy:dict(status='SOURCE_ERROR',source=url,reason=str(e)[:250]) for xy in pts}
 store(ds,field,result)
def for_dossier(d):
 p=point(d);pk=json.dumps(tuple(p['xy'])) if p else 'NO_POINT';key=address_key(d['address'])
 with closing(connect()) as c:
  rows=c.execute('SELECT field,payload FROM monitor_site_context_evidence WHERE dwelling_key=? AND version=? AND point_key=?',(key,VERSION,pk)).fetchall()
 return {k:json.loads(v) for k,v in rows}
FIELDS=('terrain',*LAYERS)
def active(d):
 import re
 return not re.search(r'\bsold\b|under[_ ](?:offer|contract)|withdrawn|off.market',str(d.get('availability') or ''),re.I)
def enrich_new(ds, *, recover=True):
 # Shared framework/MCP lock. No network in offline review. Never repeat a
 # previously attempted field at the same version and location automatically.
 lock=ROOT/'data/.official_site_context.lock'
 with lock.open('a') as f:
  try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return {'status':'BUSY','requests':0}
  try:
   recovered_points.cache_clear()
   ds=list({address_key(d['address']):d for d in ds if active(d)}.values())
   with closing(connect()) as c:
    before=c.execute('SELECT count(*) FROM monitor_site_source_documents').fetchone()[0]
    prior={(k,field,pk) for k,field,pk in c.execute('SELECT dwelling_key,field,point_key FROM monitor_site_context_evidence WHERE version=?',(VERSION,))}
   if recover:
    import official_site_address_recovery as ar
    ar.recover_new([d for d in ds if not point(d) and not all((address_key(d['address']),field,'NO_POINT') in prior for field in FIELDS)])
    recovered_points.cache_clear()
   groups={}
   for field in FIELDS:
    todo=[]
    for d in ds:
     p=point(d);pk=json.dumps(tuple(p['xy'])) if p else 'NO_POINT'
     if (address_key(d['address']),field,pk) not in prior:todo.append(d)
    groups[field]=todo
   for field,todo in groups.items():
    if not todo:continue
    pts=sorted({tuple(p['xy']) for d in todo if (p:=point(d))})
    if not pts:store(todo,field,{});continue
    # bounded batches of point requests; existing polygon downloader verifies full result.
    for i in range(0,len(pts),150):
     block=pts[i:i+150];members=[d for d in todo if point(d) and tuple(point(d)['xy']) in set(block)]
     if field=='terrain':terrain(members,block)
     else:layer(members,block,field,LAYERS[field])
    missing=[d for d in todo if not point(d)]
    if missing:store(missing,field,{})
   with closing(connect()) as c:after=c.execute('SELECT count(*) FROM monitor_site_source_documents').fetchone()[0]
   return {'status':'COMPLETE','properties_considered':len(ds),'new_field_outcomes':sum(map(len,groups.values())),'new_source_documents':after-before,'version':VERSION}
  finally:fcntl.flock(f,fcntl.LOCK_UN)
def report_rows(context):
 out=[]
 for f,label in [('terrain','Official elevation / local terrain'),('zoning','Mapped zoning at address point'),('height_control','Mapped height control'),('minimum_lot_size','Mapped minimum lot size'),('floor_space_ratio','Mapped floor-space ratio'),('epi_heritage','Mapped EPI heritage'),('state_heritage','Mapped state heritage')]:
  q=context.get(f)
  if not q:continue
  status=q['status'];value=status.replace('_',' ').title()
  if f=='terrain' and q.get('elevation_m') is not None:
   value=f"{q['elevation_m']:.2f} m elevation"
   if q.get('local_gradient_pct') is not None:value+=f"; {q['local_gradient_pct']:.1f}% local gradient; {q['sample_relief_m']:.2f} m relief across sampled points"
   value+=' — indicative nearby ground model, not measured lot/road gradient'
  elif q.get('matches'):
   vals=[]
   for m in q['matches']:
    a=m['attributes'];v={'zoning':str(a.get('SYM_CODE') or a.get('LABEL') or '')+' '+str(a.get('LAY_CLASS') or ''),'height_control':str(a.get('MAX_B_H'))+' '+str(a.get('UNITS') or ''),'minimum_lot_size':str(a.get('LOT_SIZE'))+' '+str(a.get('UNITS') or ''),'floor_space_ratio':str(a.get('FSR'))+':1','epi_heritage':str(a.get('H_NAME') or a.get('LAY_CLASS') or 'Mapped heritage'),'state_heritage':str(a.get('ITEM_NAME') or a.get('H_NAME') or 'Mapped state heritage')}[f]
    vals.append(v.strip()+(' · '+a['EPI_NAME'] if a.get('EPI_NAME') else ''))
   value='; '.join(dict.fromkeys(vals))
  elif status=='NO_POINT_INTERSECTION':value='No intersection in this queried map layer (not clearance)'
  scope=(q.get('point') or {}).get('scope')
  if scope=='MATCHED_LOCATION_NOT_UNIT_OR_TITLE_VERIFIED':value+=' · location match only; individual unit/title not verified'
  out.append(dict(label=label,value=value,source=q.get('source'),date=str(q.get('checked_at',''))[:10]))
 return out
def run(recovered_only=False):
 r=s.current_review();ds=[d for d in r['dossiers'].values() if d.get('availability')=='Observed in REA sale search; availability not independently verified']
 if recovered_only:
  with closing(connect()) as c:pending={k for k, in c.execute("SELECT dwelling_key FROM monitor_site_context_current WHERE field='zoning' AND status='NO_EXACT_LOCATION'")}
  ds=[d for d in ds if address_key(d['address']) in pending and point(d)]
 pts=sorted({tuple(p['xy']) for d in ds if (p:=point(d))})
 print('TARGETS',len(ds),'located',sum(bool(point(d)) for d in ds),'unique',len(pts),flush=True)
 if not pts:return
 # Separate open-data services, two bounded workers; per-response archive and per-field commit.
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
  f=pool.submit(terrain,ds,pts)
  for field,lid in LAYERS.items():layer(ds,pts,field,lid)
  f.result()
 with closing(connect()) as c:
  print('FINAL',c.execute('SELECT field,status,count(*) FROM monitor_site_context_current GROUP BY 1,2').fetchall(),flush=True)
  print('SOURCE_DOCS',c.execute('SELECT count(*),sum(length(response_gzip)) FROM monitor_site_source_documents').fetchone(),flush=True)
  assert c.execute('pragma quick_check').fetchone()[0]=='ok'
if __name__=='__main__':run('--recovered' in sys.argv)
