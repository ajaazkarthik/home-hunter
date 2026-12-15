"""Bounded open-data footprint pilot. Never treat footprint as internal floor area."""
import json,hashlib,sqlite3,datetime as dt
from pathlib import Path
from shapely.geometry import shape,Polygon,box
from shapely.ops import transform,unary_union
from pyproj import Transformer
import property_size as p
from listing_facts import address_key
ROOT=Path(__file__).resolve().parent
DATA=ROOT/'data/phase2_pilots'
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
TARGETS={'105 Carroll Crescent, Plumpton':'plumpton','4 Dalray Street, Lalor Park':'lalor_park','8 Dyce Place, St Andrews':'st_andrews'}
def main():
 review=p.current_review()
 ds=review['dossiers']
 if isinstance(ds,dict):ds=list(ds.values())
 by={address_key(d['address']):d for d in ds}
 targets=[]
 for a,tag in TARGETS.items():
  d=by.get(address_key(a))
  lots=p.parcel_candidates(d) if d else []
  if len(lots)==1:targets.append((a,tag,lots[0]))
 p.fetch_geometry([t[2] for t in targets])
 project=Transformer.from_crs(4326,7856,always_xy=True).transform
 out=[]
 with sqlite3.connect(DB) as c:
  c.execute('CREATE TABLE IF NOT EXISTS monitor_building_footprint_evidence (evidence_id TEXT PRIMARY KEY,dwelling_key TEXT NOT NULL,payload TEXT NOT NULL)')
  for a,tag,lot in targets:
   f=DATA/f'overture_{tag}.geojson';raw=f.read_bytes();state=json.loads(Path(str(f)+'.state').read_text())
   r=c.execute('select payload from monitor_parcel_area_cache where lot_id=?',(lot['lotidstring'],)).fetchone()
   q={'address':a,'lot':lot['lotidstring'],'release':state['last_release'],'source':'https://overturemaps.org/','sha256':hashlib.sha256(raw).hexdigest(),'status':'NO_QUALIFIED_GEOMETRY','footprint_m2':None,'scope':'Mapped horizontal building footprint only; not internal floor area, dwelling size, approval or survey. No ranking effect.'}
   rings=json.loads(r[0]).get('geometry',{}).get('rings',[]) if r else []
   if len(rings)==1:
    parcel=Polygon(rings[0]);b=state['bbox'];bbox=transform(project,box(b['xmin'],b['ymin'],b['xmax'],b['ymax']))
    if parcel.is_valid and bbox.covers(parcel):
     inside=[];crossing=0;providers=set()
     for feat in json.loads(raw)['features']:
      g=transform(project,shape(feat['geometry']))
      if not g.is_valid or g.area<=0:continue
      overlap=parcel.intersection(g).area
      if overlap<=1:continue
      if overlap/g.area>=.99:
       inside.append(g)
       for s in feat.get('properties',{}).get('sources',[]) or []:providers.add(str(s.get('dataset') or s.get('provider') or 'unknown'))
      else:crossing+=1
     q.update(status='QUALIFIED_PARCEL_FOOTPRINT' if inside and not crossing else 'BOUNDARY_OR_COVERAGE_UNCERTAIN',building_count=len(inside),crossing_count=crossing,parcel_m2=round(parcel.area,1),footprint_m2=round(unary_union(inside).area,1) if inside and not crossing else None,providers=sorted(providers))
   q['observed_at']=dt.datetime.now(dt.timezone.utc).isoformat()
   eid=hashlib.sha256((address_key(a)+q['sha256']+lot['lotidstring']).encode()).hexdigest()
   c.execute('insert or ignore into monitor_building_footprint_evidence values(?,?,?)',(eid,address_key(a),json.dumps(q)))
   out.append(q)
 (ROOT/'reports/phase2_footprint_pilot.json').write_text(json.dumps(out,indent=2))
 print(json.dumps(out,indent=2))
if __name__=='__main__':main()
