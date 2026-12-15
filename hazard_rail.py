"""Dated property-point hazard overlays and nearest GTFS rail station with network walk time."""
import csv,datetime,io,json,math,pathlib,time,urllib.parse,urllib.request,zipfile
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
from commute_official import load_api_key
ROOT=pathlib.Path(__file__).resolve().parent; D=ROOT/'data'
BASE='https://mapprod3.environment.nsw.gov.au/arcgis/rest/services/ePlanning/Planning_Portal_Hazard/MapServer'
RAIL='https://api.transport.nsw.gov.au/v1/gtfs/schedule/'
ROUTE='https://routing.openstreetmap.de/routed-foot/route/v1/driving/'
def now():return datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(timespec='seconds')
def read(url,params=None,headers=None,limit=45000000):
 if params:url+='?'+urllib.parse.urlencode(params)
 req=urllib.request.Request(url,headers={'User-Agent':'NSWFirstHomeHunter/1.0 (private buyer research)',**(headers or {})})
 with urllib.request.urlopen(req,timeout=12) as r:b=r.read(limit+1)
 if len(b)>limit:raise ValueError('Response size limit')
 return b
def station_feed():
 out={};sources={}
 for feed in ('sydneytrains','nswtrains'):
  p=D/('rail_'+feed+'_stops.json')
  try:
   if not p.exists() or time.time()-p.stat().st_mtime>7*86400:
    k=load_api_key()
    if not k:raise ValueError('No authorised TfNSW key')
    with zipfile.ZipFile(io.BytesIO(read(RAIL+feed,headers={'Authorization':'apikey '+k}))) as z:
     stops=list(csv.DictReader(io.TextIOWrapper(z.open('stops.txt'),encoding='utf-8-sig')))
    p.write_text(json.dumps({'source':RAIL+feed,'stops':stops,'fetched':now()}))
   d=json.loads(p.read_text());sources[feed]={'source':d['source'],'fetched':d.get('fetched') or datetime.datetime.fromtimestamp(p.stat().st_mtime,ZoneInfo('Australia/Sydney')).isoformat()}
   for x in d['stops']:
    if x.get('location_type')!='1' or 'station' not in x.get('stop_name','').casefold():continue
    # Sydney Trains feed includes regional stations; exclude non-rail stop labels.
    if any(w in x['stop_name'].casefold() for w in ('coach','bus stop','light rail','metro')):continue
    try:out.setdefault(x['stop_id'],{'name':x['stop_name'],'lat':float(x['stop_lat']),'lon':float(x['stop_lon'])})
    except (KeyError,ValueError):pass
  except Exception as e:sources[feed]={'error':type(e).__name__}
 return list(out.values()),sources
def distance(a,b,c,d):
 r=math.pi/180;h=math.sin((c-a)*r/2)**2+math.cos(a*r)*math.cos(c*r)*math.sin((d-b)*r/2)**2
 return 6371*2*math.asin(min(1,math.sqrt(h)))
def overlay(lat,lon,i):
 try:
  q={'f':'json','geometry':f'{lon},{lat}','geometryType':'esriGeometryPoint','inSR':'4326','spatialRel':'esriSpatialRelIntersects','outFields':'*','returnGeometry':'false'}
  d=json.loads(read(f'{BASE}/{i}/query',q,limit=1500000))
  if 'error' in d or 'features' not in d:raise ValueError('No valid layer response')
  rows=[x.get('attributes',{}) for x in d['features']]
  labels=[str(x.get('d_Category') or x.get('LAY_CLASS') or x.get('EPI_NAME') or x.get('Category') or 'Mapped feature') for x in rows]
  return {'status':'MAPPED AT ADDRESS POINT' if rows else 'NO INTERSECTION AT ADDRESS POINT — NOT CLEARED','features':labels,'source':f'{BASE}/{i}','checked_on':now()}
 except Exception as e:return {'status':'UNKNOWN — query failed','error':type(e).__name__,'source':f'{BASE}/{i}'}
def hazard(p):
 lat,lon=p.get('lat'),p.get('lon')
 if lat is None or lon is None:return {'address':p['address'],'flood':{'status':'UNKNOWN — no exact coordinates'},'bushfire':{'status':'UNKNOWN — no exact coordinates'}}
 return {'address':p['address'],'lat':lat,'lon':lon,'flood':overlay(lat,lon,230),'bushfire':overlay(lat,lon,229)}
def rail(row,stations):
 if 'lat' not in row or not stations:return {'status':'UNKNOWN — no exact coordinates or rail data'}
 a,b=row['lat'],row['lon'];s=min(stations,key=lambda x:distance(a,b,x['lat'],x['lon']))
 km=distance(a,b,s['lat'],s['lon'])
 out={'status':'NEAREST BY STRAIGHT-LINE DISTANCE','station':s['name'],'straight_km':round(km,2),'station_lat':s['lat'],'station_lon':s['lon'],'walk_minutes':None,'route_km':None}
 try:
  r=json.loads(read(ROUTE+f'{b},{a};{s["lon"]},{s["lat"]}',{'overview':'false','alternatives':'false','steps':'false'},limit=500000))
  if r.get('code')!='Ok' or not r.get('routes'):raise ValueError('No route')
  q=r['routes'][0];out.update(walk_minutes=round(q['duration']/60,1),route_km=round(q['distance']/1000,2),route_source=ROUTE,checked_on=now())
 except Exception as e:out['route_status']='UNKNOWN — route unavailable: '+type(e).__name__
 return out
def run():
 stations,sources=station_feed()
 print('STATIONS',len(stations),flush=True)
 props=json.loads((D/'nsw_official_parcels_current.json').read_text())['properties']
 # dedupe by exact input address, retain exact matched coordinates only
 seen={}
 for p in props:
  if 'ADDRESS_POINT_MATCHED' not in p.get('verification',''):p={**p,'lat':None,'lon':None}
  seen[p['address']]=p
 with ThreadPoolExecutor(max_workers=3) as pool: rows=list(pool.map(hazard,seen.values()))
 # public OSM routing service modest request rate; one request per property, no retries.
 for x in rows:
  x['rail']=rail(x,stations)
  if 'lat' in x:time.sleep(1.1)
 doc={'generated':now(),'method':'NSW planning mapped point intersections, not full-parcel clearance; council flood mapping incl. overland flow still needed. Nearest GTFS train station by straight-line distance, walking route estimate to station point, not necessarily fastest station or accessible entrance. OSM routing not live traffic.','rail_sources':sources,'rows':rows}
 tmp=D/'hazard_rail_current.tmp';tmp.write_text(json.dumps(doc,indent=2));tmp.replace(D/'hazard_rail_current.json')
 print('HAZARD_RAIL',len(rows),'flood responses',sum('INTERSECTION' in x['flood']['status'] or 'MAPPED AT' in x['flood']['status'] for x in rows),'bushfire responses',sum('INTERSECTION' in x['bushfire']['status'] or 'MAPPED AT' in x['bushfire']['status'] for x in rows),'walk routes',sum(x['rail'].get('walk_minutes') is not None for x in rows),flush=True)
if __name__=='__main__':run()
