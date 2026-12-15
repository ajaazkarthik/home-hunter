"""Separate official point map evidence from contract/council warnings. Preserve frozen dossiers."""
import json,sqlite3,gzip,datetime,hashlib,collections,sys,time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo
import official_site_context as site
from hazard_rail import read,BASE
ROOT=Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
LAYERS={'flood':230,'bushfire':229}
def stamp():return datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(timespec='seconds')
def official(d,f):
 n=[n for n in d['notes'] if n.get('check')==f and isinstance(n.get('summary'),dict) and (str(n.get('source','')).rstrip('/')==f'{BASE}/{LAYERS[f]}' or (n.get('source')=='data/hazard_rail_current.json' and str(n['summary'].get('source','')).rstrip('/')==f'{BASE}/{LAYERS[f]}'))]
 return sorted(n,key=lambda n:n['summary'].get('checked_on') or n.get('date',''))[-1] if n else None
def code(n):
 s=(n or {}).get('summary',{}).get('status','')
 return 'H' if s=='MAPPED AT ADDRESS POINT' else 'N' if s.startswith('NO INTERSECTION AT ADDRESS POINT') else 'R'
def current(c):
 if not c.execute("select 1 from sqlite_master where name='monitor_hazard_reconciliation'").fetchone():return {}
 return {(k,f):json.loads(p) for k,f,p in c.execute('select dwelling_key,field,payload from monitor_hazard_reconciliation')}
def resolve(d,k,cache):
 p=site.point(d); out={}
 for f in LAYERS:
  n=official(d,f); old=code(n) if p else 'R'
  z=cache.get((k,f))
  if not p or not z or z.get('point')!=list(p['xy']):z=None
  fresh=z.get('code') if z else None
  # Failed rechecks never erase valid historical evidence; disagreement requires review.
  status=old if fresh not in ('H','N') else fresh
  conflict=old in ('H','N') and fresh in ('H','N') and old!=fresh
  if conflict:status='H' if 'H' in (old,fresh) else 'R'
  notes=[{'summary':n.get('summary'),'source':n.get('source'),'date':n.get('date'),'severity':n.get('severity')} for n in d['notes'] if n.get('check')==f and not isinstance(n.get('summary'),dict)]
  out[f]={'code':status,'archived_map_code':old,'archived_map':n,'fresh':z,'conflict':conflict,'other_evidence':notes,'point_scope':p.get('scope') if p else None}
 return out
def query(f,pts):
 url=f'{BASE}/{LAYERS[f]}/query'
 single=len(pts)==1
 q={'f':'json','geometry':','.join(map(str,pts[0])) if single else json.dumps({'points':pts,'spatialReference':{'wkid':4326}},separators=(',',':')),'geometryType':'esriGeometryPoint' if single else 'esriGeometryMultipoint','inSR':'4326','spatialRel':'esriSpatialRelIntersects'}
 q.update({'outFields':'*','returnGeometry':'false'} if single else {'returnCountOnly':'true'})
 raw=read(url,q,limit=2000000);data=json.loads(raw)
 if 'error' in data or ('features' not in data if single else not isinstance(data.get('count'),int)):raise ValueError('Invalid ArcGIS response')
 if single and (data.get('exceededTransferLimit') or not isinstance(data['features'],list)):raise ValueError('Incomplete response')
 return data
def batch(f,pts):
 out={}; receipts=[]
 def visit(ps):
  try:
   d=query(f,ps); receipt={'field':f,'points':ps,'response':d,'checked_at':stamp(),'source':f'{BASE}/{LAYERS[f]}/query'}
   digest=hashlib.sha256(json.dumps(receipt,sort_keys=True).encode()).hexdigest();receipt['digest']=digest;receipts.append(receipt)
   if len(ps)==1:
    out[tuple(ps[0])]={'code':'H' if d['features'] else 'N','features':[x.get('attributes',{}) for x in d['features']],'receipt':digest,'checked_at':receipt['checked_at'],'source':receipt['source']}
   elif d['count']==0:
    for p in ps:out[tuple(p)]={'code':'N','features':[],'receipt':digest,'checked_at':receipt['checked_at'],'source':receipt['source']}
   else:
    i=len(ps)//2;visit(ps[:i]);visit(ps[i:])
  except Exception as e:
   for p in ps:out[tuple(p)]={'code':'R','error':type(e).__name__+': '+str(e)[:150],'checked_at':stamp(),'source':f'{BASE}/{LAYERS[f]}/query'}
 visit(pts);return f,out,receipts
def run():
 with sqlite3.connect(DB) as c:
  state=dict(c.execute('select name,value from monitor_state'));rid=state['inventory_review_id'];run=state['current_search_run']
  D=json.loads(gzip.decompress(c.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(rid,)).fetchone()[0]))['dossiers']
 points={k:site.point(d) for k,d in D.items()};unique=sorted({tuple(p['xy']) for p in points.values() if p})
 # Small spatially ordered groups. Empty multipoint query proves no hit at any included point; positive groups split to exact points.
 tasks=[(f,unique[i:i+32]) for f in LAYERS for i in range(0,len(unique),32)]
 results={};receipts=[]
 with ThreadPoolExecutor(max_workers=3) as pool:
  for f,rs,rr in pool.map(lambda t:batch(*t),tasks):
   results.update({(f,p):v for p,v in rs.items()});receipts.extend(rr)
   print('checked',len(results),'of',2*len(unique),'queries',len(receipts),flush=True)
 archive=ROOT/'reports/hazard_recheck_raw_20261215.json.gz'
 archive.write_bytes(gzip.compress(json.dumps(receipts,separators=(',',':')).encode()))
 rows=[];stat=collections.Counter();changes=[]
 for k,d in D.items():
  p=points[k]
  for f in LAYERS:
   r=dict(results.get((f,tuple(p['xy'])),{'code':'R','error':'No result'}) if p else {'code':'R','error':'No exact official point'})
   r.update(point=list(p['xy']) if p else None,point_scope=p.get('scope') if p else None,review=rid,inventory_run=run)
   old=code(official(d,f)) if p else 'R'
   stat[(f,old,r['code'])]+=1
   if old!=r['code']:changes.append(dict(address=d['address'],field=f,old=old,new=r['code'],reason=r.get('error')))
   rows.append((k,f,json.dumps(r,sort_keys=True)))
 with sqlite3.connect(DB,timeout=30) as c,c:
  if dict(c.execute('select name,value from monitor_state'))['inventory_review_id']!=rid:raise ValueError('Inventory changed')
  c.execute('create table if not exists monitor_hazard_reconciliation(dwelling_key text,field text,payload text not null,primary key(dwelling_key,field))')
  c.executemany('insert or replace into monitor_hazard_reconciliation values(?,?,?)',rows)
 report=dict(review=rid,inventory_run=run,dossiers=len(D),official_points=sum(bool(p) for p in points.values()),unique_points=len(unique),query_count=len(receipts),counts=[dict(field=f,old=o,new=n,count=v) for (f,o,n),v in sorted(stat.items())],changes=changes,raw_archive=str(archive),raw_sha256=hashlib.sha256(archive.read_bytes()).hexdigest())
 (ROOT/'reports/hazard_reconciliation_20261215.json').write_text(json.dumps(report,indent=2));print(json.dumps(report)[:10000])
if __name__=='__main__':run()
