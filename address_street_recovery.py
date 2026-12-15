"""Street-only location evidence for named but unmatched numbered addresses.
Never use these points for dwelling-specific clearance or commute eligibility."""
import json,sqlite3,re,collections,gzip,statistics,sys
from concurrent.futures import ThreadPoolExecutor
import address_scope_recovery as ar
import official_site_address_recovery as orig
import official_site_context as site
import hazard_rail as rail
from listing_facts import address_key
def streets(address):
 front,sep,sub=address.rpartition(',')
 if not sep:return set()
 front=front.split('/',1)[-1].strip()
 m=re.match(r'^(?:\d+[a-zA-Z]?(?:\s*[-&]\s*\d+[a-zA-Z]?)*\s+)(.+)$',front)
 if not m:return set()
 street=m[1];sub=sub.strip()
 if re.search(r'\b(proposed|tba)\b',street,re.I):return set()
 return orig.variants(street+' '+sub)
def run():
 with sqlite3.connect(ar.DB) as c:
  allr=ar.load(c);docs=c.execute('select digest,response_gzip from monitor_site_source_documents where source_url=?',(orig.URL,)).fetchall()
 targets={k:z for k,z in allr.items() if z['status']=='LOCATION_UNVERIFIED' and not z.get('street_attempted')}
 specs={k:streets(z['address']) for k,z in targets.items()}
 matches=collections.defaultdict(dict)
 norm={k:{address_key(v) for v in ss} for k,ss in specs.items()}
 def ingest(raw,ref):
  if raw.get('exceededTransferLimit') or raw.get('spatialReference',{}).get('wkid')!=4326:return
  for f in raw.get('features',[]):
   a=f.get('attributes',{});g=f.get('geometry',{})
   m=re.match(r'^(?:\d+[A-Z]?(?:[-/]\d+[A-Z]?)*)\s+(.+)$',str(a.get('address') or ''),re.I)
   if not m or not g.get('x') or not g.get('y'):continue
   st=address_key(m[1])
   for k,ss in norm.items():
    if st in ss:matches[k][(g['x'],g['y'])]=dict(address=a['address'],xy=[g['x'],g['y']],receipt=ref)
 for h,z in docs:ingest(json.loads(gzip.decompress(z)),h)
 for p in (ar.ROOT/'data/building_age_unit_points').glob('*.json'):
  try:ingest(json.loads(p.read_text()),str(p.relative_to(ar.ROOT)))
  except Exception:pass
 todo=[k for k in targets if specs[k] and len(matches[k])<2]
 groups=[] if '--cache-only' in sys.argv else [todo[i:i+5] for i in range(0,len(todo),5)]
 def fetch(group):
  ss=set().union(*(specs[k] for k in group));where=' OR '.join("UPPER(address) LIKE '% "+s.replace("'","''")+"'" for s in sorted(ss))
  try:return site.request(orig.URL,dict(where=where,outFields='address,gurasid,housenumber',returnGeometry='true',outSR=4326,resultRecordCount=2000))
  except Exception as e:print('street batch unavailable',str(e)[:150],flush=True);return None
 print('street-only targets',len(targets),'network groups',len(groups),flush=True)
 for i in range(0,len(groups),3):
  block=groups[i:i+3]
  with ThreadPoolExecutor(max_workers=3) as p:results=list(p.map(fetch,block))
  for group,res in zip(block,results):
   if res:ingest(*res)
   print('street batch',len(group),'with evidence',sum(bool(matches[k]) for k in group),flush=True)
  if all(res is None for res in results):break
 stations,sources=rail.station_feed()
 with sqlite3.connect(ar.DB,timeout=30) as c,c:
  for k,z in targets.items():
   pts=list(matches[k].values());z['street_attempted']=True;z['street_checked_at']=site.now();z['street_lookup_scope']='Existing official cache; live street-wide query stopped after repeated HTTP 504' if '--cache-only' in sys.argv else 'Official cached and bounded street search; unmatched is not proof of absence'
   if pts:
    # Street-only range from sampled official points, not an inferred parcel.
    nearest=[]
    for x in pts:
     lon,lat=x['xy']
     if stations:
      s=min(stations,key=lambda s:rail.distance(lat,lon,s['lat'],s['lon']))
      nearest.append((s['name'],round(rail.distance(lat,lon,s['lat'],s['lon']),2)))
    z.update(status='STREET_ONLY_MATCH',scope='Street/locality matched; advertised number and unit not verified. Sampled street locations only; no exact distance, hazard or commute clearance.',street_evidence={'sample_count':len(pts),'samples':pts[:8],'nearest_station_samples':dict(collections.Counter(n for n,d in nearest)),'sampled_straight_km_range':[min(d for n,d in nearest),max(d for n,d in nearest)] if nearest else None,'source':sources})
   c.execute('update '+ar.TABLE+' set status=?,payload=? where dwelling_key=?',(z['status'],json.dumps(z),k))
 with sqlite3.connect(ar.DB) as c:print('FINAL',c.execute('select status,count(*) from '+ar.TABLE+' group by status').fetchall(),flush=True)
if __name__=='__main__':run()
