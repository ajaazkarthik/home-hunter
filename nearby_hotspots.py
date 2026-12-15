"""Offline BOCSAR high-density polygon distance, cached by archive and exact point."""
import json,hashlib,io,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CACHE=ROOT/'data/free_source_cache'
OUT=ROOT/'data/nearby_hotspots_current.json'
def run(points):
 import shapefile
 from shapely.geometry import shape,Point
 from shapely import make_valid
 from shapely.ops import transform
 from shapely.strtree import STRtree
 from pyproj import CRS,Transformer
 meta=json.loads((CACHE/'hotspots_receipt.json').read_text())
 path=CACHE/'hotspots.zip'
 with path.open('rb') as f:digest=hashlib.file_digest(f,'sha256').hexdigest()
 if digest!=meta['sha256']:raise ValueError('Archive digest mismatch')
 old=json.loads(OUT.read_text()) if OUT.exists() else {}
 rows=old.get('rows',{}) if old.get('sha256')==digest else {}
 pts=[p for p in points if p['key'] not in rows]
 if not pts:return old
 project=Transformer.from_crs(4326,7856,always_xy=True)
 qs=[Point(*project.transform(p['lon'],p['lat'])) for p in pts]
 result=[{} for _ in pts]
 with zipfile.ZipFile(path) as z:
  stems=sorted(n[:-4] for n in z.namelist() if n.endswith('.shp'))
  if len(stems)!=11:raise ValueError('Incomplete BOCSAR archive')
  for stem in stems:
   r=shapefile.Reader(shp=io.BytesIO(z.read(stem+'.shp')),shx=io.BytesIO(z.read(stem+'.shx')),dbf=io.BytesIO(z.read(stem+'.dbf')))
   tr=Transformer.from_crs(CRS.from_wkt(z.read(stem+'.prj').decode()),7856,always_xy=True)
   geoms=[]
   for sr in r.iterShapeRecords():
    if str(sr.record.as_dict().get('Density'))!='High Density' or not sr.shape.points:continue
    g=shape(sr.shape.__geo_interface__)
    if not g.is_valid:g=make_valid(g)
    if not g.is_empty:geoms.append(transform(tr.transform,g))
   tree=STRtree(geoms)
   for i,q in enumerate(qs):
    hits=tree.query(q,predicate='dwithin',distance=200)
    if len(hits):result[i][stem.split('_202')[0]]=round(min(q.distance(geoms[int(j)]) for j in hits),1)
 for p,res in zip(pts,result):rows[p['key']]=dict(status='CHECKED',categories=sorted(res),distances_m=res,scope='High-density contours within 200m of exact mapped address; straight-line GDA2020 MGA56; not crime incidents or safety clearance',source=meta['source'],archive_sha256=digest,source_date=meta['retrieved_at'][:10])
 doc=dict(sha256=digest,rows=rows)
 tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps(doc));tmp.replace(OUT);return doc
def key(point):
 return f"{point[0]:.7f},{point[1]:.7f}"
def point(d):
 p=(d.get('market',{}).get('official_extra_context',{}).get('road_context') or {}).get('point') or {}
 if p.get('scope') not in ('EXACT_NORMALIZED_ADDRESS_POINT','MATCHED_LOCATION_NOT_UNIT_OR_TITLE_VERIFIED'):return None
 xy=p.get('xy')
 return xy if isinstance(xy,list) and len(xy)==2 else None
def attach(ds):
 # Existing archive only; failed or missing exact points stay unknown, not clear.
 import subprocess,sys
 pts={}
 for d in ds:
  if xy:=point(d):pts[key(xy)]=dict(key=key(xy),lon=xy[0],lat=xy[1])
 if not pts:return
 try:
  r=subprocess.run([str(ROOT/'.venv_spatial/bin/python'),str(Path(__file__).resolve())],input=json.dumps(list(pts.values())),text=True,capture_output=True,check=True,timeout=100)
  rows=json.loads(r.stdout)['rows']
 except (OSError,ValueError,subprocess.SubprocessError):return
 for d in ds:
  if xy:=point(d):
   q=rows.get(key(xy))
   if q:d['nearby_crime_hotspots']={**q,'location_scope':(d['market']['official_extra_context']['road_context']['point']['scope'])}
if __name__=='__main__':
 import sys
 print(json.dumps(run(json.load(sys.stdin))))
