import sys
from pathlib import Path
import os
os.chdir(Path(__file__).resolve().parent.parent)
sys.path.insert(0,str(Path.cwd()))
import json,re,collections,concurrent.futures,datetime,time,hashlib
from pathlib import Path
import building_age as a
from nsw_official_parcels import arc,ADDRESS,LOT
from twice_weekly import strata_register as s
from building_age_sources import atomic
from listing_facts import address_key
receipt=json.load(open('data/building_age_strata_bulk_receipt_20261213.json'))
targets=list(dict.fromkeys(x['address'] for x in receipt['misses']))
u='https://portal.spatial.nsw.gov.au/server/rest/services/StrataHub/FeatureServer/0/query'
ab={'ST':'STREET','RD':'ROAD','AVE':'AVENUE','DR':'DRIVE','CRES':'CRESCENT','CR':'CRESCENT','PL':'PLACE','CT':'COURT','CL':'CLOSE','CCT':'CIRCUIT','PDE':'PARADE','BVD':'BOULEVARD','BLVD':'BOULEVARD','LN':'LANE','TCE':'TERRACE','GR':'GROVE','HWY':'HIGHWAY'}
def full(addr):
 bits=addr.split(',')
 if len(bits)!=2:return None
 street=' '.join(bits[0].upper().split());sub=' '.join(bits[1].upper().split())
 if not re.fullmatch(r'(?:[0-9]+[A-Z]?/)?[0-9]+[A-Z]?(?:-[0-9]+[A-Z]?)? [A-Z0-9 .\'-]+',street):return None
 words=street.split();words[-1]=ab.get(words[-1],words[-1]);return ' '.join(words)+' '+sub
wanted={addr:full(addr) for addr in targets if full(addr)}
root=Path('data/building_age_unit_points');root.mkdir(exist_ok=True)
def get(batch):
 vals=sorted(set(batch));path=root/(hashlib.sha256('|'.join(vals).encode()).hexdigest()[:20]+'.json')
 if path.exists():return json.load(open(path))['features']
 where="UPPER(address) IN ("+','.join("'"+v.replace("'","''")+"'" for v in vals)+")"
 d=arc(ADDRESS,{'where':where,'outFields':'address,housenumber,gurasid','returnGeometry':'true','outSR':'4326','resultRecordCount':'1000'})
 if d.get('exceededTransferLimit'):raise RuntimeError('point batch truncated')
 atomic(path,d);return d['features']
idx=collections.defaultdict(list)
batches=[list(wanted.values())[i:i+15] for i in range(0,len(wanted),15)]
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
 for b,f in zip(batches,pool.map(get,batches)):
  for x in f:idx[x['attributes']['address'].upper()].append(x)
  print('POINT BATCH',len(b),len(f),flush=True)
items=[]
for addr,val in wanted.items():
 fs=idx.get(val,[])
 if len(fs)==1:items.append((addr,fs[0]))
print('EXACT POINTS',len(items),'of',len(targets),flush=True)
def spatial(item):
 addr,f=item;g=f['geometry'];x,y=g['x'],g['y']
 p=root/(str(f['attributes']['gurasid'])+'_scheme.json')
 try:
  if p.exists():d=json.load(open(p))
  else:
   d=arc(u,{'where':'1=1','geometry':f'{x},{y}','geometryType':'esriGeometryPoint','inSR':'4326','spatialRel':'esriSpatialRelIntersects','outFields':'planlabel,registrationdate,address,suburb,lottotal','returnGeometry':'false'})
   atomic(p,d);time.sleep(.5)
  rows={v['attributes']['planlabel']:v['attributes'] for v in d['features'] if v['attributes'].get('planlabel') and v['attributes'].get('registrationdate')}
  return addr,f,rows,None
 except Exception as e:return addr,f,{},str(e)
counts=collections.Counter();matches=[];points=[]
with a.connect() as c,concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
 for addr,f,rows,error in pool.map(spatial,items):
  g=f['geometry'];point=dict(address=addr,official_address=f['attributes']['address'],address_gurasid=f['attributes']['gurasid'],lat=g['y'],lon=g['x'],verification='EXACT_OFFICIAL_UNIT_OR_STREET_ADDRESS_POINT',claim_level='Exact address point; not registered title or lot')
  a.add(c,addr,'parcel','EVIDENCE',ADDRESS,point)
  points.append(point)
  if len(rows)==1:
   plan,r=next(iter(rows.items()));date=datetime.datetime.fromtimestamp(r['registrationdate']/1000,datetime.timezone.utc).date().isoformat()
   d=dict(plan=plan,registered=date,register_address=r.get('address'),lots=r.get('lottotal'),match='Unique official strata scheme polygon intersects exact official subject address point; scheme registration only')
   if abs(int(date[:4])-s.expected_year(plan))>=4:d['flag']='Possible re-registration; verify original plan'
   a.add(c,addr,'strata','EVIDENCE',u,d);counts['matched']+=1;matches.append(dict(address=addr,**d))
  else:counts['ambiguous' if rows else 'no_polygon' if not error else 'error']+=1
  if sum(counts.values())%15==0:print('SPATIAL',dict(counts),flush=True)
 c.commit()
atomic(Path('data/building_age_strata_unit_receipt_20261213.json'),dict(counts=counts,targets=len(targets),exact_points=len(items),matches=matches,points=points))
print('RESULT',dict(counts),flush=True)
