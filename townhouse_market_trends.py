"""Townhouse-specific labelled cohort and separately labelled strata area proxy.
Never claim a market-wide townhouse-only index from PSI title categories.
"""
import collections,datetime as dt,functools,json,statistics,sqlite3
from contextlib import closing
from pathlib import Path
from twice_weekly.sales import split_address,norm
import independent_market as im
ROOT=Path(__file__).resolve().parent;DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
VERSION='TOWNHOUSE_TRENDS_V1'
SOURCE=im.URL
MIN_N=15
def shift(d,n):
 m=d.year*12+d.month-1+n;return dt.date(m//12,m%12+1,1)
def labels():
 out=collections.defaultdict(set)
 with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as c:
  for a,t in c.execute("select address,property_type from listings where property_type in ('Townhouse','Apartment','Unit','Villa','House','Duplex/semi-detached','Terrace')"):
   if p:=split_address(a or ''):out[(p[3],p[0],p[1],*p[2])].add(t)
 return {k:next(iter(v)) for k,v in out.items() if len(v)==1}
@functools.lru_cache(maxsize=1)
def research():
 lab=labels();latest={};suburbs={k[0] for k in lab};result=collections.Counter()
 with closing(im.ro(im.VG)) as c:
  for k,t in lab.items():
   r=c.execute("select area,strata,legal,contract from sales where suburb=? and unit=? and house=? and street_base=? and street_type=? and purpose='Residence' order by contract desc limit 1",k).fetchone()
   if not r:continue
   latest[k]=r;result[t,'matched']+=1
   if r[1]:
    result[t,'strata']+=1
    for n in (120,150,180):
     if r[0] is not None and n<=r[0]<=600:result[t,str(n)]+=1
 return lab,latest,{str(k):v for k,v in result.items()}
def summary(vals,start,end):
 # distinct registered address/title per period, latest contract retained.
 d={}
 for identity,date,price in vals:
  if identity not in d or d[identity][0]<date:d[identity]=(date,price)
 a=[p for _,p in d.values()]
 return dict(start=str(start),end_exclusive=str(end),count=len(a),median_aud=round(statistics.median(a)) if len(a)>=MIN_N else None)
def compare(a,b):
 return dict(previous=a,current=b,change_pct=round((b['median_aud']/a['median_aud']-1)*100,2) if a['median_aud'] and b['median_aud'] else None)
@functools.lru_cache(maxsize=512)
def trend(sub):
 sub=norm(sub)
 lab,latest,validation=research()
 end=(dt.date.fromisoformat(im.meta()['latest_contract'])-dt.timedelta(days=90)).replace(day=1)
 start=shift(end,-24);today=dt.date.today().isoformat()
 groups={'labelled_townhouse_cohort':[], 'strata_150_600_proxy':[], 'strata_180_600_proxy':[]}
 with closing(im.ro(im.VG)) as c:
  for u,n,s,t,contract,price,area,strata,legal in c.execute("select unit,house,street_base,street_type,contract,price,area,strata,legal from sales where suburb=? and purpose='Residence' and contract>=? and contract<? and settlement>=contract and settlement<? and price>0",(sub,str(start),str(end),today)):
   if not legal or not n or not s:continue
   key=(sub,u,n,s,t);ident=(key,legal);row=(ident,contract,price)
   prior=latest.get(key)
   # Only exact address and same registered title in latest matching record.
   # Labels were not necessarily contemporaneous to sale, so this is a retrospective selected cohort.
   if lab.get(key)=='Townhouse' and prior and prior[2]==legal:groups['labelled_townhouse_cohort'].append(row)
   if strata and area is not None and 150<=area<=600:
    # Exclude known non-townhouse labels for same title; unknown type remains a proxy.
    if prior and prior[2]==legal and lab.get(key) not in (None,'Townhouse'):continue
    groups['strata_150_600_proxy'].append(row)
    if area>=180:groups['strata_180_600_proxy'].append(row)
 out=dict(status='THIN_SAMPLE',version=VERSION,source=SOURCE,points=0,periods={},labelled_periods={},proxy_periods={},end_exclusive=str(end),scope='Selected exact-address townhouse-labelled historical cohort, same title; listing type not necessarily contemporaneous, not representative of all sales. Strata area proxies are separate and may contain apartments/villas or exclude Torrens townhouses. No ranking points.')
 def window(rows,a,b):return summary((r for r in rows if str(a)<=r[1]<str(b)),a,b)
 for n in (3,6,12):
  a,b=shift(end,-2*n),shift(end,-n)
  for group,rows in groups.items():
   q=compare(window(rows,a,b),window(rows,b,end))
   if group=='labelled_townhouse_cohort':out['labelled_periods'][str(n)]=q
   else:out['proxy_periods'].setdefault(str(n),{})[group]=q
  direct=out['labelled_periods'][str(n)]
  p=out['proxy_periods'][str(n)]
  x=p['strata_150_600_proxy']['change_pct'];y=p['strata_180_600_proxy']['change_pct']
  same=x is not None and y is not None and ((x>0 and y>0) or (x<0 and y<0) or (x==0 and y==0))
  # Primary periods only display the labelled cohort, not substitution of proxy as direct trend.
  out['periods'][str(n)]={**direct,'basis':'LABELLED_RETROSPECTIVE_COHORT'}
  p['direction_robust_across_area_filters']=same
 if any(q['change_pct'] is not None for q in out['labelled_periods'].values()):out['status']='LABELLED_COHORT_AVAILABLE'
 elif any(p['strata_150_600_proxy']['change_pct'] is not None or p['strata_180_600_proxy']['change_pct'] is not None for p in out['proxy_periods'].values()):out['status']='PROXY_CONTEXT_ONLY'
 return out
if __name__=='__main__':
 print(json.dumps(research()[2],indent=2))
