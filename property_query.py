"""Bounded, read-only queries over the canonical property and liquidity SQLite tables."""
import argparse,json,sqlite3,datetime as dt
from contextlib import closing
from pathlib import Path
from listing_facts import address_key
DB=Path(__file__).resolve().parent/'data/search_twice_weekly/listing_history.sqlite'
def open_db():return sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)
def latest(c):
 r=c.execute("""select run_id,payload from monitor_liquidity_runs r
 where not exists(select 1 from monitor_liquidity_run_corrections x where x.run_id=r.run_id)
 order by created_at desc,rowid desc limit 1""").fetchone()
 if not r:raise ValueError('No qualified liquidity run')
 q=json.loads(r[1]);current=dict(c.execute('select name,value from monitor_state'))
 return r[0],{**q,'is_current_inventory':q['inventory_run']==current.get('current_search_run') and q['review']==current.get('inventory_review_id')}
def text_arg(x,max_len=200):
 if not isinstance(x,str) or not x.strip() or len(x)>max_len or any(ord(z)<32 for z in x):raise ValueError('Invalid text')
 return x.strip()
def query(action,**a):
 if action not in ('summary','property','suburb','sales','opportunities','registered_sales'):raise ValueError('Unknown query')
 allowed={'registered_sales':{'suburb','days','title_class','limit','offset'},'summary':set(),'property':{'address'},'suburb':{'suburb','kind'},'sales':{'suburb','kind','days','limit','offset'},'opportunities':{'suburb','kind','max_price_aud','min_reductions','limit','offset'}}[action]
 if set(a)-allowed:raise ValueError('Unexpected parameters')
 for name in ('limit','offset','days','min_reductions','max_price_aud'):
  if name in a and (type(a[name]) is not int or a[name]<(0 if name in ('offset','min_reductions') else 1)):raise ValueError('Invalid '+name)
 if a.get('limit',25)>50 or a.get('days',90)>365:raise ValueError('Maximum 50 rows / 365 days')
 kind=a.get('kind')
 if kind not in (None,'house','townhouse'):raise ValueError('Explicit house or townhouse only')
 sub=text_arg(a['suburb']).casefold() if 'suburb' in a else None
 with closing(open_db()) as c:
  run,q=latest(c);base={'run':q,'scope':'Stored evidence only. Reported sales and government-registered sales are separate. First observation is not continuous days on market.'}
  if action=='summary':
   base['counts']={t:c.execute('select count(*) from '+t).fetchone()[0] for t in ('listings','observations','monitor_home_decisions','monitor_liquidity_sale_evidence','monitor_liquidity_registered_comparables','monitor_liquidity_benchmarks')}
   return base
  if action=='property':
   k=address_key(text_arg(a['address']));r=c.execute("select assessment,history from monitor_home_decisions where dwelling_key=? and review_id=? and version='family-v2'",(k,q['review'])).fetchone()
   p=c.execute('select payload from monitor_liquidity_properties where run_id=? and dwelling_key=?',(run,k)).fetchone()
   sales=[json.loads(v) for v, in c.execute('select payload from monitor_liquidity_reconciled_sales where run_id=? and dwelling_key=? order by sold_date desc',(run,k))]
   if not (r or p or sales):raise ValueError('No exact cached address match')
   footprints=[json.loads(v) for v, in c.execute('select payload from monitor_building_footprint_evidence where dwelling_key=? order by rowid desc limit 5',(k,))] if c.execute("select 1 from sqlite_master where type='table' and name='monitor_building_footprint_evidence'").fetchone() else []
   return {**base,'assessment':json.loads(r[0]) if r else None,'price_history':json.loads(r[1]) if r else None,'liquidity':json.loads(p[0]) if p else None,'reported_sales':sales,'building_footprint_evidence':footprints}
  if action=='suburb':
   if not sub:raise ValueError('Suburb required')
   rows=[json.loads(v) for v, in c.execute('select payload from monitor_liquidity_suburb where run_id=? and suburb=? and (? is null or kind=?) order by kind',(run,sub,kind,kind))]
   return {**base,'suburbs':rows}
  limit=a.get('limit',25);off=a.get('offset',0)
  if action=='registered_sales':
   if not sub:raise ValueError('Suburb required')
   title=a.get('title_class')
   if title not in (None,'strata','non_strata'):raise ValueError('Title class must be strata or non_strata, not dwelling type')
   import independent_market as im
   asof=dt.date.fromisoformat(q['as_of']);start=str(asof-dt.timedelta(days=a.get('days',90)-1))
   cache_latest=im.meta()['latest_contract'];title_flag={'strata':1,'non_strata':0}.get(title)
   where="from sales where suburb=? and purpose='Residence' and contract>=? and contract<=? and settlement>=contract and settlement<=? and price>0 and (? is null or strata=?)"
   args=(sub,start,str(asof),str(asof),title_flag,title_flag)
   with closing(im.ro(im.VG)) as v:
    v.row_factory=sqlite3.Row
    cols="unit,house,street,suburb,contract,settlement,price,area,strata,legal"
    count=v.execute("select count(*) from (select distinct "+cols+" "+where+")",args).fetchone()[0]
    rows=[dict(x) for x in v.execute("select distinct "+cols+" "+where+" order by contract desc,house,street,unit limit ? offset ?",(*args,limit,off))]
   return {**base,'source_cache_through':cache_latest,'window_start':start,'window_end':str(asof),'coverage_status':'OUTSIDE_CACHE' if start>cache_latest else 'PARTIAL_REGISTRATION_LAG' if cache_latest<str(asof) else 'REGISTRATION_LAG','matched':None if start>cache_latest else count,'offset':off,'next_offset':off+limit if off+limit<count else None,'rows':rows,'title_class_scope':'Government-derived registered Residence cache; strata is not townhouse-only. No actual DOM. Reporting lag.'}
  if action=='sales':
   cutoff=str(dt.date.fromisoformat(q['as_of'])-dt.timedelta(days=a.get('days',90)-1))
   rows=[json.loads(v) for v, in c.execute("select payload from monitor_liquidity_reconciled_sales where run_id=? and sold_date>=? and (? is null or json_extract(payload,'$.suburb')=?) and (? is null or json_extract(payload,'$.kind')=?) order by sold_date desc,dwelling_key",(run,cutoff,sub,sub,kind,kind))]
   # Show reconciled reported prices and DOM with evidence; no registry relabel.
  else:
   rows=[json.loads(v) for v, in c.execute("select payload from monitor_liquidity_properties where run_id=? and json_extract(payload,'$.status')='OBSERVED_FOR_SALE_UNCONFIRMED' and (? is null or json_extract(payload,'$.suburb')=?) and (? is null or json_extract(payload,'$.kind')=?)",(run,sub,sub,kind,kind))]
   cap=a.get('max_price_aud');cuts=a.get('min_reductions',2)
   rows=[z for z in rows if z['current_cuts']>=cuts and (cap is None or z['upper_guide'] is not None and z['upper_guide']<=cap)]
   rows.sort(key=lambda z:(-z['current_cuts'],z['upper_guide'] or 10**20,z['key']))
  return {**base,'matched':len(rows),'offset':off,'next_offset':off+limit if off+limit<len(rows) else None,'rows':rows[off:off+limit]}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['summary','property','suburb','sales','opportunities','registered_sales']);p.add_argument('--address');p.add_argument('--suburb');p.add_argument('--kind',choices=['house','townhouse']);p.add_argument('--title-class',choices=['strata','non_strata']);p.add_argument('--days',type=int);p.add_argument('--limit',type=int);p.add_argument('--offset',type=int);p.add_argument('--max-price-aud',type=int);p.add_argument('--min-reductions',type=int);a=vars(p.parse_args());action=a.pop('action');print(json.dumps(query(action,**{k:v for k,v in a.items() if v is not None}),indent=2))
