"""Exact official address point recovery for active properties without usable parcel-note points."""
import collections,sqlite3,pathlib,json,re,hashlib,time,datetime
from contextlib import closing
import official_site_context as o
import property_size as s
from listing_facts import address_key
ROOT=s.ROOT
URL='https://portal.spatial.nsw.gov.au/server/rest/services/NSW_Geocoded_Addressing_Theme_multiCRS/FeatureServer/1/query'
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_site_address_evidence(dwelling_key TEXT PRIMARY KEY,status TEXT NOT NULL,payload TEXT NOT NULL,checked_at TEXT NOT NULL)"""
def put(c,k,st,p):
 c.execute('INSERT OR REPLACE INTO monitor_site_address_evidence VALUES(?,?,?,?)',(k,st,json.dumps(p),o.now()))
def variants(a):
 v=re.sub(r'\s+',' ',a.replace(',',' ')).upper().strip()
 # Official addressing may use full or abbreviated road suffix.
 short={'STREET':'ST','ROAD':'RD','AVENUE':'AVE','CRESCENT':'CRES','DRIVE':'DR','COURT':'CT','PLACE':'PL','GROVE':'GR','CIRCUIT':'CCT','PARADE':'PDE','LANE':'LN','CLOSE':'CL','BOULEVARD':'BLVD','TERRACE':'TCE'}
 out={v}
 for old,new in short.items():
  if re.search(r'\b'+old+r'\b',v):out.add(re.sub(r'\b'+old+r'\b',new,v))
  if re.search(r'\b'+new+r'\b',v):out.add(re.sub(r'\b'+new+r'\b',old,v))
 return out
def recover_new(ds):
 missing={address_key(d['address']):d for d in ds if not o.point(d)}
 with closing(o.connect()) as c,c:
  c.executescript(SCHEMA)
  attempted={k for k, in c.execute('SELECT dwelling_key FROM monitor_site_address_evidence')}
 missing={k:d for k,d in missing.items() if k not in attempted}
 if not missing:return
 hits=collections.defaultdict(dict)
 for f in (ROOT/'data/building_age_unit_points').glob('*.json'):
  raw=f.read_bytes();d=json.loads(raw)
  if d.get('spatialReference',{}).get('wkid')!=4326 or d.get('exceededTransferLimit'):continue
  for z in d.get('features',[]):
   a=z.get('attributes',{});g=z.get('geometry') or {};k=address_key(a.get('address'))
   if k in missing and g.get('x') and g.get('y'):hits[k][(g['x'],g['y'])]=dict(official_address=a['address'],gurasid=a.get('gurasid'),source=URL,cache_file=str(f.relative_to(ROOT)),cache_sha256=hashlib.sha256(raw).hexdigest())
 with closing(o.connect()) as c,c:
  c.executescript(SCHEMA)
  for k,match in hits.items():
   if len(match)==1:
    xy,q=next(iter(match.items()));put(c,k,'EXACT_MATCH',dict(q,xy=xy,scope='EXACT_NORMALIZED_ADDRESS_POINT'))
   else:put(c,k,'AMBIGUOUS',{'matches':[dict(x,xy=xy) for xy,x in match.items()]})
  recovered={x[0] for x in c.execute("SELECT dwelling_key FROM monitor_site_address_evidence WHERE status='EXACT_MATCH'")}
 print('LOCAL recovered',len(recovered),'targets',len(missing),flush=True)
 todo=[d for k,d in missing.items() if k not in recovered]
 for i in range(0,len(todo),25):
  group=todo[i:i+25];look={address_key(d['address']):d for d in group};strings=set().union(*(variants(d['address']) for d in group))
  where='UPPER(address) IN ('+','.join("'"+x.replace("'","''")+"'" for x in sorted(strings))+')'
  try:
   data,digest=o.request(URL,dict(where=where,outFields='address,gurasid,housenumber',returnGeometry='true',outSR=4326,resultRecordCount=250))
   if data.get('exceededTransferLimit') or data.get('spatialReference',{}).get('wkid')!=4326:raise ValueError('Incomplete or wrong coordinate system')
   found=collections.defaultdict(dict)
   for f in data.get('features',[]):
    a=f.get('attributes',{});g=f.get('geometry') or {};k=address_key(a.get('address'))
    if k in look and g.get('x') and g.get('y'):found[k][(g['x'],g['y'])]=dict(official_address=a['address'],gurasid=a.get('gurasid'),source=URL,document_digest=digest)
   with closing(o.connect()) as c,c:
    for k,d in look.items():
     values=found.get(k,{})
     if len(values)==1:
      xy,q=next(iter(values.items()));put(c,k,'EXACT_MATCH',dict(q,xy=xy,scope='EXACT_NORMALIZED_ADDRESS_POINT'))
     else:put(c,k,'AMBIGUOUS' if values else 'NO_EXACT_MATCH',dict(source=URL,document_digest=digest,match_count=len(values)))
   print('BATCH',i//25+1,'exact',sum(len(x)==1 for x in found.values()),'target',len(group),flush=True)
  except Exception as e:
   print('STOP',repr(e),flush=True)
   with closing(o.connect()) as c,c:
    for k in look:put(c,k,'SOURCE_ERROR',dict(source=URL,error=str(e)[:200]))
   break
  time.sleep(.4)
 with closing(o.connect()) as c:print('RECOVERY',c.execute('SELECT status,count(*) FROM monitor_site_address_evidence GROUP BY 1').fetchall(),flush=True)
if __name__=='__main__':recover_new([d for d in s.current_review()['dossiers'].values() if o.active(d)])
