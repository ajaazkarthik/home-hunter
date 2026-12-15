"""NSW original public road, hydrographic, cadastral and historic fire data.
Distances are mapped approximations; no engineering, title or risk clearance.
"""
import collections,json,math,sqlite3,concurrent.futures
from contextlib import closing
import property_size as s, official_site_context as o, official_extra_context as e
from listing_facts import address_key
from twice_weekly.sales import split_address,street_key
BASE='https://portal.spatial.nsw.gov.au/server/rest/services/'
ROAD=BASE+'NSW_Transport_Theme_multiCRS/FeatureServer/5/query'
WATER=BASE+'NSW_Water_Theme_multiCRS/FeatureServer/5/query'
EASE=BASE+'NSW_Land_Parcel_Property_Theme_multiCRS/FeatureServer/9/query'
FIRE=BASE+'Hosted/NSWFireHistory/FeatureServer/0/query'
CATCH='https://mapprod.environment.nsw.gov.au/arcgis/rest/services/EDP/EstuaryCatchments/MapServer/0/query'
ROAD_CLASSES={1:'Motorway',2:'Primary road',3:'Arterial road',4:'Subarterial road',5:'Distributor road',6:'Local road',7:'Urban service lane',8:'Vehicular track',9:'Path',10:'Dedicated busway',11:'Access way'}
def geometry(pts,rad=0):
 q=dict(geometry=o.geom(pts),geometryType='esriGeometryMultipoint',inSR=4326,spatialRel='esriSpatialRelIntersects')
 if rad:q.update(distance=rad,units='esriSRUnit_Meter')
 return q
def lines(ds,pts,field,url,rad,fields,road=False):
 results={}
 for i in range(0,len(pts),50):
  group=pts[i:i+50]
  args=geometry(group,rad)
  if road:args['where']='operationalstatus=1 AND functionhierarchy IN (1,2,3,4,5,6,7,11)'
  ids,h=e.query_ids(url,args)
  rows,refs=e.load(url,ids,fields,batch=100)
  for p in group:
   near=[]
   for f,doc in rows:
    a=f['attributes'];paths=(f.get('geometry') or {}).get('paths')
    if not paths:raise ValueError('Missing line geometry')
    # Some Z-enabled services return extra coordinates; distance uses x,y only.
    v=e.line_dist(p,paths)
    if v<=rad:
     q=dict(distance_m=round(v),attributes=a,document_digest=doc)
     if road:q['hierarchy']=ROAD_CLASSES.get(a.get('functionhierarchy'),'Unknown')
     near.append(q)
   near.sort(key=lambda v:v['distance_m'])
   if road:
    main=[v for v in near if v['attributes'].get('functionhierarchy') in (1,2,3,4)]
    named=collections.defaultdict(list)
    for v in near:
     a=v['attributes'];k=street_key(str(a.get('roadnamebase') or '')+' '+str(a.get('roadnametype') or ''))
     if k[0]:named[k].append(v)
    results[p]=dict(status='MAPPED_ROAD_CONTEXT' if near else 'NO_MAPPED_ROAD_WITHIN_500M',source=url,id_query_digest=h,nearest=near[:3],nearest_major=main[:3],named=dict((json.dumps(k),v[:3]) for k,v in named.items()),scope='Road functional hierarchy, not administrative road category, traffic count, exact frontage or measured noise. Major defined as classes 1–4.')
   else:
    results[p]=dict(status='MAPPED_HYDRO_LINE_WITHIN_500M' if near else 'NO_MAPPED_HYDRO_LINE_WITHIN_500M',source=url,id_query_digest=h,nearest=near[:3],count=len(near),scope='Mapped hydrographic lines, not pipes, drainage capacity, flood clearance or exact boundary.')
  print(field,min(i+len(group),len(pts)),'/',len(pts),flush=True)
 if road:
  # Same point can represent several addresses; store exact street-name match separately.
  for d in ds:
   p=o.point(d);xy=tuple(p['xy']) if p else None
   if xy not in results:continue
   q=results[xy];a=split_address(d['address'])
   # Only expose matching named road when within 100 m. Different streets at shared point are kept apart.
   v=q['named'].get(json.dumps(a[2]),[]) if a else []
   near=[x for x in v if x['distance_m']<=100]
   out={k:x for k,x in q.items() if k!='named'};out['address_street_matches']=near
   out['address_road_status']='MATCHED_STREET_NAME_WITHIN_100M' if near else 'NO_EXACT_STREET_MATCH'
   e.save([d],field,{xy:out})
  missing=[d for d in ds if not o.point(d)]
  if missing:e.save(missing,field,{})
 else:e.save(ds,field,results)
def polygons(ds,pts,field,url,oid='OBJECTID',batch=10):
 results={}
 for i in range(0,len(pts),100):
  group=pts[i:i+100]
  ids,h=e.query_ids(url,geometry(group));polys=[]
  for j in range(0,len(ids),batch):
   part=ids[j:j+batch]
   d,doc=o.request(url,dict(objectIds=','.join(map(str,part)),outFields='*',returnGeometry='true',outSR=4326,returnZ='false',returnM='false'))
   fs=d.get('features',[])
   if d.get('exceededTransferLimit') or d.get('spatialReference',{}).get('wkid')!=4326 or {f['attributes'][oid] for f in fs}!=set(part):raise ValueError('Incomplete geometry or wrong CRS')
   for f in fs:
    rings=(f.get('geometry') or {}).get('rings')
    if not rings or not all(len(r)>=4 and r[0]==r[-1] for r in rings):raise ValueError('Invalid rings')
    polys.append((f['attributes'],[o.ring_prepare(r) for r in rings],doc))
  for p in group:
   hits=[dict(attributes=a,document_digest=doc) for a,r,doc in polys if o.contains(r,p)]
   results[p]=dict(status='POINT_INTERSECTION' if hits else 'NO_POINT_INTERSECTION',source=url,id_query_digest=h,matches=hits,scope={'historical_fire':'Historic mapped fire perimeter at address point; wildfire and prescribed burn distinguished by source fire_type; no future-risk clearance.','mapped_easement':'Mapped cadastral easement at point only, not all lot easements, registered instruments or sewer/drainage plan.','estuary_catchment':'Regional estuary drainage catchment; not local overland flow or site drainage capacity.'}[field])
  print(field,min(i+len(group),len(pts)),'/',len(pts),flush=True)
 e.save(ds,field,results)
def solar(ds,pts):
 result={}
 for p in pts:
  lat=p[1];winter=90-abs(lat-23.44);summer=90-abs(lat+23.44)
  result[p]={'status':'ASTRONOMICAL_POTENTIAL_ONLY','source':'Calculated from official mapped latitude and approximate solstice declinations ±23.44 degrees','winter_solar_noon_altitude_deg':round(winter,1),'summer_solar_noon_altitude_deg':round(summer,1),'winter_noon_shadow_m_per_m_height':round(1/math.tan(math.radians(winter)),2),'scope':'Clear geometric solar noon, no cloud, topography, building or tree obstruction. Not actual sunshine hours or overshadowing assessment.'}
 e.save(ds,'solar_geometry',result)
def enrich_field(ds,field):
 pts=e.points(ds)
 if field=='bus_service':
  from transport_local_research import run
  run(ds)
 elif field=='road_crash_history':
  from official_crash_context import run
  run(ds)
 elif field=='traffic_volume':
  from official_traffic_counts import run
  run(ds)
 elif field=='road_context':lines(ds,pts,field,ROAD,500,'OBJECTID,roadnamebase,roadnametype,functionhierarchy,roadontype,lanecount',True)
 elif field=='hydro_context':lines(ds,pts,field,WATER,500,'OBJECTID,hydroname,hydronametype,hydrotype,classsubtype')
 elif field=='mapped_easement':polygons(ds,pts,field,EASE,'OBJECTID',25)
 elif field=='historical_fire':polygons(ds,pts,field,FIRE,'objectid',4)
 elif field=='estuary_catchment':polygons(ds,pts,field,CATCH,'OBJECTID',2)
 elif field=='solar_geometry':solar(ds,pts)
 else:raise ValueError('Unknown field')
def run():
 ds=[d for d in s.current_review()['dossiers'].values() if d.get('availability')=='Observed in REA sale search; availability not independently verified'];pts=e.points(ds)
 print('TARGETS',len(ds),len(pts),flush=True)
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
  a=pool.submit(e.safe,ds,pts,'road_context',lines,'road_context',ROAD,500,'OBJECTID,roadnamebase,roadnametype,functionhierarchy,roadontype,lanecount',True)
  b=pool.submit(e.safe,ds,pts,'hydro_context',lines,'hydro_context',WATER,500,'OBJECTID,hydroname,hydronametype,hydrotype,classsubtype')
  a.result();b.result()
 for f,u,oid,b in [('mapped_easement',EASE,'OBJECTID',25),('historical_fire',FIRE,'objectid',4),('estuary_catchment',CATCH,'OBJECTID',2)]:
  e.safe(ds,pts,f,polygons,f,u,oid,b)
 with closing(o.connect()) as c:
  print('RESULTS',c.execute("SELECT field,status,count(*) FROM monitor_extra_site_context WHERE field IN ('bus_service','road_context','hydro_context','mapped_easement','historical_fire','estuary_catchment') GROUP BY 1,2").fetchall(),flush=True)
if __name__=='__main__':run()
