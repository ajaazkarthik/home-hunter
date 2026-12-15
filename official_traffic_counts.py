"""TfNSW station reference and annual average count exports; no traffic interpolation."""
import csv,collections,hashlib,math
import property_size as s,official_site_context as o,official_extra_context as e
from twice_weekly.sales import split_address,street_key
ROOT=s.ROOT/'data/official_market_sources'
STATIONS=ROOT/'traffic_stations_official.csv'
COUNTS=ROOT/'traffic_yearly_official.csv'
SOURCE='https://data.nsw.gov.au/data/dataset/2-nsw-roads-traffic-volume-counts-api'
def run(ds=None):
 if ds is None:ds=[d for d in s.current_review()['dossiers'].values() if d.get('availability')=='Observed in REA sale search; availability not independently verified']
 by=collections.defaultdict(list);raw=0
 with COUNTS.open(encoding='utf-8-sig',newline='') as f:
  for r in csv.DictReader(f):
   raw+=1
   if r['period']!='ALL DAYS' or r['traffic_direction_name']!='PRESCRIBED AND COUNTER' or r['classification_type'] not in ('ALL VEHICLES','UNCLASSIFIED') or r['count_type']!='TRAFFIC COUNT' or r['partial_year']!='false' or r['publish']!='1':continue
   try:year=int(r['year']);v=float(r['traffic_count'])
   except ValueError:continue
   if not 2006<=year<=2025 or v<=0:continue
   by[r['station_key']].append((year,r['classification_type']=='ALL VEHICLES',r))
 stats={}
 for k,v in by.items():
  y,c=max((y,c) for y,c,_ in v);rows=[r for yy,cc,r in v if yy==y and cc==c]
  vals={r['traffic_count'] for r in rows}
  if len(vals)!=1:continue
  r=rows[0]
  stats[k]={'year':y,'vehicles_per_day':float(r['traffic_count']),'classification':r['classification_type'],'direction':r['traffic_direction_name'],'period':r['period'],'partial_year':r['partial_year'],'data_availability_code':r['data_availability'],'data_reliability_code':r['data_reliability'],'data_quality_indicator':r['data_quality_indicator']}
 stations=[]
 with STATIONS.open(encoding='utf-8-sig',newline='') as f:
  for r in csv.DictReader(f):
   if r['station_key'] not in stats:continue
   try:p=(float(r['wgs84_longitude']),float(r['wgs84_latitude']))
   except ValueError:continue
   if not 140<p[0]<154 or not -38<p[1]<-28:continue
   stations.append((p,dict(stats[r['station_key']],station_key=r['station_key'],station_name=r['full_name'],road=r['road_name'],suburb=r['suburb'],station_quality_code=r['quality_rating']),street_key(r['road_name_base']+' '+r['road_name_type'])))
 digests={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (STATIONS,COUNTS)}
 print('TRAFFIC',raw,len(stations),flush=True)
 for d in ds:
  p=o.point(d)
  if not p:continue
  xy=tuple(p['xy']);a=split_address(d['address']);hits=[]
  for loc,q,k in stations:
   dist=e.dist(xy,loc)
   if dist<=2000:hits.append((dist,q,k))
  hits.sort(key=lambda t:t[0])
  def make(h):return dict(h[1],distance_m=round(h[0]))
  same=[h for h in hits if a and a[2]==h[2] and str(h[1]['suburb']).casefold()==a[3].casefold()]
  q=dict(status='NEARBY_MEASURED_STATION' if hits else 'NO_QUALIFYING_STATION_WITHIN_2KM',source=SOURCE,source_files_sha256=digests,qualified_station_count=len(stations),nearest_station=make(hits[0]) if hits else None,same_named_road_station=make(same[0]) if same else None,scope='Latest available non-partial calendar-year all-days two-direction traffic count through 2025 at measured station, not subject frontage. Source quality/availability codes retained, not interpreted. May be years old; no extrapolation.')
  e.save([d],'traffic_volume', {xy:q})
 missing=[d for d in ds if not o.point(d)]
 if missing:e.save(missing,'traffic_volume',{})
if __name__=='__main__':run()
