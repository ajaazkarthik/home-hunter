"""Incremental local intake of individually verified public sales.
No network scraping, no implied complete suburb coverage. Registry linkage is
separate, exact address/price/title and dated, never relabels a portal date.
"""
import collections, datetime as dt, json, sqlite3
from contextlib import closing
from pathlib import Path
import market_liquidity_agent as m
from twice_weekly.sales import split_address
from listing_facts import address_key
import independent_market as im
ROOT=Path(__file__).resolve().parent
INBOX=ROOT/'data/recent_sales_evidence'
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_recent_sales_registry_links(
 evidence_id TEXT NOT NULL, registry_version TEXT NOT NULL, payload TEXT NOT NULL,
 PRIMARY KEY(evidence_id,registry_version));
 CREATE TABLE IF NOT EXISTS monitor_recent_sales_intake_runs(
 run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,payload TEXT NOT NULL);"""
def registry_match(v,r,asof):
 p=split_address(r['address'])
 if not p:return {'status':'UNRESOLVED_ADDRESS'}
 if not m.money(r.get('price')):return {'status':'PRICE_UNAVAILABLE'}
 u,h,(base,st),sub=p
 if not st:return {'status':'UNRESOLVED_STREET_TYPE'}
 date=m.day(r.get('sold_date'))
 if not date:return {'status':'DATE_UNAVAILABLE'}
 rows=v.execute("""select distinct contract,settlement,price,area,strata,legal
 from sales where suburb=? and unit=? and house=? and street_base=? and street_type=?
 and price=? and purpose='Residence' and contract between ? and ?
 and settlement>=contract and settlement<=? and legal is not null and legal<>''""",
 (sub,u,h,base,st,r['price'],str(date-dt.timedelta(days=45)),str(min(date+dt.timedelta(days=45),asof)),str(asof))).fetchall()
 if len(rows)!=1:return {'status':'PENDING_OR_NO_EXACT_MATCH' if not rows else 'AMBIGUOUS_MATCH','candidate_count':len(rows)}
 contract,settlement,price,area,strata,legal=rows[0]
 if (r['kind']=='house' and (strata or u)) or (r['kind']=='townhouse' and not strata):
  return {'status':'TITLE_TYPE_UNCONFIRMED'}
 return dict(status='MATCHED_REGISTERED_TRANSACTION',contract_date=contract,settlement_date=settlement,price_aud=price,registry_land_m2=area,strata=bool(strata),legal=legal,reported_date=r['sold_date'],date_difference_days=(date-m.day(contract)).days,source=im.URL,scope='Exact address and price, unique registered Residence with compatible title class; portal reported date is not contract date.')
def qualify(r,link):
 if link.get('status')!='MATCHED_REGISTERED_TRANSACTION':return None
 if r.get('layout_verified') is not True or r.get('layout_conflict') or not all(type(r.get(k)) is int and 0<r[k]<=20 for k in ('beds','baths','cars')):return None
 if r.get('condition') in ('EXCLUDE_WORKS','WORK_REQUIRED'):return None
 if abs(link['date_difference_days'])>45:return None
 return dict(address=r['address'],address_key=address_key(r['address']),kind=r['kind'],beds=r['beds'],baths=r['baths'],cars=r['cars'],contract=link['contract_date'],settlement=link['settlement_date'],price_aud=link['price_aud'],land_m2=link['registry_land_m2'],legal=link['legal'],condition=r.get('condition') or 'UNKNOWN',listing_url=r['source'],listing_id=r.get('listing_id'),condition_capture_date=None,sale_source=im.URL,layout_source='Individually verified public sold page; not inspected',reported_date=r['sold_date'],observed_on=r['observed_on'],reported_land_m2=r.get('land_m2'),reported_building_m2=r.get('building_m2'),reported_year=r.get('year'))
def run(c, v, meta, inbox=INBOX):
 c.executescript(m.SCHEMA+SCHEMA)
 files=sorted(inbox.glob('*.json'))
 before=c.execute('select count(*) from monitor_liquidity_sale_evidence').fetchone()[0]
 from authorized_sold_feed import intake
 feed_status=intake(c)
 for p in files:m.import_sales(c,p)
 for r in m.sold_rows():c.execute('insert or ignore into monitor_liquidity_sale_evidence values(?,?,?,?)',(m.digest(r),address_key(r['address']),r['sold_date'],m.canonical(r)))
 raw=[(i,json.loads(s)) for i,s in c.execute('select evidence_id,payload from monitor_liquidity_sale_evidence')]
 version=m.digest(meta)
 asof=m.now().date()
 counts=collections.Counter();layout=0
 for i,r in raw:
  existing=c.execute('select payload from monitor_recent_sales_registry_links where evidence_id=? and registry_version=?',(i,version)).fetchone()
  if existing:q=json.loads(existing[0])
  else:
   q=registry_match(v,r,asof)
   c.execute('insert into monitor_recent_sales_registry_links values(?,?,?)',(i,version,m.canonical(q)))
  counts[q['status']]+=1
  layout+=qualify(r,q) is not None
 sold=m.reconcile([r for _,r in raw])
 q=dict(authorized_feed=feed_status,registry_latest=meta['latest_contract'],registry_version=version,source_files=[str(p.relative_to(ROOT)) for p in files],new_evidence_rows=len(raw)-before,evidence_rows=len(raw),reported_distinct=len(sold),reported_suburbs=len({z['suburb'] for z in sold}),registry_link_status=dict(counts),layout_qualified_evidence_rows=layout,scope='Selected verified public records and archived REA; incomplete market coverage; no inferred transaction or date.')
 run_id=m.digest({k:v for k,v in q.items() if k!='new_evidence_rows'})
 c.execute('insert or ignore into monitor_recent_sales_intake_runs values(?,?,?)',(run_id,m.now().isoformat(),m.canonical(q)))
 c.commit();return q
def attach_registry_links(c,sold):
 # Retain the individual evidence links; only a single agreed transaction can reconcile.
 version=m.digest(im.meta())
 try:links={i:json.loads(p) for i,p in c.execute('select evidence_id,payload from monitor_recent_sales_registry_links where registry_version=?',(version,))}
 except sqlite3.OperationalError:links={}
 for r in sold:
  rr=[links[m.digest(e)] for e in r['evidence'] if m.digest(e) in links]
  good={m.canonical(x):x for x in rr if x['status']=='MATCHED_REGISTERED_TRANSACTION'}
  identities={(x['contract_date'],x['settlement_date'],x['price_aud'],x['legal']) for x in good.values()}
  r['registry_reconciliation']=next(iter(good.values())) if len(identities)==1 and not r['price_conflict'] else None
  r['registry_link_status']='MATCHED_REGISTERED_TRANSACTION' if r['registry_reconciliation'] else 'AMBIGUOUS_OR_CONFLICT' if len(identities)>1 or r['price_conflict'] else 'PENDING_OR_UNMATCHED'
 return sold
def qualified_catalog(c):
 try:rows=c.execute('select e.payload,l.payload from monitor_liquidity_sale_evidence e join monitor_recent_sales_registry_links l using(evidence_id) where registry_version=?',(m.digest(im.meta()),)).fetchall()
 except sqlite3.OperationalError:return []
 grouped=collections.defaultdict(list)
 for r,l in rows:
  r,l=json.loads(r),json.loads(l);z=qualify(r,l)
  if z:grouped[(z['address_key'],z['contract'],z['price_aud'])].append(z)
 return [rr[0] for rr in grouped.values() if len({(z['kind'],z['beds'],z['baths'],z['cars']) for z in rr})==1]
def main():
 with closing(sqlite3.connect(m.DB,timeout=30)) as c, closing(im.ro(im.VG)) as v:q=run(c,v,im.meta())
 m.atomic(ROOT/'reports/recent_sales_intake_current.json',q)
 print(json.dumps(q,indent=2))
if __name__=='__main__':main()
