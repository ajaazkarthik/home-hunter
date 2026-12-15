"""Official ABS G37 SA1 area statistics only; never identify individual social tenants."""
import collections,datetime,gzip,hashlib,json,sqlite3,urllib.request,urllib.parse,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent;DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
URL='https://geo.abs.gov.au/arcgis/rest/services/Hosted/ABS_2021_Census_G37_SA1/FeatureServer/0/query'
FIELDS='sa1_code_2021,total_total,r_st_h_auth_total,r_com_hp_total,r_tot_total,area_albers_sqkm'
VERSION='ABS_G37_SA1_2021_V1'
def attach(c,key,xy):
 if not xy or not c.execute("select 1 from sqlite_master where name='monitor_neighbourhood_tenure'").fetchone():return None
 r=c.execute('select payload from monitor_neighbourhood_tenure where dwelling_key=? and version=?',(key,VERSION)).fetchone()
 if not r:return None
 q=json.loads(r[0]);return q if q['point']==list(xy) else None
def query(pts):
 q=dict(f='geojson',geometry=json.dumps(dict(points=pts,spatialReference=dict(wkid=4326))),geometryType='esriGeometryMultipoint',inSR=4326,spatialRel='esriSpatialRelIntersects',outFields=FIELDS,returnGeometry='true',outSR=4326)
 req=urllib.request.Request(URL,data=urllib.parse.urlencode(q).encode(),headers={'User-Agent':'NSWFirstHomeHunter/1.0 personal research'})
 with urllib.request.urlopen(req,timeout=35) as f:body=f.read(10000000)
 data=json.loads(body)
 if data.get('type')!='FeatureCollection' or data.get('exceededTransferLimit') or 'error' in data:raise ValueError('Invalid or truncated ABS response')
 return data['features'],hashlib.sha256(body).hexdigest(),body
def main():
 from shapely.geometry import shape,Point
 from shapely import make_valid
 import official_site_context as site
 with sqlite3.connect(DB,timeout=30) as c:
  rid=c.execute("select value from monitor_state where name='inventory_review_id'").fetchone()[0]
  doc=json.loads(gzip.decompress(c.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(rid,)).fetchone()[0]))
  c.execute('create table if not exists monitor_neighbourhood_tenure(dwelling_key text,version text,payload text,primary key(dwelling_key,version))')
  c.execute('create table if not exists monitor_neighbourhood_tenure_sources(digest text primary key,source text,observed_at text,response_gzip blob)')
  targets=[]
  for k,d in doc['dossiers'].items():
   if not site.active(d):continue
   p=site.point(d)
   if p and not attach(c,k,p['xy']):targets.append((k,list(p['xy'])))
 print('SA1 targets',len(targets),flush=True)
 counts=collections.Counter()
 for i in range(0,len(targets),35):
  batch=targets[i:i+35]
  try:
   features,sha,body=query([xy for k,xy in batch]);geoms=[(make_valid(shape(x['geometry'])),x['properties']) for x in features]
  except Exception as e:print('batch failed',i,type(e).__name__,str(e)[:100],flush=True);counts['SOURCE_ERROR']+=len(batch);continue
  now=datetime.datetime.now().astimezone().isoformat()
  with sqlite3.connect(DB,timeout=30) as c:
   c.execute('insert or ignore into monitor_neighbourhood_tenure_sources values(?,?,?,?)',(sha,URL,now,gzip.compress(body)))
   for k,xy in batch:
    hits={str(a['sa1_code_2021']):a for g,a in geoms if g.covers(Point(*xy))}
    r=dict(status='NO_UNIQUE_SA1',point=xy,version=VERSION,reference_year=2021,source=URL,source_digest=sha,retrieved_at=now,points=0,scope='SA1 census aggregate, not current addresses or safety. ABS perturbation; no household identification or distance estimate.')
    if len(hits)==1:
     a=next(iter(hits.values()));total=a.get('total_total');pub=a.get('r_st_h_auth_total');com=a.get('r_com_hp_total')
     if all(isinstance(v,int) and v>=0 for v in (total,pub,com)) and total>=50 and pub+com<=total:
      r.update(status='SA1_AREA_CONTEXT',sa1_code=a['sa1_code_2021'],occupied_households=total,area_sqkm=a.get('area_albers_sqkm'),public_share_pct=round(pub/total*100,1),community_share_pct=round(com/total*100,1),combined_share_pct=round((pub+com)/total*100,1))
     else:r.update(status='SMALL_OR_UNQUALIFIED_AREA',sa1_code=a['sa1_code_2021'])
    counts[r['status']]+=1;c.execute('insert or replace into monitor_neighbourhood_tenure values(?,?,?)',(k,VERSION,json.dumps(r)))
  print('SA1',min(i+35,len(targets)),dict(counts),flush=True);time.sleep(.25)
 print('FINAL',dict(counts),flush=True)
if __name__=='__main__':main()
