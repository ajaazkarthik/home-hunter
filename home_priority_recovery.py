"""One-time coordinate-bound transport and BOCSAR recovery; free existing sources."""
import collections,datetime,gzip,hashlib,json,sqlite3,subprocess,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import official_site_context as site, hazard_rail as rail, commute_official as trip
ROOT=Path(__file__).resolve().parent; DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
TABLE='monitor_home_priority_recovery'
def now():return datetime.datetime.now().astimezone().isoformat()
def load(c):
 if not c.execute("select 1 from sqlite_master where name=?",(TABLE,)).fetchone():return {}
 return {k:json.loads(v) for k,v in c.execute('select dwelling_key,payload from '+TABLE)}
def attach(d,k,records):
 q=records.get(k);p=site.point(d)
 if not q or not p or list(p['xy'])!=q.get('xy'):return None
 # Timetable evidence must not silently become a permanent current journey.
 try:
  age=(datetime.date.today()-datetime.date.fromisoformat(q['commute']['journey_date'])).days
 except (ValueError,KeyError,TypeError):age=999
 if age>7 or age < -7:
  q={**q,'commute':{**q['commute'],'status':'STALE_RECHECK_REQUIRED','value':None}}
 return q
def run():
 import home_review_agent as h
 j=h.extract();h.process(j,h.read(h.ROOT/'home_review_baseline.json'))
 with sqlite3.connect(DB,timeout=30) as c:
  doc=json.loads(gzip.decompress(c.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(j['rid'],)).fetchone()[0]))
  targets=[x for x in j['rows'] if not x['inactive'] and x['address_resolved'] and (not x['station'][0] or not x['trip'] or x['crime']=='UNKNOWN' or x['near'] is None)]
  old=load(c)
  c.execute('create table if not exists '+TABLE+'(dwelling_key text primary key,payload text not null)')
 points=[];unresolved=[]
 for x in targets:
  p=site.point(doc['dossiers'][x['k']])
  if not p:unresolved.append(x['a']);continue
  if x['k'] in old and old[x['k']].get('xy')==list(p['xy']):continue
  points.append(dict(key=x['k'],address=x['a'],lon=p['xy'][0],lat=p['xy'][1],point=p))
 print('targets',len(targets),'new exact',len(points),'no usable site point',len(unresolved),flush=True)
 if not points:return
 stations,sources=rail.station_feed()
 if not stations:raise RuntimeError('No rail feed available')
 # Read archived BOCSAR contours and high density distances in spatial environment.
 script="""import json,sys,zipfile,hashlib
from free_spatial_sources import CACHE,crime_matches
import nearby_hotspots as n
p=json.load(sys.stdin);m=json.loads((CACHE/'hotspots_receipt.json').read_text());z=CACHE/'hotspots.zip'
assert hashlib.sha256(z.read_bytes()).hexdigest()==m['sha256']
with zipfile.ZipFile(z) as f: hits=crime_matches(f,p)
for x in p:x['key']=n.key((x['lon'],x['lat']))
near=n.run(p)['rows']
print(json.dumps([dict(hits=h,near=near[x['key']],source=m) for x,h in zip(p,hits,strict=True)]))"""
 r=subprocess.run([str(ROOT/'.venv_spatial/bin/python'),'-c',script],input=json.dumps(points),text=True,capture_output=True,check=True,timeout=90)
 spatial=json.loads(r.stdout);key=trip.load_api_key();day=trip.next_weekday()
 def base(p,s):
  a,b=p['lat'],p['lon'];st=min(stations,key=lambda x:rail.distance(a,b,x['lat'],x['lon']))
  station=dict(status='NEAREST BY STRAIGHT-LINE DISTANCE',station=st['name'],straight_km=round(rail.distance(a,b,st['lat'],st['lon']),2),walk_minutes=None,route_km=None,station_lat=st['lat'],station_lon=st['lon'],sources=sources)
  highs=sorted(k.split('_202')[0] for k,v in s['hits'].items() if 'High Density' in v['mapped_density'])
  return dict(address=p['address'],xy=[b,a],point=p['point'],checked_at=now(),station=station,crime=dict(status='HIGH_AT_POINT' if highs else 'NO_HIGH_AT_POINT',high=highs,near=s['near'],contours=s['hits'],source=s['source']),commute=dict(status='PENDING',source=trip.API,journey_date=day.isoformat(),destination='Central Parramatta reference coordinates',am=[],pm=[]))
 items=[(p,base(p,s)) for p,s in zip(points,spatial,strict=True)]
 def save(p,q):
  with sqlite3.connect(DB,timeout=30) as c,c:c.execute('insert or replace into '+TABLE+' values(?,?)',(p['key'],json.dumps(q)))
 for p,q in items:save(p,q)
 print('saved offline rail and crime',len(items),flush=True)
 def fetch(item):
  p,q=item;c=q['commute'];loc=(p['lat'],p['lon'])
  if not key:c['status']='NO_API_KEY';save(p,q);return c['status']
  for n,o,d,t in [('am',loc,trip.PARRAMATTA_BENCHMARK,'0730'),('pm',trip.PARRAMATTA_BENCHMARK,loc,'1730')]:
   try:
    params=trip.query_parameters(o,d,day,t);raw=trip.call_api(params,key);c[n]=trip.summaries(raw)
    c[n+'_response_sha256']=hashlib.sha256(json.dumps(raw,sort_keys=True).encode()).hexdigest()
    c[n+'_request']=params
   except Exception as e:c[n+'_error']=type(e).__name__+': '+str(e)[:100]
   time.sleep(.4)
  c['status']='PLANNED_TWO_WAY' if c['am'] and c['pm'] else 'NO_COMPLETE_JOURNEY'
  if c['status']=='PLANNED_TWO_WAY':c['value']=[c[n][0]['planned_minutes'] for n in ('am','pm')]
  save(p,q);return c['status']
 # Sequential batches, max 2 concurrent, stop on repeated access failures.
 counts=collections.Counter()
 for i in range(0,len(items),8):
  with ThreadPoolExecutor(max_workers=2) as pool:counts.update(pool.map(fetch,items[i:i+8]))
  print('commute attempts',min(i+8,len(items)),dict(counts),flush=True)
  if counts['NO_COMPLETE_JOURNEY']>=8 and not counts['PLANNED_TWO_WAY']:break
 with sqlite3.connect(DB) as c:result=load(c)
 (ROOT/'reports/home_priority_transport_recovery_20261215.json').write_text(json.dumps(dict(review=j['rid'],unresolved=unresolved,results=result),indent=2))
 print('FINAL',dict(counts),flush=True)
if __name__=='__main__':run()
