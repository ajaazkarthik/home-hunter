"""TfNSW official reporting-year 2021–2025 crash workbook, local point aggregation."""
import collections,hashlib,json,pathlib,zipfile,xml.etree.ElementTree as E
import property_size as s,official_site_context as o,official_extra_context as e
ROOT=s.ROOT;P=ROOT/'data/official_market_sources/crash_2021_2025.xlsx'
URL='https://opendata.transport.nsw.gov.au/data/dataset/06f9cf3d-0a9d-4098-b0f0-fa9efbdd3921/resource/5accfb16-ef51-4b07-b2de-e46761fac721/download/nsw_road_crash_data_2021-2025_crash.xlsx'
N={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
def run(ds=None):
 if ds is None:ds=[d for d in s.current_review()['dossiers'].values() if d.get('availability')=='Observed in REA sale search; availability not independently verified']
 pts=e.points(ds)
 cells=collections.defaultdict(list);seen=set();raw=valid=0;years=collections.Counter()
 with zipfile.ZipFile(P) as z:
  ss=[''.join(t.text or '' for t in a.findall('.//m:t',N)) for a in E.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si',N)]
  for _,r in E.iterparse(z.open('xl/worksheets/sheet1.xml'),events=('end',)):
   if not r.tag.endswith('}row'):continue
   d={c.get('r').rstrip('0123456789'):ss[int(v.text)] if c.get('t')=='s' else v.text for c in r.findall('m:c',N) if (v:=c.find('m:v',N)) is not None}
   r.clear()
   if raw==0:
    assert d['A']=='Crash ID' and d['T']=='Latitude' and d['U']=='Longitude' and d['D']=='Reporting year';raw+=1;continue
   raw+=1
   try:
    k=d['A'];x=float(d['U']);y=float(d['T']);year=int(d['D'])
    if k in seen or not 140<x<154 or not -38<y<-28 or not 2021<=year<=2025:continue
    seen.add(k);valid+=1;years[year]+=1
   except (KeyError,ValueError):continue
   q={'crash_id':k,'reporting_year':year,'crash_year':d.get('E'),'severity':d.get('C'),'street':(d.get('I','')+' '+d.get('J','')).strip(),'town':d.get('O')}
   cells[(int(x*100),int(y*100))].append(((x,y),q))
 print('IMPORT',raw-1,valid,dict(years),flush=True)
 h=hashlib.sha256(P.read_bytes()).hexdigest();result={}
 for p in pts:
  x,y=p;hits=[]
  for i in range(int(x*100)-1,int(x*100)+2):
   for j in range(int(y*100)-1,int(y*100)+2):
    for xy,q in cells.get((i,j),[]):
     v=e.dist(p,xy)
     if v<=500:hits.append(dict(q,distance_m=round(v)))
  hits.sort(key=lambda x:x['distance_m'])
  result[p]=dict(status='REPORTED_CRASH_CONTEXT',source=URL,sha256=h,reporting_years=[2021,2022,2023,2024,2025],source_rows=raw-1,geocoded_unique_rows=valid,count_within_500m=len(hits),count_within_100m=sum(x['distance_m']<=100 for x in hits),severity_counts=dict(collections.Counter(x['severity'] for x in hits)),nearest=hits[:5],scope='Reported geocoded crashes, not all incidents or probability. Reporting year may differ from crash year; 500m radius includes surrounding roads.')
 e.save(ds,'road_crash_history',result)
 print('CASE',next((result[tuple(o.point(d)['xy'])] for d in ds if d['address']=='5 Stephen Street, Blacktown'),None),flush=True)
if __name__=='__main__':run()
