"""Government planning evidence for property/comparable research. Not completed dwelling facts."""
import collections,datetime as dt,functools,gzip,hashlib,json,sqlite3
from pathlib import Path
from contextlib import closing
from listing_facts import address_key
from sale_archive import lot_key
import independent_market as im
ROOT=Path(__file__).resolve().parent;DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
VERSION='NSW_PLANNING_DWELLING_V1'
SRC='https://api.apps1.nsw.gov.au/eplanning/data/v0/'
@functools.lru_cache(maxsize=1)
def cached():
 with closing(im.ro(DB)) as c:
  if not c.execute("select 1 from sqlite_master where name='monitor_gov_dwelling_evidence'").fetchone():return {}
  return {k:json.loads(v) for k,v in c.execute('select dwelling_key,payload from monitor_gov_dwelling_evidence where version=?',(VERSION,))}
def for_address(a):
 return cached().get(address_key(a),dict(status='NOT_RESEARCHED',points=0,records=[]))
def labels(row):
 return sorted({str(v.get('DevelopmentType') or '').strip() for v in row.get('DevelopmentType') or [] if isinstance(v,dict)}-{''})
def run():
 import home_review_agent as h
 j=h.extract();h.process(j,h.read(h.ROOT/'home_review_baseline.json'))
 active={x['k']:x for x in j['rows'] if not x['inactive'] and x['address_resolved']}
 sub={x['a'].split(',')[-1].strip().casefold() for x in active.values()}
 # All recent Residence transactions in current subject suburbs, not merely existing comparables.
 sales=collections.defaultdict(list)
 with closing(im.ro(im.VG)) as c:
  for s in sub:
   for u,n,st,contract,settlement,price,area,legal,strata in c.execute("select unit,house,street,contract,settlement,price,area,legal,strata from sales where suburb=? and purpose='Residence' and contract>=? and contract<? and settlement>=contract and settlement<=? and price>0",(s,'2025-12-15','2026-12-15','2026-12-15')):
    if not n or not st:continue
    a=f"{u+'/' if u else ''}{n} {st}, {s}"
    sales[address_key(a)].append(dict(address=a,contract=contract,settlement=settlement,price=price,area=area,legal=legal,strata=strata,suburb=s))
 targets=set(active)|set(sales)
 matches=collections.defaultdict(dict);coverage=collections.Counter();scanned=0
 # Strict normalized address including unit; require source postcode consistent with unique suburb mapping.
 pcmap=im.area_map()
 for path in sorted((ROOT/'data/building_age_certificate_windows').glob('*.json')):
  body=path.read_bytes();d=json.loads(body);sha=hashlib.sha256(body).hexdigest()
  coverage[d['endpoint'],bool(d['complete'])]+=1;scanned+=len(d['rows'])
  for r in d['rows']:
   ident=r.get('PlanningPortalApplicationNumber')
   if not ident:continue
   for loc in r.get('Location') or []:
    k=address_key(loc.get('FullAddress') or '')
    if k not in targets:continue
    pcs={v[0] for v in pcmap.get(str(loc.get('Suburb') or '').casefold(),set()) if v[0]}
    if len(pcs)!=1 or str(loc.get('Postcode') or '') not in pcs:continue
    rec=dict(id=ident,endpoint=d['endpoint'],source=SRC+d['endpoint'],window_file=path.name,window_sha256=sha,council=d['council'],year=d['year'],complete_window=d['complete'],observed_on=d['checked_on'],address=loc['FullAddress'],postcode=str(loc['Postcode']),lot=loc.get('Lot') or [],lodged=r.get('LodgementDate'),determined=r.get('DeterminationDate'),status=r.get('ApplicationStatus'),purpose=r.get('DevPurpose'),types=labels(r),scope='Address-level planning application or certificate record; not proof of dwelling completion, current condition, floor area or bedrooms.')
    matches[k][(d['endpoint'],ident)]=rec
 def context(k):
  rr=sorted(matches.get(k,{}).values(),key=lambda z:(str(z['lodged']),z['id']),reverse=True)
  return dict(version=VERSION,status='ADDRESS_MATCHED_PLANNING_RECORD' if rr else 'NO_MATCH_IN_CACHED_WINDOWS',records=rr,points=0,scope='Normalized full address with unit retained and unique locality postcode check; bounded cached windows, not exhaustive planning history. No automatic age or valuation effect.')
 # Historical sales with planning evidence before contract: record lot agreement separately.
 sale_matches=[]
 for k in set(sales)&set(matches):
  for z in sales[k]:
   pre=[r for r in matches[k].values() if r['determined'] and str(r['determined'])[:10]<=z['contract']]
   if not pre:continue
   for r in pre:
    lots={str(l.get('Lot'))+'/'+str(l.get('PlanLabel')) for l in r['lot'] if l.get('Lot') and l.get('PlanLabel')}
    r=dict(r,registered_title_match=bool(lot_key(z['legal']) and lot_key(z['legal']) in {lot_key(v) for v in lots}))
    sale_matches.append(dict(sale=z,planning=r))
 with sqlite3.connect(DB,timeout=30) as c:
  c.execute('create table if not exists monitor_gov_dwelling_evidence(dwelling_key text,version text,payload text,primary key(dwelling_key,version))')
  c.execute('create table if not exists monitor_gov_sale_planning_evidence(sale_key text primary key,payload text not null)')
  c.executemany('insert or replace into monitor_gov_dwelling_evidence values(?,?,?)',[(k,VERSION,json.dumps(context(k))) for k in active])
  c.executemany('insert or replace into monitor_gov_sale_planning_evidence values(?,?)',[(hashlib.sha256(json.dumps([r['sale'],r['planning']['endpoint'],r['planning']['id']],sort_keys=True).encode()).hexdigest(),json.dumps(r)) for r in sale_matches])
  integrity=c.execute('pragma quick_check').fetchone()[0]
 q=dict(review=j['rid'],active=len(active),windows=sum(coverage.values()),scanned=scanned,coverage={str(k):v for k,v in coverage.items()},active_matched=sum(k in matches for k in active),active_records=sum(len(matches.get(k,{})) for k in active),sale_addresses=len(sales),sale_addresses_matched=len(set(sales)&set(matches)),presale_pairs=len(sale_matches),presale_distinct_sales=len({(r['sale']['address'],r['sale']['contract'],r['sale']['price']) for r in sale_matches}),presale_title_matched_pairs=sum(r['planning']['registered_title_match'] for r in sale_matches),integrity=integrity)
 (ROOT/'reports/government_dwelling_evidence_20261215.json').write_text(json.dumps(q,indent=2))
 print(json.dumps(q,indent=2))
 print('sample active',[(active[k]['a'],[(r['endpoint'],r['status'],r['types']) for r in list(matches[k].values())[:2]]) for k in list(set(active)&set(matches))[:8]])
if __name__=='__main__':run()
