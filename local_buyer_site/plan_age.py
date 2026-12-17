"""Age clues from land plans already stored in the project. Read only, no network.
Strata: official registration date of a townhouse or unit plan (matched 9 of 9 known build years within a year).
Estate: several lots in one plan sold as vacant land, so the house came later (9 of 9 known homes, 0-5 years later).
A plain DP number is not used: old houses can sit on new plans and new houses on old ones."""
import collections,gzip,json,re,sqlite3
from contextlib import closing
def load(A,rr,st,register):
 from twice_weekly import strata_register as SR
 reg=json.loads(SR.CACHE.read_text()) if SR.CACHE.exists() else {};out={}
 with closing(sqlite3.connect(f'file:{A.DB}?mode=ro',uri=True)) as c:
  saved={str(i):(y,p,f) for i,y,p,f in c.execute('select listing_id,strata_year,strata_plan,strata_flag from monitor_age_summary where strata_year is not null order by assessed_at')}
  raw=c.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(st['inventory_review_id'],)).fetchone()
 ds=json.loads(gzip.decompress(raw[0]))['dossiers'] if raw else {}
 total=collections.Counter();vac=collections.defaultdict(list)
 with closing(sqlite3.connect(f'file:{register}?mode=ro',uri=True)) as c:
  for l,d,p in c.execute("select legal,contract,purpose from sales where contract!='' and strata=0"):
   m=re.search(r'/(?:DP)?(\d{3,7})$',l or '')
   if m:
    total[m[1]]+=1
    if (p or '').startswith('Vacant'):vac[m[1]].append(int(d[:4]))
 for r in rr:
  z=SR.cached(r['a'],reg)
  if z and z.get('registered'):out[r['_key']]=dict(kind='strata',year=int(z['registered'][:4]),plan=z['plan'],flag=bool(z.get('flag')) or int(z['registered'][:4])-SR.expected_year(z['plan'])>=4);continue
  s=next((saved[i] for i in str(r['id']).split('/') if i in saved),None)
  if s:out[r['_key']]=dict(kind='strata',year=int(s[0]),plan=s[1],flag=bool(s[2]));continue
  if r['t']!='house':continue
  plans={m for n in ds.get(r['_key'],{}).get('notes',[]) if n.get('check')=='parcel' for m in re.findall(r'"planlabel": "DP(\d+)"',json.dumps(n))}
  if len(plans)==1:
   p=next(iter(plans));v=vac.get(p,[])
   if len(v)>=3 and len(v)/total[p]>=.3 and min(v)>=2017:out[r['_key']]=dict(kind='estate',year=min(v),plan='DP'+p,flag=False)
 return out
