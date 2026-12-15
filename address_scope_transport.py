"""Station and limited site-level route evidence, never exact-unit clearance."""
import sqlite3,json,datetime,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import address_scope_recovery as ar, hazard_rail as rail, commute_official as tr
def run():
 with sqlite3.connect(ar.DB) as c:rows=ar.load(c)
 stations,sources=rail.station_feed()
 day=tr.next_weekday();key=tr.load_api_key()
 def save(k,z):
  with sqlite3.connect(ar.DB,timeout=30) as c,c:c.execute('update '+ar.TABLE+' set payload=? where dwelling_key=?',(json.dumps(z),k))
 todo=[]
 for k,z in rows.items():
  pt=z.get('point')
  if not pt or z.get('station'):continue
  lon,lat=pt['xy']
  if stations:
   s=min(stations,key=lambda s:rail.distance(lat,lon,s['lat'],s['lon']))
   z['station']={'station':s['name'],'straight_km':round(rail.distance(lat,lon,s['lat'],s['lon']),2),'walk_minutes':None,'scope':'Representative address/site point; straight-line distance, not walking route','source':sources}
  save(k,z)
  if 'morris st st marys' in k:todo.insert(0,(k,z))
  else:todo.append((k,z))
 print('station results',len(todo),flush=True)
 # User asked for all recoverable sites; bounded free official transit API.
 def fetch(item):
  k,z=item;lon,lat=z['point']['xy'];loc=(lat,lon);q=dict(source=tr.API,journey_date=day.isoformat(),scope='Site representative point to central Parramatta; unit access and actual commute not established')
  if not key:q['status']='NO_API_KEY'
  else:
   for name,o,d,t in [('am',loc,tr.PARRAMATTA_BENCHMARK,'0730'),('pm',tr.PARRAMATTA_BENCHMARK,loc,'1730')]:
    try:
     params=tr.query_parameters(o,d,day,t);raw=tr.call_api(params,key);q[name]=tr.summaries(raw);q[name+'_response_sha256']=hashlib.sha256(json.dumps(raw,sort_keys=True).encode()).hexdigest()
    except Exception as e:q[name+'_error']=type(e).__name__
   q['status']='PLANNED_SITE_TWO_WAY' if q.get('am') and q.get('pm') else 'NO_COMPLETE_JOURNEY'
   if q['status']=='PLANNED_SITE_TWO_WAY':q['value']=[q[x][0]['planned_minutes'] for x in ('am','pm')]
  z['commute']=q;save(k,z);print(k,q['status'],q.get('value'),flush=True)
 for i in range(0,len(todo),8):
  with ThreadPoolExecutor(max_workers=3) as p:list(p.map(fetch,todo[i:i+8]))
if __name__=='__main__':run()
