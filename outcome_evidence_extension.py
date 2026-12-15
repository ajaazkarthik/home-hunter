"""Post-snapshot evidence only. No inference from absent listings or mixed title data."""
import collections,datetime as dt,json,re,sqlite3
from pathlib import Path
import market_liquidity_agent as m
from listing_facts import address_key
from twice_weekly.sales import split_address
ROOT=Path(__file__).resolve().parent
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_verified_campaign_status (
 evidence_id TEXT PRIMARY KEY,dwelling_key TEXT NOT NULL,listing_id TEXT NOT NULL,observed_at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TRIGGER IF NOT EXISTS campaign_status_no_update BEFORE UPDATE ON monitor_verified_campaign_status BEGIN SELECT RAISE(ABORT,'append-only campaign evidence'); END;
CREATE TRIGGER IF NOT EXISTS campaign_status_no_delete BEFORE DELETE ON monitor_verified_campaign_status BEGIN SELECT RAISE(ABORT,'append-only campaign evidence'); END;"""
def import_events(c,rows):
 c.executescript(SCHEMA);n=0
 for r in rows:
  # Human-reviewed evidence only; not a classifier of marketing prose.
  t=m.stamp(r.get('observed_at'));status=r.get('status')
  if not t or t>m.now() or status not in ('WITHDRAWN','RELISTED') or not r.get('reviewed') or not str(r.get('source','')).startswith('https://') or not str(r.get('evidence','')).strip():raise ValueError('Explicit reviewed source, timestamp and status required')
  key=address_key(r['address']);lid=str(r['listing_id'])
  if not re.fullmatch(r'\d{7,12}',lid):raise ValueError('Invalid REA campaign ID')
  hit=c.execute('select address from listings where listing_id=?',(lid,)).fetchone()
  if not hit or address_key(hit[0])!=key:raise ValueError('Campaign/address mismatch')
  if status=='RELISTED':
   new=str(r.get('new_listing_id',''))
   other=c.execute('select address from listings where listing_id=?',(new,)).fetchone()
   if new==lid or not other or address_key(other[0])!=key:raise ValueError('Relisting requires explicit evidence and two exact campaign identities')
  n+=c.execute('insert or ignore into monitor_verified_campaign_status values(?,?,?,?,?)',(m.digest(r),key,lid,t.isoformat(),m.canonical(r))).rowcount
 c.commit();return n
def registry_only(v,address,kind,plan,start,asof,latest):
 if latest<=start:return {'status':'REGISTRY_CACHE_BEFORE_CAPTURE','candidates':[]}
 p=split_address(address)
 if not p or not p[2][1] or kind not in ('house','townhouse'):return {'status':'UNQUALIFIED_IDENTITY','candidates':[]}
 u,h,(base,st),sub=p
 # Unit identity must not be collapsed. A townhouse needs a known matching scheme;
 # a non-strata house needs its complete street number and no unit.
 if kind=='house' and (u or plan) or kind=='townhouse' and (not u or not plan):return {'status':'UNQUALIFIED_TITLE','candidates':[]}
 rs=v.execute("""select distinct contract,settlement,price,area,strata,legal from sales
 where suburb=? and unit=? and house=? and street_base=? and street_type=? and purpose='Residence'
 and contract>? and contract<=? and settlement>=contract and settlement<=? and price>0 and legal is not null and legal<>''""",(sub,u,h,base,st,str(start),str(asof),str(asof))).fetchall()
 out=[]
 for contract,settle,price,area,strata,legal in rs:
  if kind=='house' and strata:continue
  if kind=='townhouse':
   # A matching SP number is a minimum identity gate, not a legal title certificate.
   expected=re.sub(r'\D','',str(plan))
   got=re.search(r'\bSP\s*(\d+)\b',legal,re.I)
   if not strata or not expected or not got or got.group(1)!=expected:continue
  out.append(dict(contract_date=contract,settlement_date=settle,price_aud=price,area_m2=area,legal=legal,strata=bool(strata),source=m.SOURCE))
 return {'status':'REGISTERED_DWELLING_SALE_NOT_CAMPAIGN_CONFIRMED' if len(out)==1 else 'AMBIGUOUS_REGISTERED_SALES' if out else 'NO_MATCH_IN_CACHE_NOT_PROOF_UNSOLD','candidates':out,'scope':'Exact complete address, compatible title and post-capture contract. Does not prove which campaign sold or condition.'}
def extend(c,v,snapshot,review_id,key,captured,asof,latest,q,events):
 a=snapshot['assessment'];row=c.execute('select category,strata_plan from monitor_dossiers where review_id=? and dwelling_key=?',(review_id,key)).fetchone()
 kind,plan=row if row else (None,None)
 if not a.get('address_resolved'):r={'status':'UNQUALIFIED_IDENTITY','candidates':[]}
 else:r=registry_only(v,a['a'],kind,plan,captured.date(),asof.date(),latest)
 q['registry_only_evidence']=r
 if not q.get('registered_sale') and not q.get('reported_sale') and r['status']=='REGISTERED_DWELLING_SALE_NOT_CAMPAIGN_CONFIRMED':
  q['status']=r['status']
 ids=set(map(str,snapshot['campaigns']))
 es=[e for e in events.get(key,[]) if str(e['listing_id']) in ids and captured<m.stamp(e['observed_at'])<=asof]
 q['verified_campaign_status_events']=es
 return q
