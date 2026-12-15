"""Open NSW geospatial sources, independent of commercial estimates.
Run using .venv_spatial/bin/python; source archives refreshed on demand.
"""
import datetime,hashlib,io,json,math,os,pathlib,re,time,urllib.parse,urllib.request,zipfile
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
import shapefile
from shapely.geometry import shape,Point
from shapely import make_valid
from shapely.strtree import STRtree
from pyproj import CRS,Transformer
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';CACHE=D/'free_source_cache';CACHE.mkdir(exist_ok=True)
SCHOOL='https://data.nsw.gov.au/data/dataset/8b1e8161-7252-43d9-81ed-6311569cb1d7/resource/32d6f502-ddb1-45d9-b114-5e34ddfd33ac/download/catchments.zip'
HOT='https://bocsarblob.blob.core.windows.net/bocsar-open-data/CrimeToolHotspots.zip'
POI='https://maps.six.nsw.gov.au/arcgis/rest/services/public/NSW_POI/MapServer/0/query'
def now():return datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(timespec='seconds')
def atomic(p,obj):
 t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n');os.replace(t,p)
def get(url,limit=35_000_000):
 with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'NSWFirstHomeHunter/1.0'}),timeout=20) as r:
  b=r.read(limit+1)
  if len(b)>limit:raise ValueError('size limit')
  return b,r.headers.get('Last-Modified')
def archive(name,url):
 f=CACHE/(name+'.zip');meta=CACHE/(name+'_receipt.json')
 try:
  if meta.exists() and f.exists() and time.time()-meta.stat().st_mtime<7*86400:return zipfile.ZipFile(f),json.loads(meta.read_text())
  b,modified=get(url);z=zipfile.ZipFile(io.BytesIO(b))
  if not any(n.endswith('.shp') for n in z.namelist()):raise ValueError('Missing shapefiles')
  tmp=f.with_suffix('.tmp');tmp.write_bytes(b);os.replace(tmp,f)
  m={'status':'FETCHED','retrieved_at':now(),'source':url,'last_modified':modified,'sha256':hashlib.sha256(b).hexdigest()}
  atomic(meta,m);return z,m
 except Exception as e:
  if not f.exists():raise
  m=json.loads(meta.read_text()) if meta.exists() else {'source':url,'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'retrieved_at':None}
  return zipfile.ZipFile(f),{**m,'status':'FAILED_USING_CACHE','error':str(e)[:200]}
def layer(z,stem,points):
 r=shapefile.Reader(shp=io.BytesIO(z.read(stem+'.shp')),shx=io.BytesIO(z.read(stem+'.shx')),dbf=io.BytesIO(z.read(stem+'.dbf')))
 transform=Transformer.from_crs('EPSG:4326',CRS.from_wkt(z.read(stem+'.prj').decode()),always_xy=True)
 queries=[Point(*transform.transform(p['lon'],p['lat'])) for p in points]
 geometries=[];records=[]
 for sr in r.iterShapeRecords():
  if not sr.shape.points:continue
  g=shape(sr.shape.__geo_interface__)
  if not g.is_valid:g=make_valid(g)
  if not g.is_empty:geometries.append(g);records.append(sr.record.as_dict())
 tree=STRtree(geometries)
 return [[records[int(j)] for j in tree.query(p,predicate='intersects')] for p in queries]
def school_matches(z,points):
 result=[{'primary':[],'secondary':[],'future':[]} for _ in points]
 for kind in ('primary','secondary','future'):
  for i,found in enumerate(layer(z,'catchments_'+kind,points)):
   for a in found:
    grades={k:v for k,v in a.items() if (k=='KINDERGART' or k.startswith('YEAR')) and v not in (0,'N','',None)}
    result[i][kind].append({'school':a['USE_DESC'],'school_code':a['USE_ID'],'type':a['CATCH_TYPE'],'grades':grades,'added':a['ADD_DATE']})
 return result
def crime_matches(z,points):
 out=[{} for _ in points];stems=sorted(n[:-4] for n in z.namelist() if n.endswith('.shp'))
 if len(stems)!=11:raise ValueError('Expected 11 offence shapefiles')
 for stem in stems:
  for i,found in enumerate(layer(z,stem,points)):
   out[i][stem]={'mapped_density':sorted(set(str(a['Density']) for a in found)),'note':'No mapped contour is not zero crime' if not found else 'Published area density category; not property incident count'}
 return out
def distance(lat,lon,y,x):
 a=math.sin(math.radians(y-lat)/2)**2+math.cos(math.radians(lat))*math.cos(math.radians(y))*math.sin(math.radians(x-lon)/2)**2
 return 6371000*2*math.asin(min(1,math.sqrt(a)))
def poi(p):
 lat,lon=p['lat'],p['lon'];dy=1500/110500;dx=1500/(110500*math.cos(math.radians(lat)))
 q={'f':'json','where':'1=1','geometry':f'{lon-dx},{lat-dy},{lon+dx},{lat+dy}','geometryType':'esriGeometryEnvelope','inSR':4326,'outSR':4326,'spatialRel':'esriSpatialRelIntersects','outFields':'poiname,poitype,poigroup','returnGeometry':'true'}
 try:
  raw,_=get(POI+'?'+urllib.parse.urlencode(q),3_000_000);d=json.loads(raw)
  if d.get('error') or d.get('exceededTransferLimit'):raise ValueError('Incomplete spatial query: '+str(d.get('error','transfer limit')))
  features=[]
  for f in d['features']:
   a=f['attributes'];g=f.get('geometry',{});typ=a.get('poitype','')
   if typ.lower()=='parking area' or not any(x in typ.lower() for x in ('park','sports field','playground','shopping centre','medical','hospital','child care','library','recreation','swimming')):continue
   if not isinstance(g.get('x'),(float,int)) or not isinstance(g.get('y'),(float,int)):continue
   dist=distance(lat,lon,g['y'],g['x'])
   if dist<=1500:features.append({'name':a.get('poiname') or '(unnamed)','type':typ,'straight_line_m':round(dist)})
  return {'status':'FETCHED','checked_on':now(),'source':POI,'within_1500m':sorted(features,key=lambda x:x['straight_line_m'])}
 except Exception as e:return {'status':'ERROR','source':POI,'error':str(e)[:180]}
def run():
 src=json.loads((D/'nsw_official_parcels_current.json').read_text())
 points=[x for x in src['properties'] if str(x.get('verification','')).startswith('ADDRESS_POINT_MATCHED') and isinstance(x.get('lat'),(float,int)) and isinstance(x.get('lon'),(float,int))]
 oldpath=D/'free_spatial_evidence.json';old=json.loads(oldpath.read_text()) if oldpath.exists() else {}
 oldrows={x['address']:x for x in old.get('rows',[])}
 school,sm=archive('catchments',SCHOOL);hot,hm=archive('hotspots',HOT)
 schools=school_matches(school,points);crimes=crime_matches(hot,points)
 rows=[]
 for i,p in enumerate(points):
  prior=oldrows.get(p['address'],{}).get('poi',{});check=prior.get('checked_on','')
  try:fresh=prior.get('status')=='FETCHED' and (datetime.datetime.now(ZoneInfo('Australia/Sydney'))-datetime.datetime.fromisoformat(check)).days<14
  except (ValueError,TypeError):fresh=False
  rows.append({'address':p['address'],'address_scope':p['verification'],'school_catchments':schools[i],'crime_hotspots':crimes[i],'poi':prior if fresh else None})
 missing=[i for i,r in enumerate(rows) if r['poi'] is None]
 with ThreadPoolExecutor(max_workers=2) as pool:
  for i,res in zip(missing,pool.map(poi,[points[i] for i in missing])):
   rows[i]['poi']=res
 result={'generated':now(),'sources':{'school':sm,'crime':hm,'poi':{'source':POI,'status':'FETCHED' if all(r['poi']['status']=='FETCHED' for r in rows) else 'PARTIAL'}},'rows':rows,'limitations':'Point intersections only, catchment grade/commencement conditions apply; verify School Finder. Crime hotspots are density contours, not crime probability or address-level offences. POI midpoint straight-line distances not walking routes or quality.'}
 atomic(oldpath,result)
 print('SPATIAL',len(rows),'catchments',sum(bool(r['school_catchments']['primary'] and r['school_catchments']['secondary']) for r in rows),'crime',sum(bool(r['crime_hotspots']) for r in rows),'poi',sum(r['poi']['status']=='FETCHED' for r in rows),flush=True)
 if any(m['status']=='FAILED_USING_CACHE' for m in (sm,hm)) or result['sources']['poi']['status']=='PARTIAL':raise SystemExit(1)
if __name__=='__main__':run()
