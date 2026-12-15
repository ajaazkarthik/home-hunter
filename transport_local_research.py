"""Original TfNSW timetable; local distance and dated departure counts, no live service claims."""
import collections,csv,datetime,hashlib,io,json,pathlib,sqlite3,zipfile
import official_site_context as o,official_extra_context as e,property_size as s
from contextlib import closing
from listing_facts import address_key
ROOT=s.ROOT
ZIP=ROOT/'data/official_market_sources/bus_gtfs.zip'
URL='https://api.transport.nsw.gov.au/v1/gtfs/schedule/buses'
DAY='20261214' # Next ordinary Monday represented in this downloaded snapshot
def read(z,name):
 return csv.DictReader(io.TextIOWrapper(z.open(name+'.txt'),encoding='utf-8-sig'))
def run(ds=None):
 if ds is None:ds=[d for d in s.current_review()['dossiers'].values() if d.get('availability')=='Observed in REA sale search; availability not independently verified']
 pts=e.points(ds)
 pids=collections.defaultdict(list);stop_data={};cells=collections.defaultdict(list)
 with zipfile.ZipFile(ZIP) as z:
  for a in read(z,'stops'):
   if a['location_type'] not in ('','0'):continue
   try:p=(float(a['stop_lon']),float(a['stop_lat']))
   except ValueError:continue
   stop_data[a['stop_id']]=(p,a['stop_name']);cells[(int(p[0]*100),int(p[1]*100))].append(a['stop_id'])
  for p in pts:
   x,y=p;hits=[]
   for i in range(int(x*100)-1,int(x*100)+2):
    for j in range(int(y*100)-1,int(y*100)+2):
     for k in cells.get((i,j),[]):
      v=e.dist(p,stop_data[k][0])
      if v<=500:hits.append((v,k))
   pids[p]=sorted(hits)
  wanted={k for v in pids.values() for _,k in v}
  service={a['service_id'] for a in read(z,'calendar') if a['start_date']<=DAY<=a['end_date'] and a['monday']=='1'}
  for a in read(z,'calendar_dates'):
   if a['date']==DAY:
    if a['exception_type']=='1':service.add(a['service_id'])
    elif a['exception_type']=='2':service.discard(a['service_id'])
  routes={a['route_id']:a['route_short_name'] for a in read(z,'routes') if a['route_type']=='3' or a['route_type'].startswith('7')}
  trips={a['trip_id']:(a['route_id'],a.get('direction_id'),a.get('trip_headsign')) for a in read(z,'trips') if a['service_id'] in service and a['route_id'] in routes}
  departures=collections.defaultdict(dict)
  total=0
  for a in read(z,'stop_times'):
   k=a['stop_id'];trip=a['trip_id']
   if k not in wanted or trip not in trips or a['pickup_type'] not in ('','0'):continue
   try:h,m,sec=map(int,a['departure_time'].split(':'));minute=h*60+m+sec/60
   except ValueError:continue
   if 7*60<=minute<19*60:
    departures[k][trip]=minute;total+=1
  print('TIMETABLE',len(stop_data),len(wanted),len(trips),total,flush=True)
 digest=hashlib.sha256(ZIP.read_bytes()).hexdigest();result={}
 for p,hits in pids.items():
  serving=[(v,k) for v,k in hits if departures[k]]
  q=dict(status='SCHEDULED_BOARDING_WITHIN_500M' if serving else 'NO_SCHEDULED_BOARDING_WITHIN_500M',source=URL,source_sha256=digest,service_date='2026-12-14',time_window='07:00–19:00 Sydney local timetable',scope='Straight-line distance, not walking route. Scheduled pickup opportunities, not real-time reliability; feed covers Sydney and outer metro contracts, not all bus services. No assumption of useful destination.',mapped_stop_count=len(hits),served_stop_count=len(serving))
  if serving:
   v,k=serving[0];d=departures[k];route_counts=collections.Counter(routes[trips[t][0]] for t in d)
   q.update(nearest_stop=stop_data[k][1],stop_id=k,distance_m=round(v),departures_7_to_19=len(d),departures_7_to_9=sum(420<=x<540 for x in d.values()),departures_per_hour_7_to_19=round(len(d)/12,1),routes=dict(route_counts.most_common(12)),route_count=len({trips[t][0] for t in d}))
  result[p]=q
 e.save(ds,'bus_service',result)
 print('CASE',next((result[tuple(o.point(d)['xy'])] for d in ds if d['address']=='5 Stephen Street, Blacktown'),None),flush=True)
if __name__=='__main__':run()
