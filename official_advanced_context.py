"""Advanced official data, private personal research, using canonical context ledger."""
import collections,datetime,functools,gzip,hashlib,json,math,statistics,re,csv,urllib.request
from contextlib import closing
import official_site_context as o, official_extra_context as e, property_size as s
from listing_facts import address_key
LOT='https://portal.spatial.nsw.gov.au/server/rest/services/NSW_Land_Parcel_Property_Theme_multiCRS/FeatureServer/8/query'
AQ='https://data.airquality.nsw.gov.au/api/Data/'
ELVIS='https://www.ga.gov.au/scientific-topics/national-location-information/elvis-elevation-information-system'
DCI='https://www.nsw.gov.au/departments-and-agencies/nsw-telco-authority/connectivity-leadership/nsw-digital-connectivity-index'
TTDS='https://opendata.transport.nsw.gov.au/dataset/historic-roads-travel-time-data-ttds'
SCHOOL='https://data.nsw.gov.au/data/dataset/nsw-public-schools-master-dataset'
FIELDS=('rear_orientation','lot_slope','air_quality','school_enrolment_profile','digital_connectivity','historical_peak_road_travel','elvis_shading')
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_advanced_source_cache(source_id TEXT,version TEXT,checked_at TEXT,source_url TEXT,sha256 TEXT,payload_gzip BLOB,PRIMARY KEY(source_id,version));"""
def save(ds,field,bykey):
 rows=[];counts=collections.Counter()
 for d in ds:
  p=o.point(d);k=address_key(d['address']);pk=json.dumps(tuple(p['xy'])) if p else 'NO_POINT'
  q=dict(bykey.get(k,{'status':'NO_EXACT_LOCATION' if not p else 'SOURCE_UNAVAILABLE'}),point=p,checked_at=o.now(),version=e.VERSION)
  rows.append((k,field,e.VERSION,pk,q['status'],json.dumps(q,ensure_ascii=False)));counts[q['status']]+=1
 with closing(o.connect()) as c,c:
  c.executescript(e.SCHEMA);c.executemany('INSERT OR REPLACE INTO monitor_extra_site_context VALUES(?,?,?,?,?,?)',rows)
 print('STORED',field,dict(counts),flush=True)
def archive(key,version,url,raw):
 h=hashlib.sha256(raw).hexdigest()
 with closing(o.connect()) as c,c:
  c.executescript(SCHEMA);c.execute('INSERT OR IGNORE INTO monitor_advanced_source_cache VALUES(?,?,?,?,?,?)',(key,version,o.now(),url,h,gzip.compress(raw,mtime=0)))
 return h
def cached(key,version,url,body=None):
 with closing(o.connect()) as c,c:
  c.executescript(SCHEMA);hit=c.execute('SELECT sha256,payload_gzip FROM monitor_advanced_source_cache WHERE source_id=? AND version=?',(key,version)).fetchone()
 if hit:
  raw=gzip.decompress(hit[1]);assert hashlib.sha256(raw).hexdigest()==hit[0];return json.loads(raw),hit[0]
 req=urllib.request.Request(url,data=json.dumps(body).encode() if body else None,headers={'Content-Type':'application/json','User-Agent':'NSWFirstHomeHunter/1.0 public data research'})
 with urllib.request.urlopen(req,timeout=30) as f:raw=f.read(16*1024*1024+1)
 if len(raw)>16*1024*1024:raise ValueError('response limit')
 j=json.loads(raw);return j,archive(key,version,url,raw)
def schools(ds):
 raw=(s.ROOT/'data/school_metrics/master.csv').read_bytes();h=archive('NSW_SCHOOL_MASTER',hashlib.sha256(raw).hexdigest(),SCHOOL,raw)
 rows={r['School_code']:r for r in csv.DictReader(raw.decode('utf-8-sig').splitlines())};out={}
 for d in ds:
  hits=[];sp=d.get('market',{}).get('school_performance') or {}
  if not sp:
   import school_metrics
   notes=[n for n in d.get('notes',[]) if n.get('check') in ('school_catchment','schools')]
   sp=school_metrics.for_address(d['address'],notes[-1].get('summary') if notes else None) or {}
  for k in ('primary','secondary'):
   for a in sp.get(k,[]):
    r=rows.get(str(a.get('code')))
    if r:hits.append(dict(name=r['School_name'],school_code=r['School_code'],age_id=r['AgeID'],enrolment_fte=r['latest_year_enrolment_FTE'],year_range=r['School_subtype'],data_date=r['Date_extracted'],basis=a.get('basis')))
  out[address_key(d['address'])]=dict(status='NSW_SCHOOL_PROFILE_AVAILABLE' if hits else 'NO_MATCHING_SCHOOL_PROFILE',source=SCHOOL,document_digest=h,schools=hits,scope='School-code match to existing school options; enrolment FTE, not spare capacity. ACARA supplementary import requires My School educational-use scope clarification.')
 save(ds,'school_enrolment_profile',out)
def blocked(ds,field):
 source,status,reason={'digital_connectivity':(DCI,'SOURCE_ROUTE_UNQUALIFIED','No authorised property-level query verified; exact NBN technology unknown.'),'historical_peak_road_travel':(TTDS,'OUTDATED_SOURCE_REJECTED','2016–2017 observations not current travel time.'),'elvis_shading':(ELVIS,'HIGH_RESOLUTION_TILE_UNVERIFIED','High-resolution tile, capture date and DSM not verified; shade unknown.')}[field]
 save(ds,field,{address_key(d['address']):dict(status=status,source=source,reason=reason) for d in ds})
def air(ds):
 pts=e.points(ds);sites,h=cached('AQ_STATIONS','2026-12',AQ+'get_SiteDetails')
 candidates=[a for a in sites if a.get('Longitude') is not None and a.get('Latitude') is not None and a.get('Region','').startswith('Sydney')]
 ids=sorted({a['Site_Id'] for p in pts for a in sorted(candidates,key=lambda x:e.dist(p,(x['Longitude'],x['Latitude'])))[:3]})
 obs=collections.defaultdict(dict);refs=[];errors=[]
 for month in range(12):
  y,m=(2025,12) if month==0 else (2026,month)
  start=datetime.date(y,m,1);end=datetime.date(y+1,1,1) if m==12 else datetime.date(y,m+1,1)
  for i in range(0,len(ids),5):
   group=ids[i:i+5];q=dict(Parameters=['PM2.5','PM10','NO2'],Sites=group,StartDate=str(start),EndDate=str(end),Categories=['Averages'],SubCategories=['Daily'],Frequency=['24h average derived from 1h average'])
   try:
    j,h=cached('AQ_DAILY_'+','.join(map(str,group)),str(start),AQ+'get_Observations',q);refs.append(h)
    for a in (j.get('Values',[]) if isinstance(j,dict) else j):
     v=a.get('Value');param=a.get('Parameter',{});date=a.get('Date','')[:10]
     if a.get('Site_Id') in group and param.get('ParameterCode') in q['Parameters'] and str(start)<=date<str(end) and isinstance(v,(float,int)) and math.isfinite(v) and v>=0:obs[a['Site_Id'],param['ParameterCode']][date]=v
   except Exception as exc:errors.append([str(start),str(exc)[:130]])
  print('AQ',str(start),len(ids),'errors',len(errors),flush=True)
 out={}
 for d in ds:
  pp=o.point(d)
  if not pp:continue
  p=tuple(pp['xy']);data={}
  for param in ['PM2.5','PM10','NO2']:
   options=[(e.dist(p,(a['Longitude'],a['Latitude'])),a,obs[a['Site_Id'],param]) for a in candidates if len(obs[a['Site_Id'],param])>=274]
   if options:
    distance,a,v=min(options,key=lambda x:x[0])
    if distance<=35000:data[param]=dict(station=a['SiteName'],station_id=a['Site_Id'],distance_m=round(distance),valid_days=len(v),mean=round(statistics.mean(v.values()),2),max_daily=round(max(v.values()),2),units='pphm' if param=='NO2' else 'µg/m³')
  out[address_key(d['address'])]=dict(status='REGIONAL_STATION_CONTEXT' if data else 'INSUFFICIENT_STATION_DATA',source=AQ+'get_Observations',period='2025-12-01 to 2026-11-30',pollutants=data,source_hashes=refs,failed_queries=len(errors),scope='Nearest sampled station within 35km with >=274 valid daily values; regional context, not property exposure.')
 save(ds,'air_quality',out)
def local(p,xy):return ((p[0]-xy[0])*111320*math.cos(math.radians(xy[1])),(p[1]-xy[1])*111132)
def world(p,xy):return (xy[0]+p[0]/(111320*math.cos(math.radians(xy[1]))),xy[1]+p[1]/111132)
def closest(p,paths):
 best=None
 for path in paths:
  for a,b in zip(path,path[1:]):
   ax,ay=local(a,p);bx,by=local(b,p);dx,dy=bx-ax,by-ay
   t=max(0,min(1,-(ax*dx+ay*dy)/(dx*dx+dy*dy))) if dx or dy else 0
   x,y=ax+t*dx,ay+t*dy;z=math.hypot(x,y)
   if best is None or z<best[0]:best=(z,x,y)
 return best
@functools.lru_cache(maxsize=32)
def road_doc(digest):
 with closing(o.connect()) as c:
  hit=c.execute('SELECT response_gzip FROM monitor_site_source_documents WHERE digest=?',(digest,)).fetchone()
 if not hit:return {}
 raw=gzip.decompress(hit[0]);assert hashlib.sha256(raw).hexdigest()==digest
 return {f['attributes']['OBJECTID']:f['geometry']['paths'] for f in json.loads(raw)['features'] if f.get('geometry',{}).get('paths')}
def parcels(ds,fields=('rear_orientation','lot_slope')):
 import numpy as np
 by=collections.defaultdict(list);results={f:{} for f in fields};samples=[]
 for d in ds:
  p=o.point(d);k=address_key(d['address'])
  if not p:continue
  if p.get('scope')!='EXACT_NORMALIZED_ADDRESS_POINT' or d.get('category')!='house' or re.match(r'(?i)^(?:unit|apt)\b|^\d+[a-z]?/',d['address']):
   for f in fields:results[f][k]=dict(status='DWELLING_OR_PARCEL_IDENTITY_UNQUALIFIED',source=LOT)
  else:by[tuple(p['xy'])].append(d)
 pts=list(by)
 for i in range(0,len(pts),40):
  group=pts[i:i+40]
  try:
   ids,h=e.query_ids(LOT,dict(geometry=o.geom(group),geometryType='esriGeometryMultipoint',inSR=4326,spatialRel='esriSpatialRelIntersects'))
   rows,_=e.load(LOT,ids,'OBJECTID,lotidstring,planlotarea,planlotareaunits',batch=100)
   prepared=[(f,doc,[o.ring_prepare(r) for r in f['geometry']['rings']]) for f,doc in rows if f.get('geometry',{}).get('rings')]
  except Exception as exc:
   for p in group:
    for d in by[p]:
     for f in fields:results[f][address_key(d['address'])]=dict(status='SOURCE_ERROR',source=LOT,reason=str(exc)[:150])
   continue
  for p in group:
   matches=[(f,doc,rings) for f,doc,rings in prepared if o.contains(rings,p)]
   for d in by[p]:
    k=address_key(d['address'])
    if len(matches)!=1 or len(by[p])!=1:
     for f in fields:results[f][k]=dict(status='AMBIGUOUS_OR_UNMATCHED_PARCEL',source=LOT)
     continue
    f,doc,rings=matches[0];rr=f['geometry']['rings'];att=f['attributes']
    if len(rr)!=1 or len(rr[0])<4:
     for f in fields:results[f][k]=dict(status='COMPLEX_PARCEL_UNQUALIFIED',source=LOT,document_digest=doc)
     continue
    arr=np.array([local(v,p) for v in rr[0][:-1]]);lo=arr.min(axis=0);hi=arr.max(axis=0);center=arr.mean(axis=0);cent=world(center,p)
    _,_,axes=np.linalg.svd(arr-center,full_matrices=False);ext=np.ptp((arr-center)@axes.T,axis=0)
    base=dict(source=LOT,document_digest=doc,lot=att.get('lotidstring'),plan_area_m2=att.get('planlotarea') if att.get('planlotareaunits')=='Meters' else None,approx_extent_m=[round(float(v),1) for v in ext])
    if 'rear_orientation' in fields:
     road=e.for_dossier(d).get('road_context',{});own=road.get('address_street_matches') or [];near=road.get('nearest') or [];q=dict(base,status='FRONTAGE_UNQUALIFIED')
     if own and near and near[0]['attributes']['OBJECTID']==own[0]['attributes']['OBJECTID']:
      a=own[0];paths=road_doc(a['document_digest']).get(a['attributes']['OBJECTID'],[]);c=closest(cent,paths)
      other=[x for x in near if (x['attributes'].get('roadnamebase'),x['attributes'].get('roadnametype'))!=(a['attributes'].get('roadnamebase'),a['attributes'].get('roadnametype'))]
      if c and 3<=c[0]<=45 and not any(x['distance_m']<=a['distance_m']+20 for x in other):
       bearing=math.degrees(math.atan2(-c[1],-c[2]))%360
       q.update(status='REAR_DIRECTION_PROXY',rear_bearing_deg=round(bearing,1),compass_sector=['N','NE','E','SE','S','SW','W','NW'][int((bearing+22.5)//45)%8],road_document_digest=a['document_digest'],scope='Opposite matching street from approximate parcel centre; not actual backyard or title.')
     results['rear_orientation'][k]=q
    if 'lot_slope' in fields:
     q=dict(base,status='DEM_RESOLUTION_INADEQUATE',source=o.DEM,parcel_source=LOT);results['lot_slope'][k]=q
     if min(ext)>=15:
      grid=[(float(x),float(y)) for x in np.linspace(lo[0]+2.5,hi[0]-2.5,4) for y in np.linspace(lo[1]+2.5,hi[1]-2.5,4) if o.contains(rings,world((x,y),p))]
      if len(grid)>=6:
       a=np.array(grid);sv=np.linalg.svd(a-a.mean(axis=0),compute_uv=False)
       if min(sv)/math.sqrt(len(a))>=4:samples.append((p,q,grid))
  print('PARCEL',min(i+len(group),len(pts)),len(pts),flush=True)
 for i in range(0,len(samples),12):
  group=samples[i:i+12];flat=[world(v,p) for p,q,grid in group for v in grid]
  try:
   raw,h=o.request(o.DEM+'/getSamples',dict(geometry=o.geom(flat),geometryType='esriGeometryMultipoint',returnFirstValueOnly='true',interpolation='RSP_BilinearInterpolation'))
   val=collections.defaultdict(list)
   for a in raw.get('samples',[]):
    j=a.get('locationId');loc=a.get('location') or {}
    try:z=float(a['value'])
    except (ValueError,TypeError,KeyError):continue
    if isinstance(j,int) and 0<=j<len(flat) and abs(loc.get('x',999)-flat[j][0])<1e-6 and abs(loc.get('y',999)-flat[j][1])<1e-6 and math.isfinite(z) and -50<=z<=1500:val[j].append(z)
   off=0
   for p,q,grid in group:
    rr=[(*v,val[off+j][0]) for j,v in enumerate(grid) if len(val[off+j])==1];off+=len(grid)
    if len(rr)<max(6,math.ceil(.8*len(grid))):q.update(status='INSUFFICIENT_VALID_DEM_SAMPLES');continue
    a=np.array(rr);xy=a[:,:2];sv=np.linalg.svd(xy-xy.mean(axis=0),compute_uv=False)
    if min(sv)/math.sqrt(len(a))<4:continue
    X=np.column_stack((xy,np.ones(len(a))));g,_,rank,_=np.linalg.lstsq(X,a[:,2],rcond=None);err=float(np.sqrt(np.mean((X@g-a[:,2])**2)));grade=float(np.linalg.norm(g[:2])*100)
    if rank!=3 or grade>100 or err>2:q.update(status='SLOPE_FIT_UNQUALIFIED',dem_document_digest=h);continue
    q.update(status='MAPPED_LOT_SLOPE_PROXY',gradient_pct=round(grade,1),relief_m=round(float(np.ptp(a[:,2])),2),sample_count=len(a),fit_residual_m=round(err,2),downslope_bearing_deg=round(math.degrees(math.atan2(-g[0],-g[1]))%360,1) if grade>=1 else None,dem_document_digest=h,scope='5m bare-ground DEM fitted plane; not survey, retaining wall or drainage assessment.')
  except Exception as exc:
   for p,q,_ in group:q.update(status='SOURCE_ERROR',reason=str(exc)[:150])
  print('SLOPE',min(i+len(group),len(samples)),len(samples),flush=True)
 for f in fields:save(ds,f,results[f])
def enrich(ds,field):
 if field in ('rear_orientation','lot_slope'):parcels(ds,(field,))
 elif field=='air_quality':air_from_cache(ds)
 elif field=='school_enrolment_profile':schools(ds)
 else:blocked(ds,field)
def air_from_cache(ds):
 # Scheduled property enrichment uses shared observations, not per-address API calls.
 with closing(o.connect()) as c,c:
  c.executescript(SCHEMA);raw=c.execute("SELECT sha256,payload_gzip FROM monitor_advanced_source_cache WHERE source_id='AQ_STATIONS' ORDER BY version DESC LIMIT 1").fetchone();docs=c.execute("SELECT sha256,payload_gzip FROM monitor_advanced_source_cache WHERE source_id LIKE 'AQ_DAILY_%'").fetchall()
 if not raw:save(ds,'air_quality',{});return
 sites=json.loads(gzip.decompress(raw[1]));obs=collections.defaultdict(dict);refs=[]
 for h,g in docs:
  body=gzip.decompress(g);assert hashlib.sha256(body).hexdigest()==h;refs.append(h);j=json.loads(body)
  for a in (j.get('Values',[]) if isinstance(j,dict) else j):
   v=a.get('Value');param=a.get('Parameter',{});date=a.get('Date','')[:10]
   if param.get('ParameterCode') in ('PM2.5','PM10','NO2') and '2025-12-01'<=date<='2026-11-30' and isinstance(v,(float,int)) and math.isfinite(v) and v>=0:obs[a['Site_Id'],param['ParameterCode']][date]=v
 out={}
 for d in ds:
  pp=o.point(d)
  if not pp:continue
  p=tuple(pp['xy']);data={}
  for param in ('PM2.5','PM10','NO2'):
   opts=[(e.dist(p,(a['Longitude'],a['Latitude'])),a,obs[a['Site_Id'],param]) for a in sites if a.get('Longitude') is not None and a.get('Latitude') is not None and len(obs[a['Site_Id'],param])>=5]
   if opts:
    distance,a,v=min(opts,key=lambda x:(x[0]>35000,len(x[2])<274,x[0]))
    if distance<=35000:data[param]=dict(station=a['SiteName'],station_id=a['Site_Id'],distance_m=round(distance),valid_days=len(v),mean=round(statistics.mean(v.values()),2),max_daily=round(max(v.values()),2),units='pphm' if param=='NO2' else 'µg/m³',first_day=min(v),last_day=max(v),annual_coverage_qualified=len(v)>=274)
  status='REGIONAL_STATION_CONTEXT' if data and all(v['annual_coverage_qualified'] for v in data.values()) else 'PARTIAL_STATION_CONTEXT' if data else 'INSUFFICIENT_STATION_DATA'
  out[address_key(d['address'])]=dict(status=status,source=AQ+'get_Observations',pollutants=data,source_hashes=refs,scope='Observed daily means only, missing days not zero; partial if annual coverage below 274 days. Nearest qualifying sampled station within 35 km, not property exposure.')
 save(ds,'air_quality',out)
