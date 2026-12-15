import sys
from pathlib import Path
import os
os.chdir(Path(__file__).resolve().parent.parent)
sys.path.insert(0,str(Path.cwd()))
import json,collections,datetime,re,concurrent.futures,hashlib
from pathlib import Path
import building_age as a
from twice_weekly import strata_register as s
from nsw_official_parcels import arc
from building_age_sources import atomic
from listing_facts import address_key
u='https://portal.spatial.nsw.gov.au/server/rest/services/StrataHub/FeatureServer/0/query'
raw=json.load(open('data/search_twice_weekly/search_latest.json'))['cards']
targets=[r for r in raw if s.is_strata(r['address'],r.get('property_type') or r.get('url_type') or '') and a.key(r['address']) and s.parts(r['address'])]
subs=sorted({s.parts(r['address'])[3] for r in targets})
root=Path('data/building_age_strata_suburbs');root.mkdir(exist_ok=True)
def fetch(sub):
 p=root/(hashlib.sha256(sub.encode()).hexdigest()[:20]+'.json')
 if p.exists():return sub,json.load(p.open()),'cached'
 try:
  where="suburb='"+sub.replace("'","''")+"'"
  count=arc(u,{'where':where,'returnCountOnly':'true'})['count']
  if count<=1000:
   d=arc(u,{'where':where,'outFields':'planlabel,registrationdate,address,suburb,lottotal','returnGeometry':'false'})
   rows=[x['attributes'] for x in d['features']]
  else:
   ids=arc(u,{'where':where,'returnIdsOnly':'true'})['objectIds'];rows=[]
   for i in range(0,len(ids),500):
    d=arc(u,{'objectIds':','.join(map(str,ids[i:i+500])),'outFields':'planlabel,registrationdate,address,suburb,lottotal','returnGeometry':'false'})
    rows.extend(x['attributes'] for x in d['features'])
  if len(rows)!=count:raise ValueError(f'count mismatch {len(rows)}/{count}')
  d=dict(suburb=sub,checked_on=a.today(),count=count,rows=rows);atomic(p,d);return sub,d,'new'
 except Exception as e:return sub,{'error':str(e)},'error'
def streetkey(x):
 # normalize common abbreviations, don't use fuzzy street similarity
 z=address_key(x)
 repl={'bvd':'boulevard','blvd':'boulevard','pde':'parade','ave':'avenue','st':'street','rd':'road','dr':'drive','pl':'place','cres':'crescent','cr':'crescent','ct':'court','cct':'circuit','cl':'close','ln':'lane','gr':'grove','tce':'terrace','hwy':'highway','wy':'way'}
 return ' '.join(repl.get(t,t) for t in z.split())
def nums(n1,n2):
 if n2 and n1.isdigit() and n2.isdigit() and 0<=int(n2)-int(n1)<=100:return set(map(str,range(int(n1),int(n2)+1)))
 return {n1,n2} if n2 else {n1}
idx={}
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
 for sub,d,status in pool.map(fetch,subs):
  print('SUBURB',sub,status,d.get('count',d.get('error')),flush=True)
  if 'rows' not in d:continue
  for r in d['rows']:
   text=' '.join((r.get('address') or '').upper().split())
   if not text.endswith(' '+sub):continue
   p=s.parts(text[:-(len(sub)+1)]+', '+sub)
   if not p:continue
   n1,n2,street,_=p
   idx.setdefault((sub,streetkey(street)),[]).append((nums(n1,n2),r))
counts=collections.Counter();misses=[];matches=[]
with a.connect() as c:
 for r in targets:
  addr=r['address'];n1,n2,street,sub=s.parts(addr);old=a.assess(a.records(c,addr),address=addr)
  if old.get('strata_age_proxy'):counts['already_matched']+=1;continue
  wanted=nums(n1,n2)
  found=[x for n,x in idx.get((sub,streetkey(street)),[]) if wanted<=n or n<=wanted]
  by={x['planlabel']:x for x in found if x.get('registrationdate') and x.get('planlabel')}
  if len(by)!=1:
   counts['ambiguous' if by else 'no_match']+=1;misses.append(dict(address=addr,plans=list(by)));continue
  plan,x=next(iter(by.items()));date=datetime.datetime.fromtimestamp(x['registrationdate']/1000,datetime.timezone.utc).date().isoformat()
  d=dict(plan=plan,registered=date,register_address=x['address'],lots=x['lottotal'],match='Unique official register scheme, normalized exact street/locality and compatible address number/range; base building only')
  if abs(int(date[:4])-s.expected_year(plan))>=4:d['flag']='Possible re-registration; verify original plan'
  a.add(c,addr,'strata','EVIDENCE',u,d);counts['new_match']+=1;matches.append(dict(address=addr,**d))
 c.commit()
atomic(Path('data/building_age_strata_bulk_receipt_20261213.json'),dict(counts=counts,suburbs=len(subs),matches=matches,misses=misses))
print('RESULT',dict(counts),flush=True)
