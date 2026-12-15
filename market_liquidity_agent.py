"""Read canonical REA history and VG cache, write only market-liquidity tables/report.
All sales, campaign, price, and population scopes remain distinct. No network or ranking change.
"""
import argparse,collections,datetime as dt,hashlib,html,json,re,sqlite3,statistics
from pathlib import Path
from contextlib import closing
from zoneinfo import ZoneInfo
from listing_facts import address_key
from market_context import suburb_of
import independent_market as im
import home_evidence as ev

ROOT=Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
VERSION='LIQUIDITY_V1'
TZ=ZoneInfo('Australia/Sydney')
SOURCE='https://www.nsw.gov.au/housing-and-construction/land-values-nsw/how-to-find-property-sales-information'
TYPES=('house','townhouse')
def now():return dt.datetime.now(TZ)
def day(v):
 try:return dt.date.fromisoformat(str(v)[:10])
 except (ValueError,TypeError):return None
def stamp(v):
 try:
  d=dt.datetime.fromisoformat(str(v).replace('Z','+00:00'))
  return d.astimezone(TZ) if d.tzinfo else None
 except (ValueError,TypeError):return None
def kind(v):
 v=str(v or '').strip().lower()
 return v if v in TYPES else None
def lid(url):
 m=re.search(r'-(\d{7,12})(?:[/?#]|$)',str(url or ''))
 return m[1] if m else None
def money(v):return v if type(v) is int and 100000<=v<=10000000 else None
def median(v):return round(statistics.median(v),2) if v else None
def canonical(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'))
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def atomic(p,q):
 t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(q,indent=2,ensure_ascii=False));t.replace(p)
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_liquidity_sale_evidence(evidence_id TEXT PRIMARY KEY, dwelling_key TEXT NOT NULL, sold_date TEXT NOT NULL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_liquidity_benchmarks(evidence_id TEXT PRIMARY KEY, suburb TEXT NOT NULL, kind TEXT NOT NULL, period_end TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_liquidity_runs(run_id TEXT PRIMARY KEY,review_id TEXT NOT NULL,inventory_run TEXT NOT NULL,created_at TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_liquidity_suburb(run_id TEXT NOT NULL,suburb TEXT NOT NULL,kind TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,suburb,kind));
CREATE TABLE IF NOT EXISTS monitor_liquidity_registered_comparables(sale_key TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_liquidity_absences(run_id TEXT NOT NULL,dwelling_key TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,dwelling_key));
CREATE TABLE IF NOT EXISTS monitor_liquidity_reconciled_sales(run_id TEXT NOT NULL,dwelling_key TEXT NOT NULL,sold_date TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,dwelling_key,sold_date));
CREATE TABLE IF NOT EXISTS monitor_liquidity_properties(run_id TEXT NOT NULL,dwelling_key TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(run_id,dwelling_key));
"""
def sold_rows():
 p=ROOT/'data/rea_sold_price_history_20261208.json'
 if p.exists():
  for r in json.loads(p.read_text()).get('properties',[]):
   d=day(r.get('sale_date'));k=kind(r.get('property_type'));a=r.get('address')
   if not d or not k or not a or d>now().date():continue
   yield dict(address=a,kind=k,sold_date=str(d),price=money(r.get('sold_price_aud')),listing_id=lid(r.get('listing_reference')),source=r.get('listing_reference') or str(p.relative_to(ROOT)),archive=str(p.relative_to(ROOT)),observed_on='2026-12-08',guide_low=money(r.get('advertised_guide_low_aud')),guide_high=money(r.get('advertised_guide_high_aud')),guide_date=str(r.get('advertised_guide_observation_date') or ''),guide_qualified=r.get('clean_comparison_eligible') is True,guide_source=r.get('advertised_guide_source'),price_source=r.get('sale_price_source'),scope='Portal-reported sale; registration not implied')
 for p in sorted((ROOT/'data').glob('rea_saved_collection_snapshot_*.json')):
  j=json.loads(p.read_text());captured=stamp(j.get('captured_at'))
  if not captured or j.get('count_matches_display') is not True:continue
  for r in j.get('properties',[]):
   m=re.fullmatch(r'Sold\s+(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})',str(r.get('listing_status_text') or '').strip())
   if not m:continue
   try:d=dt.datetime.strptime(m[1],'%d %b %Y').date()
   except ValueError:continue
   a=r.get('address');k=kind(r.get('property_type'))
   if not a or not k or d>captured.date():continue
   price=re.fullmatch(r'\$([\d,]+)',str(r.get('displayed_price_text') or '').strip())
   yield dict(address=a,kind=k,sold_date=str(d),price=money(int(price[1].replace(',',''))) if price else None,listing_id=lid(r.get('prior_reference_href')),source=r.get('prior_reference_href') or str(p.relative_to(ROOT)),archive=str(p.relative_to(ROOT)),observed_on=str(captured.date()),guide_low=None,guide_high=None,guide_qualified=False,scope='Explicit sold status in validated saved-collection capture; selected owner sample, not whole market')
def import_sales(c,path):
 rows=json.loads(Path(path).read_text())
 if not isinstance(rows,list):raise ValueError('Sales import must be an array')
 for r in rows:
  if not kind(r.get('kind')) or not r.get('address') or not suburb_of(r['address']) or not str(r.get('source') or '').startswith('https://') or not day(r.get('sold_date')) or not day(r.get('observed_on')) or not day(r['sold_date'])<=day(r['observed_on'])<=now().date():raise ValueError('Invalid sold evidence')
  if r.get('price') is not None and not money(r['price']):raise ValueError('Invalid sale price')
  if r.get('reported_dom_days') is not None and (type(r['reported_dom_days']) is not int or not 0<=r['reported_dom_days']<=3650 or not r.get('dom_evidence')):raise ValueError('DOM must be explicitly source reported, with evidence')
  if r.get('listing_id') and str(r['listing_id'])!=lid(r['source']):raise ValueError('Listing ID mismatch')
  r={**r,'kind':kind(r['kind']),'price':r.get('price'),'listing_id':str(r['listing_id']) if r.get('listing_id') else None,'guide_qualified':False,'scope':'Manually verified public sold-page evidence; not whole market'}
  c.execute('insert or ignore into monitor_liquidity_sale_evidence values(?,?,?,?)',(digest(r),address_key(r['address']),r['sold_date'],canonical(r)))
def reconcile(rows):
 grouped=collections.defaultdict(list)
 for r in rows:grouped[(address_key(r['address']),r['sold_date'])].append(r)
 out=[]
 campaign_dates=collections.defaultdict(set)
 for (key,d),e in grouped.items():
  for r in e:
   if r.get('listing_id'):campaign_dates[r['listing_id']].add((key,d))
 for (key,d),e in grouped.items():
  kinds={r['kind'] for r in e};ids={r['listing_id'] for r in e if r.get('listing_id')};prices={r['price'] for r in e if r.get('price')}
  if len(kinds)!=1:continue
  if any(len(campaign_dates[i])>1 for i in ids):continue # conflicting sale date or address for the same campaign; retain raw evidence
  # Guide must be explicitly qualified, dated before reported sale, and consistent across evidence.
  guides={(r['guide_low'],r['guide_high'] or r['guide_low']) for r in e if r.get('guide_qualified') and r.get('guide_low') and day(r.get('guide_date')) and day(r['guide_date'])<day(d)}
  dom={r['reported_dom_days'] for r in e if type(r.get('reported_dom_days')) is int};price=next(iter(prices)) if len(prices)==1 else None
  guide=next(iter(guides)) if len(guides)==1 else (None,None)
  out.append(dict(key=key,address=e[0]['address'],suburb=suburb_of(e[0]['address']).casefold(),kind=next(iter(kinds)),sold_date=d,listing_id=next(iter(ids)) if len(ids)==1 else None,price=price,price_conflict=len(prices)>1,id_conflict=len(ids)>1,guide_low=guide[0],guide_high=guide[1],pct_vs_upper=round(100*(price/guide[1]-1),2) if price and guide[1] else None,reported_dom_days=next(iter(dom)) if len(dom)==1 else None,reported_dom_conflict=len(dom)>1,source_count=len(e),evidence=e))
 return out
def observed_duration(first,sold):
 a=day(first);b=day(sold)
 return (b-a).days if a and b and a<=b else None
def registry_counts(c,sub,asof,latest):
 # These title categories are NOT dwelling type. Cache is delayed and incomplete.
 out={}
 for name,condition in [('non_strata_residence','strata=0'),('strata_residence','strata=1')]:
  q={}
  for n in (30,60,90):
   start=asof-dt.timedelta(days=n-1)
   end=min(asof,latest)
   count=None
   if end>=start:
    count=c.execute("select count(*) from (select distinct unit,house,street_base,street_type,legal,contract,price from sales where suburb=? and purpose='Residence' and "+condition+" and contract>=? and contract<=? and settlement>=contract and settlement<=? and price>0)",(sub,str(start),str(end),str(asof))).fetchone()[0]
   lag_end=min(asof,latest)-dt.timedelta(days=90);lag_start=lag_end-dt.timedelta(days=n-1)
   stable=c.execute("select count(*) from (select distinct unit,house,street_base,street_type,legal,contract,price from sales where suburb=? and purpose='Residence' and "+condition+" and contract>=? and contract<=? and settlement>=contract and settlement<=? and price>0)",(sub,str(lag_start),str(lag_end),str(asof))).fetchone()[0]
   q[str(n)]=dict(observed_count=count,window_start=str(start),window_end=str(asof),cached_through=str(latest),overlap_days=max(0,(end-start).days+1),status='OUTSIDE_CACHE' if count is None else 'PARTIAL_REGISTRATION_LAG' if end<asof else 'REGISTRATION_LAG',lagged_count=stable,lagged_start=str(lag_start),lagged_end=str(lag_end),scope='Distinct registered Residence records in title category; not townhouse-only, not total current sales')
  out[name]=q
 return out
def benchmark_valid(r):
 if not kind(r.get('kind')) or not str(r.get('suburb') or '').strip() or not str(r.get('source') or '').startswith('https://'):return False
 if not day(r.get('period_end')) or day(r['period_end'])>now().date() or not day(r.get('observed_on')) or day(r['observed_on'])>now().date():return False
 return r.get('dom_stat') in ('median','mean') and type(r.get('dom_days')) is int and 0<r['dom_days']<=1000 and type(r.get('sold_count')) is int and r['sold_count']>=1 and r.get('period_months')==12 and (r.get('beds') is None or type(r['beds']) is int and 1<=r['beds']<=10)
def import_benchmarks(c,path):
 rows=json.loads(Path(path).read_text())
 if not isinstance(rows,list) or not all(benchmark_valid(r) for r in rows):raise ValueError('Unqualified benchmark import')
 for r in rows:c.execute('insert or ignore into monitor_liquidity_benchmarks values(?,?,?,?,?)',(digest(r),r['suburb'].casefold(),r['kind'],r['period_end'],canonical(r)))
def report(q,suburbs,properties,sold,absence):
 e=lambda v:html.escape(str(v if v is not None else 'Unavailable'))
 def tab(head,rows):return '<table><thead><tr>'+''.join('<th>'+e(x)+'</th>' for x in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(x)+'</td>' for x in r)+'</tr>' for r in rows)+'</tbody></table>'
 def s30(z):return '/'.join(str(z['reported_sales'][str(n)]) for n in (30,60,90))
 ss=[(s['suburb'],s['kind'],s['filtered_active'],s['filtered_under_offer'],s['newly_observed'],s['no_longer_observed'],s30(s),s['selected_median_observed_days'],s['duration_sample'],s['selected_median_reported_dom'],s['reported_dom_sample'],s['layout_verified_registered_sample_count'],s['guide_gap_median_pct'],s['guide_sample'],s['benchmark_display']) for s in suburbs]
 pp=[(p['address'],p['kind'],p['status'],p['rank_group'],p['rank'],p['upper_guide'],p['observed_days'],p['current_cuts'],p['relist_events'],p['withdrawal_events'],p['sale_confirmation'],', '.join(p['signals'])) for p in properties]
 reg=[]
 for s in suburbs:
  for cat,vals in s['registry'].items():
   reg.append((s['suburb'],cat,' / '.join(str(vals[str(n)]['observed_count']) if vals[str(n)]['observed_count'] is not None else 'unavailable' for n in (30,60,90)),' / '.join(str(vals[str(n)]['lagged_count']) for n in (30,60,90)),vals['90']['cached_through'],vals['90']['lagged_end']))
 # Registry title context shown only once per suburb.
 reg=list(dict.fromkeys(reg))
 body='<h1>Market Liquidity & Negotiation</h1><p>Snapshot '+e(q['inventory_run'])+' · Research '+e(q['as_of'])+' · VG cache through '+e(q['registry_latest'])+'. Filtered REA inventory and owner-saved sale sample are not whole-suburb supply or sales. Missing is not sold. Observed elapsed time may include listing gaps; not full or continuous days on market. No inference of seller motivation. No new ranking points.</p>'
 body+='<h2>Suburb and type</h2>'+tab(['Suburb','Type','Filtered active','Under offer','New to prior snapshot','Absent vs prior','Reported sample sales 30/60/90d','Median elapsed (days, not DOM)','n','Reported DOM median (selected sample)','n','Layout-matched registered sample (12m)','Median sale vs guide upper %','n','External benchmark (dated)'],ss)
 body+='<h2>Registered title-class sales (not type)</h2><p>Current windows incomplete or unavailable due to lag. Lagged windows end 90 days before cache endpoint; counts still not certified complete.</p>'+tab(['Suburb','Title class','Cached count 30/60/90','Lagged count 30/60/90','Cache through','Lagged end'],reg)
 body+='<h2>Property campaign and negotiation evidence</h2>'+tab(['Address','Type','Status','Rank group','Rank','Upper guide','Elapsed since first observation (not DOM)','Current reductions','Relist events','Withdrawal events','Sale evidence','Signals'],pp)
 body+='<h2>Reported house and townhouse sales (selected archive)</h2>'+tab(['Address','Type','Reported sold date','Reported price','Pre-sale guide upper','Sale vs guide %','Elapsed since first observation (not DOM)','Reported DOM','Source evidence'],[(r['address'],r['kind'],r['sold_date'],r['price'],r['guide_high'],r['pct_vs_upper'],r['observed_elapsed_days'],r.get('reported_dom_days'),'; '.join(sorted({x['source'] for x in r['evidence']}))) for r in sold])
 body+='<h2>Absent from current canonical scope — verification queue</h2>'+tab(['Address','Type','Status','Prior campaigns'],[(r['address'],r['kind'],r['status'],', '.join(r['prior_ids'])) for r in absence])
 body+='<p>Whole-market inventory months, exact DOM, verified failed auctions and full sale methods are unavailable unless qualified external evidence is supplied. Historical sale prices are not current asking prices.</p>'
 target=ROOT/'reports/market_liquidity_current.html';tmp=target.with_suffix('.tmp');tmp.write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Market Liquidity</title><style>body{font:14px system-ui;margin:22px;color:#233b37}h2{margin-top:30px}table{border-collapse:collapse;width:100%;margin-bottom:20px}th,td{padding:7px;border-bottom:1px solid #ddd;text-align:left}th{background:#dfece8;position:sticky;top:0}tr:nth-child(even){background:#f8faf9}</style>'+body);tmp.replace(target)
def run(c):
 state=dict(c.execute('select name,value from monitor_state'));rid=state['inventory_review_id'];run_at=state['current_search_run']
 if state.get('published_review_id')!=rid:raise RuntimeError('Incomplete canonical review')
 asof=now().date();inv=stamp(run_at).date()
 latest=day(im.meta()['latest_contract'])
 if not latest:raise RuntimeError('No registry source date')
 for r in sold_rows():
  c.execute('insert or ignore into monitor_liquidity_sale_evidence values(?,?,?,?)',(digest(r),address_key(r['address']),r['sold_date'],canonical(r)))
 raw_sales=[json.loads(v) for v, in c.execute('select payload from monitor_liquidity_sale_evidence where sold_date<=?',(str(asof),))]
 from recent_sales_agent import attach_registry_links
 sold=attach_registry_links(c,reconcile(raw_sales))
 # Exact campaign ID + normalized dwelling identity only. First observed is never true listing start.
 listings={str(i):dict(address=a,suburb=s,kind=kind(t),beds=b,first=stamp(f),last=stamp(l),url=url) for i,a,s,t,b,f,l,url in c.execute('select listing_id,address,suburb,property_type,beds,first_seen,last_seen,url from listings')}
 obs={}
 for i,t,s in c.execute('select listing_id,seen_at,source from observations'):
  d=stamp(t)
  if d and ev.rea_source(s):
   i=str(i);obs[i]=min(obs.get(i,d),d)
 for r in sold:
  i=r['listing_id'];x=listings.get(i)
  r['observed_elapsed_days']=observed_duration(str(obs[i].date()),r['sold_date']) if i in obs and x and address_key(x['address'])==r['key'] and (not x['kind'] or x['kind']==r['kind']) else None
  r['duration_scope']='Elapsed between first portal observation and reported sold date; may include inactive gaps, not actual DOM'
 # Keep distinct reports from exact registered data; do not sum them.
 ranks={k:(json.loads(a),json.loads(h)) for k,a,h in c.execute("select dwelling_key,assessment,history from monitor_home_decisions where review_id=? and version='family-v2'",(rid,))}
 scope={k:(a,s,json.loads(p)) for k,a,s,p in c.execute('select dwelling_key,address,status,payload from monitor_active_research_scope where run_at=?',(run_at,))}
 if not scope or set(scope)!=set(ranks):raise RuntimeError('Rank/scope mismatch')
 previous=c.execute('select max(run_at) from monitor_active_research_scope where run_at<?',(run_at,)).fetchone()[0]
 prev={k:(a,s,json.loads(p)) for k,a,s,p in c.execute('select dwelling_key,address,status,payload from monitor_active_research_scope where run_at=?',(previous,))} if previous else {}
 cards={str(i):(kind(t),b) for i,t,b in c.execute('select listing_id,property_type,beds from monitor_search_cards where run_at=?',(run_at,))}
 def identify(ids,prior=False):
  vals={cards[i][0] for i in ids if i in cards and cards[i][0]} if not prior else set()
  if not vals:vals={listings[i]['kind'] for i in ids if i in listings and listings[i]['kind']}
  return next(iter(vals)) if len(vals)==1 else None
 properties=[];buckets=collections.defaultdict(list)
 sale_by_key=collections.defaultdict(list)
 for r in sold:sale_by_key[r['key']].append(r)
 for k,(a,status,p) in scope.items():
  assessment,h=ranks[k];ids=[str(i) for i in p['campaigns']];t=identify(ids)
  if not t or not assessment['address_resolved']:continue
  sub=suburb_of(a).casefold();bedvals={cards[i][1] for i in ids if i in cards and type(cards[i][1]) is int and cards[i][1]>0};beds=next(iter(bedvals)) if len(bedvals)==1 else None;first=[obs[i].date() for i in ids if i in obs and i in listings and address_key(listings[i]['address'])==k and obs[i].date()<=inv]
  duration=(inv-first[0]).days if len(ids)==1 and len(first)==1 else None
  relevant=[r for r in sale_by_key[k] if r.get('listing_id') in ids]
  confirmation='CONFLICT_CURRENT_SEARCH_AND_REPORTED_SOLD' if relevant and any(day(r['sold_date'])<=inv for r in relevant) else 'NOT_CONFIRMED_SOLD'
  counts=h.get('counts',{});cuts=h.get('current',0);signals=[]
  if cuts>=2:signals.append('Repeated current campaign reductions')
  if duration is not None and duration>=60:signals.append('First observed 60+ days ago')
  if counts.get('relisted'):signals.append('Recorded relisting')
  if counts.get('withdrawn'):signals.append('Recorded withdrawal')
  if confirmation.startswith('CONFLICT'):signals.append('Verify conflicting availability')
  # No seller motivation or failed-auction inference.
  z=dict(address=a,key=k,suburb=sub,kind=t,beds=beds,status=status,rank_group=assessment['group'],rank=assessment.get('scorerank'),upper_guide=assessment.get('hi'),observed_days=duration,campaign_ids=ids,current_cuts=cuts,relist_events=counts.get('relisted',0),withdrawal_events=counts.get('withdrawn',0),sale_confirmation=confirmation,signals=signals,points=0,source='canonical REA campaign ledger',duration_asof=str(inv),sale_method='UNVERIFIED',failed_auction='UNVERIFIED')
  properties.append(z);buckets[(sub,t)].append(z)
 missing=collections.Counter();absence=[]
 for k,(a,status,p) in prev.items():
  if k in scope:continue
  ids=[str(i) for i in p['campaigns']];t=identify(ids,True)
  if not t:continue
  sub=suburb_of(a).casefold();missing[(sub,t)]+=1
  r=[v for v in sale_by_key[k] if v.get('listing_id') in ids and stamp(previous).date()<=day(v['sold_date'])<=asof]
  absence.append(dict(address=a,key=k,kind=t,suburb=sub,prior_ids=ids,status='REPORTED_SOLD_EXACT_CAMPAIGN' if r else 'NOT_OBSERVED_IN_CURRENT_SCOPE',reported_sales=r,reason='No inferred sale, withdrawal or relist from disappearance'))
 ext=collections.defaultdict(list)
 for raw, in c.execute('select payload from monitor_liquidity_benchmarks'):
  z=json.loads(raw);z['stale']=(asof-day(z['period_end'])).days>60
  ext[(z['suburb'].casefold(),z['kind'])].append(z)
 suburbs=[];reg={}
 with closing(im.ro(im.VG)) as v:
  for (sub,t),rr in sorted(buckets.items()):
   sample=[r for r in sold if r['suburb']==sub and r['kind']==t and asof-dt.timedelta(days=89)<=day(r['sold_date'])<=asof]
   actual_dom=[r['reported_dom_days'] for r in sample if r['reported_dom_days'] is not None]
   durations=[r['observed_elapsed_days'] for r in sample if r['observed_elapsed_days'] is not None]
   guides=[r['pct_vs_upper'] for r in sample if r['pct_vs_upper'] is not None]
   if sub not in reg:reg[sub]=registry_counts(v,sub,asof,latest)
   benchmarks=sorted(ext[(sub,t)],key=lambda x:(x['period_end'],x.get('beds') or 0),reverse=True)
   display='; '.join(f"{z['dom_stat']} {z['dom_days']}d ({str(z.get('beds') or 'all')} beds, n={z['sold_count']}, {z['period_end']}{', historical' if z['stale'] else ''})" for z in benchmarks[:4]) or 'Unavailable'
   suburbs.append(dict(suburb=sub,kind=t,filtered_active=sum(z['status']=='OBSERVED_FOR_SALE_UNCONFIRMED' for z in rr),filtered_under_offer=sum(z['status']=='UNDER_OFFER_OR_CONTRACT' for z in rr),newly_observed=sum(z['key'] not in prev for z in rr) if previous else None,no_longer_observed=missing[(sub,t)] if previous else None,reported_sales={str(n):sum(day(r['sold_date'])>=asof-dt.timedelta(days=n-1) for r in sample) for n in (30,60,90)},selected_median_observed_days=median(durations) if len(durations)>=5 else None,duration_sample=len(durations),reported_dom_sample=len(actual_dom),selected_median_reported_dom=median(actual_dom) if len(actual_dom)>=5 else None,guide_gap_median_pct=median(guides) if len(guides)>=5 else None,guide_sample=len(guides),registry=reg[sub],benchmarks=benchmarks,benchmark_display=display,whole_market_months_inventory=None,bedroom_counts=dict(collections.Counter(str(z['beds']) if z['beds'] else 'unknown' for z in rr if z['status']=='OBSERVED_FOR_SALE_UNCONFIRMED')),upper_guide_bands=dict(collections.Counter('<=800k' if z['upper_guide'] and z['upper_guide']<=800000 else '800k–1m' if z['upper_guide'] and z['upper_guide']<=1000000 else '>1m' if z['upper_guide'] else 'unknown' for z in rr if z['status']=='OBSERVED_FOR_SALE_UNCONFIRMED')),scope='Filtered canonical inventory plus selected reported-sale sample; neither is suburb-wide market coverage'))
 # The existing verified comparable catalogue provides dwelling-type and layout evidence
 # for a small subset of registry transactions. Never count it as total type-specific turnover.
 from home_value_cost_context import catalog
 typed_sales=[z for rows in catalog().values() for z in rows]
 for z in typed_sales:
  c.execute('insert or replace into monitor_liquidity_registered_comparables values(?,?)',(digest([z['address_key'],z['contract'],z['price_aud'],z.get('legal')]),canonical(z)))
 for s in suburbs:
  subset=[z for z in typed_sales if suburb_of(z['address']).casefold()==s['suburb'] and z['kind']==s['kind']]
  s['layout_verified_registered_sample_count']=len(subset)
  s['layout_verified_registered_sample_30_60_90']={str(n):sum(asof-dt.timedelta(days=n-1)<=day(z['contract'])<=asof for z in subset) for n in (30,60,90)}
  s['layout_verified_registered_sample_coverage']='Selected comparable catalogue only; not total dwelling-type sales, not actual DOM'
 q=dict(version=VERSION,inventory_run=run_at,previous_inventory_run=previous,review=rid,as_of=str(asof),registry_latest=str(latest),registry_source=SOURCE,scope_count=len(scope),typed_address_resolved=len(properties),suburb_type_groups=len(suburbs),reported_sales=len(sold),reported_sales_windows={str(n):sum(asof-dt.timedelta(days=n-1)<=day(r['sold_date'])<=asof for r in sold) for n in (30,60,90)},filtered_active=sum(z['status']=='OBSERVED_FOR_SALE_UNCONFIRMED' for z in properties),filtered_under_offer=sum(z['status']=='UNDER_OFFER_OR_CONTRACT' for z in properties),sale_evidence_rows=len(raw_sales),sold_with_exact_campaign_observed_duration=sum(r['observed_elapsed_days'] is not None for r in sold),sold_with_qualified_guide=sum(r['pct_vs_upper'] is not None for r in sold),absences=len(absence),absences_with_exact_sale=sum(z['status']=='REPORTED_SOLD_EXACT_CAMPAIGN' for z in absence),benchmark_rows=sum(map(len,ext.values())),registered_layout_verified_sample=len(typed_sales),signals=sum(bool(z['signals']) for z in properties),active_signals=sum(bool(z['signals']) and z['status']=='OBSERVED_FOR_SALE_UNCONFIRMED' for z in properties),whole_market_dom_status='EXTERNAL_SOURCE_ONLY_WHERE_QUALIFIED',points=0)
 assert q['sale_evidence_rows']==c.execute('select count(*) from monitor_liquidity_sale_evidence where sold_date<=?',(str(asof),)).fetchone()[0]
 run_id=digest([q,suburbs,properties,absence,sold])[:32]
 q['run_id']=run_id
 c.execute('insert or ignore into monitor_liquidity_runs values(?,?,?,?,?)',(run_id,rid,run_at,now().isoformat(),canonical(q)))
 c.executemany('insert or replace into monitor_liquidity_suburb values(?,?,?,?)',[(run_id,s['suburb'],s['kind'],canonical(s)) for s in suburbs])
 c.executemany('insert or replace into monitor_liquidity_properties values(?,?,?)',[(run_id,p['key'],canonical(p)) for p in properties])
 c.executemany('insert or replace into monitor_liquidity_absences values(?,?,?)',[(run_id,z['key'],canonical(z)) for z in absence])
 c.executemany('insert or replace into monitor_liquidity_reconciled_sales values(?,?,?,?)',[(run_id,z['key'],z['sold_date'],canonical(z)) for z in sold])
 c.commit()
 atomic(ROOT/'reports/market_liquidity_current.json',dict(summary=q,suburbs=suburbs,properties=properties,reported_sales=sold,missing_from_scope=absence))
 report(q,suburbs,properties,sold,absence)
 print(json.dumps(q,indent=2))
 return q
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--import-benchmarks');p.add_argument('--import-sales');args=p.parse_args()
 with closing(sqlite3.connect(DB,timeout=30)) as c:
  c.executescript(SCHEMA)
  if args.import_benchmarks:import_benchmarks(c,args.import_benchmarks)
  if args.import_sales:import_sales(c,args.import_sales)
  run(c)
if __name__=='__main__':main()
