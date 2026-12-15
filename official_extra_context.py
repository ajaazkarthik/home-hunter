"""Original public NSW data, separate from third-party property reports.
All results are mapped indicators, never clearance or measured exposure.
"""
import collections,datetime,json,math,pathlib,sqlite3,time,sys,concurrent.futures,fcntl,hashlib,re
from contextlib import closing
import official_site_context as o
import property_size as s
from listing_facts import address_key
ROOT=s.ROOT
EPA='https://mapprod2.environment.nsw.gov.au/arcgis/rest/services/EPA/Contaminated_land_notified_sites/FeatureServer/0/query'
POWER='https://portal.spatial.nsw.gov.au/server/rest/services/NSW_Features_of_Interest_Category_multiCRS/FeatureServer/6/query'
PROTECTION='https://mapprod3.environment.nsw.gov.au/arcgis/rest/services/ePlanning/Planning_Portal_Protection/MapServer'
LAYERS={'land_acquisition':(o.PLANNING,24),'acid_sulfate_soils':(PROTECTION,234),'airport_noise':(PROTECTION,235),'salinity':(PROTECTION,241),'riparian_lands':(PROTECTION,240),'terrestrial_biodiversity':(PROTECTION,243)}
VERSION='NSW_EXTRA_CONTEXT_V1'
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_extra_site_context(dwelling_key TEXT,field TEXT,version TEXT,point_key TEXT,status TEXT,payload TEXT,PRIMARY KEY(dwelling_key,field,version,point_key));"""
def query_ids(url,params):
 d,h=o.request(url,dict(params,returnIdsOnly='true'))
 if 'objectIds' not in d or d.get('exceededTransferLimit'):raise ValueError('Incomplete feature ID result')
 return sorted(set(d['objectIds'] or [])),h
def load(url,ids,fields='*',batch=100):
 got=set();rows=[];refs=[]
 for i in range(0,len(ids),batch):
  part=ids[i:i+batch];d,h=o.request(url,dict(objectIds=','.join(map(str,part)),outFields=fields,returnGeometry='true',outSR=4326))
  fs=d.get('features',[])
  if d.get('exceededTransferLimit') or d.get('spatialReference',{}).get('wkid')!=4326 or {f['attributes']['OBJECTID'] for f in fs}!=set(part):raise ValueError('Incomplete or wrong-CRS feature result')
  for f in fs:rows.append((f,h));got.add(f['attributes']['OBJECTID'])
  refs.append(h)
 assert got==set(ids)
 return rows,refs
def dist(p,q):
 x,y=p;xx,yy=q
 return math.hypot((xx-x)*111320*math.cos(math.radians(y)),(yy-y)*111132)
def line_dist(p,paths):
 x,y=p;scale=111320*math.cos(math.radians(y));best=float('inf')
 for path in paths:
  for a,b in zip(path,path[1:]):
   ax,ay=(a[0]-x)*scale,(a[1]-y)*111132;bx,by=(b[0]-x)*scale,(b[1]-y)*111132
   dx,dy=bx-ax,by-ay;t=max(0,min(1,-(ax*dx+ay*dy)/(dx*dx+dy*dy))) if dx or dy else 0
   best=min(best,math.hypot(ax+t*dx,ay+t*dy))
 return best
def points(ds):return sorted({tuple(p['xy']) for d in ds if (p:=o.point(d))})
def save(ds,field,result):
 counts=collections.Counter()
 with closing(o.connect()) as c,c:
  c.executescript(SCHEMA)
  for d in ds:
   p=o.point(d);xy=tuple(p['xy']) if p else None;pk=json.dumps(xy) if xy else 'NO_POINT'
   q=dict(result.get(xy,{'status':'SOURCE_UNAVAILABLE' if p else 'NO_EXACT_LOCATION'}),point=p,checked_at=o.now(),version=VERSION)
   c.execute('INSERT OR REPLACE INTO monitor_extra_site_context VALUES(?,?,?,?,?,?)',(address_key(d['address']),field,VERSION,pk,q['status'],json.dumps(q,ensure_ascii=False)))
   counts[q['status']]+=1
 print('STORED',field,dict(counts),flush=True)
def epa(ds,pts):
 ids,h=query_ids(EPA,{'where':'1=1'});rows,refs=load(EPA,ids,batch=500)
 valid=[(f['attributes'],(f['geometry']['x'],f['geometry']['y']),doc) for f,doc in rows if f.get('geometry') and f['geometry'].get('x') is not None and f['geometry'].get('y') is not None]
 result={}
 for p in pts:
  near=[]
  for a,xy,doc in valid:
   v=dist(p,xy)
   if v<=1000:near.append(dict(distance_m=round(v),attributes=a,document_digest=doc))
  near.sort(key=lambda x:x['distance_m'])
  result[p]=dict(status='NOTIFIED_SITE_WITHIN_1KM' if near else 'NO_MAPPED_NOTIFIED_POINT_WITHIN_1KM',source=EPA,id_query_digest=h,source_count=len(ids),mapped_count=len(valid),count=len(near),nearest=near[:5],scope='EPA notified site points; status varies, point distance not boundary or exposure; absence is not contamination clearance.')
 save(ds,'epa_notified_sites',result)
def power(ds,pts):
 result={}
 for i in range(0,len(pts),75):
  group=pts[i:i+75]
  ids,h=query_ids(POWER,dict(geometry=o.geom(group),geometryType='esriGeometryMultipoint',inSR=4326,spatialRel='esriSpatialRelIntersects',distance=1000,units='esriSRUnit_Meter'))
  rows,refs=load(POWER,ids,'OBJECTID,voltage,classsubtype',batch=100)
  for p in group:
   near=[]
   for f,doc in rows:
    paths=(f.get('geometry') or {}).get('paths')
    if not paths:raise ValueError('Missing line geometry')
    a=f['attributes'];v=line_dist(p,paths)
    if v<=1000:near.append(dict(distance_m=round(v),voltage=a.get('voltage'),classsubtype=a.get('classsubtype'),object_id=a['OBJECTID'],document_digest=doc))
   near.sort(key=lambda x:x['distance_m'])
   result[p]=dict(status='MAPPED_LINE_WITHIN_1KM' if near else 'NO_MAPPED_LINE_WITHIN_1KM',source=POWER,id_query_digest=h,count=len(near),nearest=near[:5],scope='Approximate straight-line distance to mapped line; not setback, easement, EMF exposure or all distribution lines.')
  print('POWER',min(i+len(group),len(pts)),'/',len(pts),flush=True)
 save(ds,'electricity_lines',result)
def overlay(ds,pts,field,base,lid):
 result={};url=f'{base}/{lid}/query'
 for i in range(0,len(pts),150):
  group=pts[i:i+150]
  ids,h=query_ids(url,dict(geometry=o.geom(group),geometryType='esriGeometryMultipoint',inSR=4326,spatialRel='esriSpatialRelIntersects'))
  rows,refs=load(url,ids,batch=12)
  polys=[]
  for f,doc in rows:
   rings=(f.get('geometry') or {}).get('rings')
   if not rings or not all(len(r)>=4 and r[0]==r[-1] for r in rings):raise ValueError('Missing/invalid polygon')
   polys.append((f['attributes'],[o.ring_prepare(r) for r in rings],doc))
  for p in group:
   matches=[dict(attributes=a,document_digest=doc) for a,r,doc in polys if o.contains(r,p)]
   result[p]=dict(status='POINT_INTERSECTION' if matches else 'NO_POINT_INTERSECTION',source=url,id_query_digest=h,matches=matches,scope='Address-point intersection of this published layer only; not whole title or legal clearance; other council/SEPP maps may apply.')
  print('OVERLAY',field,min(i+len(group),len(pts)),'/',len(pts),flush=True)
 save(ds,field,result)
def safe(ds,pts,field,fn,*args):
 try:fn(ds,pts,*args)
 except Exception as e:
  print('FAILED',field,type(e).__name__,str(e)[:180],flush=True)
  save(ds,field,{p:dict(status='SOURCE_ERROR',reason=str(e)[:180]) for p in pts})
def nearby_da(ds,pts):
 # Use already retained, completed NSW Planning Portal windows only.
 import official_outgoings as oo
 cache=ROOT/'data/building_age_certificate_windows'
 cells=collections.defaultdict(list);windows=[];seen=set();complete=collections.defaultdict(set);source_count=0
 for f in sorted(cache.glob('*.json')):
  raw=f.read_bytes();d=json.loads(raw)
  if d.get('endpoint')!='OnlineDA' or d.get('year') not in (2025,2026) or not d.get('complete'):continue
  council=d['council'];complete[re.sub(r' City Council$| Council$','',council).upper()].add(d['year'])
  digest=hashlib.sha256(raw).hexdigest();windows.append(dict(council=council,year=d['year'],file=str(f.relative_to(ROOT)),sha256=digest,checked_on=d.get('checked_on'),count=len(d['rows'])))
  for a in d['rows']:
   source_count+=1
   app=a.get('PlanningPortalApplicationNumber')
   if not app:continue
   for loc in a.get('Location') or []:
    try:x,y=float(loc['X']),float(loc['Y'])
    except (ValueError,KeyError,TypeError):continue
    if not 140<x<154 or not -38<y<-28:continue
    ident=(app,x,y)
    if ident in seen:continue
    seen.add(ident);q=dict(application=app,council=council,location=loc.get('FullAddress'),lodgement=a.get('LodgementDate'),status=a.get('ApplicationStatus'),purpose=a.get('DevPurpose'),development_type=a.get('DevelopmentType'),determination=a.get('DeterminationDate'),source_document=digest)
    cells[(int(x*100),int(y*100))].append(((x,y),q))
 result={}
 for p in pts:
  x,y=p;lgas={name for name,box,poly in oo.boundaries() if box[0]<=x<=box[2] and box[1]<=y<=box[3] and oo.inside(x,y,poly[0]) and not any(oo.inside(x,y,h) for h in poly[1:])}
  near={}
  for i in range(int(x*100)-1,int(x*100)+2):
   for j in range(int(y*100)-1,int(y*100)+2):
    for xy,q in cells.get((i,j),[]):
     v=dist(p,xy)
     if v<=500 and (q['application'] not in near or v<near[q['application']]['distance_m']):near[q['application']]=dict(q,distance_m=round(v))
  hits=sorted(near.values(),key=lambda q:q['distance_m'])
  covered=len(lgas)==1 and complete.get(next(iter(lgas)))=={2025,2026}
  result[p]=dict(status='CACHED_COUNCIL_WINDOW' if covered else 'PARTIAL_OR_UNCOVERED_COUNCIL',source='https://www.planningportal.nsw.gov.au/opendata/dataset/online-da-data-api',period='2025–2026 cached windows',councils=sorted(complete),subject_lga=sorted(lgas),source_windows=windows,source_rows=source_count,count=len(hits),status_counts=dict(collections.Counter(str(v.get('status') or 'Unknown') for v in hits)),nearest=hits[:8],scope='DA lodgements in cached council windows, not all developments, approvals or future projects; adjacent council coverage and dates may be incomplete; zero hits is not clearance.')
 save(ds,'nearby_development_applications',result)
TRANSPORT_FIELDS=('bus_service','road_context','traffic_volume','road_crash_history','historical_fire','hydro_context','estuary_catchment','mapped_easement','solar_geometry')
ADVANCED_FIELDS=('rear_orientation','lot_slope','air_quality','school_enrolment_profile','digital_connectivity','historical_peak_road_travel','elvis_shading')
FIELDS=('epa_notified_sites','electricity_lines',*LAYERS,'nearby_development_applications',*TRANSPORT_FIELDS,*ADVANCED_FIELDS)
def for_dossier(d):
 p=o.point(d);pk=json.dumps(tuple(p['xy'])) if p else 'NO_POINT'
 with closing(o.connect()) as c:
  if not c.execute("SELECT 1 FROM sqlite_master WHERE name='monitor_extra_site_context'").fetchone():return {}
  return {k:json.loads(v) for k,v in c.execute('SELECT field,payload FROM monitor_extra_site_context WHERE dwelling_key=? AND version=? AND point_key=?',(address_key(d['address']),VERSION,pk))}
def enrich_new(ds):
 # Cache first, bounded new property lookups only. Existing results including errors
 # remain recorded until owner-approved refresh/source revision; no blind retries.
 lock=ROOT/'data/.official_extra_context.lock'
 with lock.open('a') as f:
  try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:return {'status':'BUSY'}
  try:
   ds=[d for d in ds if o.active(d)];prior={address_key(d['address']):for_dossier(d) for d in ds}
   count=0
   for field in FIELDS:
    todo=[d for d in ds if field not in prior[address_key(d['address'])]]
    if not todo:continue
    count+=len(todo);pts=points(todo)
    if field in ADVANCED_FIELDS:
     from official_advanced_context import enrich,parcels
     try:
      if field=='rear_orientation' and all('lot_slope' not in prior[address_key(d['address'])] for d in todo):
       parcels(todo)
       for d in todo:prior[address_key(d['address'])]['lot_slope']=True
       count+=len(todo)
      else:enrich(todo,field)
     except Exception as exc:save(todo,field,{p:dict(status='SOURCE_ERROR',reason=str(exc)[:180]) for p in pts})
     continue
    if not pts:save(todo,field,{});continue
    if field=='epa_notified_sites':safe(todo,pts,field,epa)
    elif field=='electricity_lines':safe(todo,pts,field,power)
    elif field=='nearby_development_applications':safe(todo,pts,field,nearby_da)
    elif field in TRANSPORT_FIELDS:
     from official_transport_spatial import enrich_field
     try:enrich_field(todo,field)
     except Exception as exc:save(todo,field,{p:dict(status='SOURCE_ERROR',reason=str(exc)[:180]) for p in pts})
    else:
     base,lid=LAYERS[field];safe(todo,pts,field,overlay,field,base,lid)
   return {'status':'COMPLETE','new_field_outcomes':count}
  finally:fcntl.flock(f,fcntl.LOCK_UN)
def report_rows(context):
 labels={'epa_notified_sites':'EPA notified sites within 1 km','electricity_lines':'Mapped electricity lines within 1 km','land_acquisition':'Mapped land reservation/acquisition','acid_sulfate_soils':'Mapped acid sulfate soils','airport_noise':'Mapped airport noise','salinity':'Mapped salinity','riparian_lands':'Mapped riparian lands','terrestrial_biodiversity':'Mapped terrestrial biodiversity','nearby_development_applications':'Nearby cached development applications (500 m)'}
 labels.update(bus_service='Scheduled bus services (dated GTFS)',road_context='Road hierarchy and proximity',traffic_volume='Measured traffic station (dated AADT)',road_crash_history='Reported road crashes (2021–2025 reporting years)',historical_fire='Historical fire perimeter',hydro_context='Mapped hydrographic lines',estuary_catchment='Regional drainage catchment',mapped_easement='Mapped cadastral easement',solar_geometry='Astronomical solar potential',rear_orientation_pilot='Rear-of-lot direction proxy (pilot)')
 labels.update(rear_orientation='Rear-of-lot orientation proxy',lot_slope='Mapped lot slope proxy',air_quality='Regional air quality (dated station data)',school_enrolment_profile='School enrolment profile',digital_connectivity='Digital connectivity',historical_peak_road_travel='Historical peak-hour road travel',elvis_shading='ELVIS high-resolution sunlight and shading')
 out=[]
 for field in (*FIELDS,'rear_orientation_pilot'):
  q=context.get(field)
  if not q:continue
  st=q['status'];v=st.replace('_',' ').title()
  if st=='NO_EXACT_LOCATION':
   v='Not checked against the spatial source: no verified address point; not clearance.'
  elif st in ('SOURCE_ERROR','SOURCE_UNAVAILABLE'):
   v='Source unavailable; not clearance.'+(' '+str(q.get('reason')) if q.get('reason') else '')
  elif st=='NO_MAPPED_HYDRO_LINE_WITHIN_500M':
   v='No mapped hydrographic line within 500 m in this source; not drainage or flood clearance.'
  elif st=='NO_MAPPED_ROAD_WITHIN_500M':
   v='No mapped road within 500 m in this source; not clearance.'
  elif field=='epa_notified_sites' and q.get('nearest'):
   x=q['nearest'][0];v=f"{q['count']} notified site points within 1 km; nearest {x['distance_m']} m ({x['attributes'].get('SiteName')}; {x['attributes'].get('ManagementClass')}). Not contamination at subject."
  elif field=='electricity_lines' and q.get('nearest'):
   x=q['nearest'][0];v=f"Nearest mapped line {x['distance_m']} m; source voltage code {x['voltage']} (kV not decoded). Not easement or exposure measurement."
  elif field=='nearby_development_applications' and 'count' in q:
   v=f"{q['count']} cached application IDs within 500 m; {st.replace('_',' ').lower()}; 2025–2026, {len(q.get('councils',[]))} cached councils; status counts {q.get('status_counts',{})}. Not complete development clearance."
  elif field=='bus_service' and q.get('nearest_stop'):v=f"{q['nearest_stop']} {q['distance_m']} m; {q['departures_7_to_19']} scheduled departures 7am–7pm on {q['service_date']}. Straight-line, not walking or reliability."
  elif field=='road_context':
   own=q.get('address_street_matches') or [];major=q.get('nearest_major') or []
   v=(own[0]['hierarchy']+' at matching street centreline' if own else 'No exact street-name match')
   if major:v+=f"; nearest major road {major[0]['attributes']['roadnamebase']} {major[0]['attributes']['roadnametype']} {major[0]['distance_m']} m"
   v+='; not measured noise or frontage.'
  elif field=='traffic_volume' and q.get('nearest_station'):
   a=q['nearest_station'];v=f"{a['vehicles_per_day']:,.0f} vehicles/day at {a['station_name']}, {a['distance_m']} m, year {a['year']}; not subject-street count."
   if q.get('same_named_road_station'):
    b=q['same_named_road_station'];v+=f" Same-named-road station {b['vehicles_per_day']:,.0f}/day ({b['year']}, {b['distance_m']} m)."
  elif field=='road_crash_history' and 'count_within_500m' in q:v=f"{q['count_within_100m']} within 100 m; {q['count_within_500m']} within 500 m, reporting years 2021–2025. Not risk probability."
  elif field=='historical_fire' and q.get('matches'):
   def describe_fire(x):
    a=x['attributes'];when=a.get('ignition_date')
    try:date=datetime.datetime.fromtimestamp(float(when)/1000,datetime.timezone.utc).date().isoformat() if when is not None else 'date unknown'
    except (ValueError,TypeError,OverflowError,OSError):date='date unknown'
    return f"{a.get('fire_type') or 'Type unknown'}: {a.get('fire_name') or 'Unnamed fire'} (ignition {date})"
   v='; '.join(sorted({describe_fire(x) for x in q['matches']}))+'; mapped historical perimeter at address point, not future risk.'
  elif field=='hydro_context' and q.get('nearest'):v=f"Nearest mapped hydro line {q['nearest'][0]['distance_m']} m; not sewer or stormwater asset."
  elif field=='estuary_catchment' and q.get('matches'):v='; '.join(sorted({str(x['attributes'].get('CATCHMENTN')) for x in q['matches']}))+'; regional watershed only.'
  elif field=='solar_geometry' and q.get('winter_solar_noon_altitude_deg') is not None:v=f"Winter solar noon {q['winter_solar_noon_altitude_deg']}°, summer {q['summer_solar_noon_altitude_deg']}°; no actual shade modelling."
  elif field=='rear_orientation_pilot' and q.get('rear_bearing_deg') is not None:v=f"{q['compass_sector']} ({q['rear_bearing_deg']}°), opposite matching street from parcel centroid; not verified backyard."
  elif field=='rear_orientation' and st=='REAR_DIRECTION_PROXY':v=f"{q['compass_sector']} ({q['rear_bearing_deg']}°); opposite mapped named road, not actual backyard."
  elif field=='lot_slope' and st=='MAPPED_LOT_SLOPE_PROXY':v=f"{q['gradient_pct']}% fitted grade, {q['relief_m']} m sampled relief, {q['sample_count']} samples; 5 m DEM, not survey."
  elif field=='air_quality' and q.get('pollutants'):v='; '.join(f"{k}: {a['mean']} {a['units']} ({a['station']}, {a['distance_m']} m, {a['valid_days']} days)" for k,a in q['pollutants'].items())+'; '+('partial period, not annual average. ' if st=='PARTIAL_STATION_CONTEXT' else '')+'Regional context, not property exposure.'
  elif field=='school_enrolment_profile' and q.get('schools'):v='; '.join(f"{a['name']}: {a['enrolment_fte']} FTE ({a['data_date']})" for a in q['schools'])+'; not enrolment capacity.'
  elif field in ADVANCED_FIELDS and q.get('reason'):v=q['reason']
  elif st=='NO_POINT_INTERSECTION':v='No point intersection in this layer; not clearance.'
  elif st=='POINT_INTERSECTION':v=f"{len(q.get('matches',[]))} mapped intersections; check exact controls and title."
  elif st.startswith('NO_MAPPED_'):v='No mapped feature within 1 km in this source; not clearance.'
  out.append(dict(label=labels[field],value=v,source=q.get('source'),date=q.get('checked_at','')[:10]))
 return out
def run():
 ds=[d for d in s.current_review()['dossiers'].values() if d.get('availability')=='Observed in REA sale search; availability not independently verified'];pts=points(ds)
 print('TARGETS',len(ds),'located',sum(bool(o.point(d)) for d in ds),'unique',len(pts),flush=True)
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
  a=pool.submit(safe,ds,pts,'epa_notified_sites',epa);b=pool.submit(safe,ds,pts,'electricity_lines',power)
  a.result();b.result()
 for field,(base,lid) in LAYERS.items():safe(ds,pts,field,overlay,field,base,lid)
 with closing(o.connect()) as c:
  print('FINAL',c.execute('SELECT field,status,count(*) FROM monitor_extra_site_context GROUP BY 1,2').fetchall(),flush=True)
  assert c.execute('pragma quick_check').fetchone()[0]=='ok'
if __name__=='__main__':run()
