"""Cache-first evidence and single-campaign price ledger for the home review."""
import sqlite3,json,datetime,re,collections,hashlib
from pathlib import Path
from contextlib import closing
ROOT=Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
VERSION='family-v2'
SNAPSHOT='2b62afdb659e46ff987aa6ade342719e'
def encode(v):return json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def call(name,**kw):
 import site_context_mcp
 r=site_context_mcp.handle(dict(jsonrpc='2.0',id=1,method='tools/call',params=dict(name=name,arguments=kw)))['result']
 if r['isError']:raise RuntimeError(name+' '+r['content'][0]['text'])
 return json.loads(r['content'][0]['text'])
def ensure(c,rid):
 c.executescript("""
 CREATE TABLE IF NOT EXISTS monitor_home_frozen_history(dwelling_key TEXT PRIMARY KEY,listing_ids TEXT NOT NULL,payload TEXT NOT NULL);
 CREATE TABLE IF NOT EXISTS monitor_home_review_cache(dwelling_key TEXT,field TEXT,revision TEXT,payload TEXT NOT NULL,PRIMARY KEY(dwelling_key,field,revision));
 CREATE TABLE IF NOT EXISTS monitor_home_decisions(review_id TEXT,dwelling_key TEXT,version TEXT,disposition TEXT,history TEXT,assessment TEXT,PRIMARY KEY(review_id,dwelling_key,version));
 CREATE TABLE IF NOT EXISTS monitor_home_runs(review_id TEXT,version TEXT,receipt TEXT,PRIMARY KEY(review_id,version));
 """)
 if c.execute("select count(*) from monitor_home_frozen_history").fetchone()[0]:return
 from free_provider_review import owner_price_history
 source=owner_price_history(c)
 base=c.execute("select run_at from monitor_active_research_scope where run_at like '2026-12-14T10:06:09%' limit 1").fetchone()
 if not base:raise ValueError('Frozen December inventory missing. Restore original snapshot.')
 records=[]
 for key,raw in c.execute("select dwelling_key,payload from monitor_active_research_scope where run_at=?",base):
  s=source.get(key,{}).get('summary') or {}
  if not s:continue
  dates=s.get('price_history') or []
  if any(z['date']>'2026-12-14' for z in dates):raise ValueError('Unexpected history after freeze')
  records.append((key,encode(sorted(str(i) for i in json.loads(raw)['campaigns'])),encode(s)))
 if not records:raise ValueError('No preserved provider data')
 with c:c.executemany('insert or ignore into monitor_home_frozen_history values(?,?,?)',records)
def rea_source(source):
 return (source or '').lower().startswith(('seed:rea_', 'rea:', 'rea_')) or source in ('rea','twice_weekly_search','realestate.com.au')
def rebuild(c,run,D):
 import price_movement
 data=collections.defaultdict(list)
 for i,t,s,l,h in c.execute('select listing_id,seen_at,source,price_low,price_high from observations'):
  if rea_source(s):data[str(i)].append(dict(seen_at=t,source=s,price_low=l,price_high=h))
 frozen={k:(json.loads(i),json.loads(v)) for k,i,v in c.execute('select * from monitor_home_frozen_history')}
 M={};O={}
 for k,a,status,raw in c.execute('select dwelling_key,address,status,payload from monitor_active_research_scope where run_at=?',(run,)):
  ids=sorted(str(i) for i in json.loads(raw)['campaigns'])
  base,summary=frozen.get(k,([],{}))
  if ids!=base:summary={}
  O[k]=dict(summary=summary)
  M[k]=(a,status,price_movement.assess(dict(guide=D[k]['guide'],campaigns=[dict(listing_id=i,observations=data[i]) for i in ids]),summary))
 return run,M,O
def timeline(x):
 # No inferred movement across two sources, withheld guides, or campaign identities.
 events=[];omitted=[];cur=collections.Counter();cuts=collections.Counter();initial=None;check=[];current_changes=[]
 single=len(x['local'])==1
 if not single:check.append('Multiple REA IDs. Keep campaigns separate.')
 for lid,q in x['local'].items():
  first=q['first_local_guide']; boundary=first['date'][:10] if first else ''
  prior=None;running=collections.Counter();origin=None;seen=set()
  for e in sorted(x['provider'] if single else [],key=lambda z:z['date']):
   day=e['date'];typ=e['event'].lower();price=e.get('price')
   sig=(day,typ,price)
   if sig in seen:continue
   seen.add(sig)
   if not boundary or day>boundary or (day==boundary and price!=first['low']):
    omitted.append([day,typ,price]);continue
   if price!=None and price<100000:check.append('Invalid historic guide');prior=None;continue
   if typ in ('withdrawn','relisted','listed'):
    running.clear();origin=price;current_changes=[]
   elif typ in ('drop','rise'):
    if not (price and prior and ((typ=='drop' and price<prior) or (typ=='rise' and price>prior))):
     check.append('Inconsistent movement');prior=None;continue
    running[typ]+=1;current_changes.append(typ)
   else:continue
   prior=price;cuts[typ]+=1;events.append([day,typ,price,price,'archive'])
  if prior is not None and first and first['low']!=prior:
   check.append('Guide changed at handover. No extra cut inferred.')
  if events and events[-1][1]=='withdrawn':origin=None
  if first:events.append([boundary,'first REA',first['low'],first['high'],lid])
  if q['conflicting_timestamps']:check.append('Conflicting simultaneous REA observations')
  for z in q['events']:
   typ={'CUT':'drop','RISE':'rise','MIXED_RANGE':'mixed','PRICE_WITHHELD':'withheld'}[z['type']]
   a,b=z.get('after',[None,None]);events.append([z['date'][:10],typ,a,b,lid]);cuts[typ]+=1
   running[typ]+=1;current_changes.append(typ)
  if single:
   cur=running
   if first and not q['conflicting_timestamps'] and not q['withheld_count']:
    initial=origin or first['low']
  if not single:events.append(['','end of ID',None,None,lid])
 if x.get('card'):check.append('Undated comparison retained outside event counts')
 if omitted:
  local_prices={v[2] for v in events if v[4]!='archive'}
  if any(e[2] not in local_prices for e in omitted):check.append('Overlapping provider values differ. REA controls.')
 pct=round(100*(initial-x['lo'])/initial,2) if initial and x['lo'] else None
 return dict(events=events,initial=initial,net_pct=pct,checks=check,omitted=omitted,counts={k:cuts[k] for k in ('drop','rise','withdrawn','relisted','mixed','withheld')},current=cur['drop'],rises=cur['rise'],last=current_changes[-1] if current_changes else None,joined=any(v[-1]=='archive' for v in events))
def schools(profile):
 result=[]
 for t in ('primary','secondary'):
  for s in (profile or {}).get(t,[]):
   z=s.get('standard_score') or {}
   result.append(dict(stage=t,code=str(s.get('code')),name=s.get('name') or 'Unknown',basis=s.get('basis') or 'unverified',exact=(s.get('basis') or '').startswith('Official mapped catchment'),score=z.get('score'),icsea=s.get('icsea'),icsea_data_date=s.get('data_date'),year=z.get('year'),status=z.get('status'),urls=[u for u in z.get('sources',[]) if u.startswith('https://')],grade=z.get('grade'),reading=z.get('reading'),numeracy=z.get('numeracy')))
 return result
def prepare(c,D,run,rid):
 import official_site_context as site, official_extra_context as extra, independent_market as im, school_metrics as sm
 import site_context_mcp
 from listing_facts import address_key
 state=dict(c.execute('select name,value from monitor_state'))
 if state['published_review_id']!=rid or state['inventory_review_id']!=rid:raise ValueError('Inventory and published reviews differ')
 registry=site_context_mcp.handle({'id':1,'method':'tools/list'})['result']['tools']
 tools={z['name'] for z in registry}
 audit=dict(registry=sorted(tools),calls=[],cache_hits=0,new_cache=0,site_missing=0,site_writes=0,fields=list(site.FIELDS)+list(extra.FIELDS),status={})
 cache={(k,f,rev):json.loads(v) for k,f,rev,v in c.execute('select * from monitor_home_review_cache')}
 def missing(k,a,field,tool,revision):
  key=(k,field,revision)
  if key in cache:audit['cache_hits']+=1;return cache[key]
  if tool not in tools:raise ValueError('MCP tool missing '+tool)
  audit['calls'].append([field,a])
  result=call(tool,address=a)
  if address_key(result['address'])!=k or result.get('inventory_run')!=run:raise ValueError('MCP identity mismatch')
  if field=='neighbourhood':
   result={n:result.get(n) for n in ('commute','school_performance','notes','station')}
  elif field.startswith('market_'):result=result['evidence']
  with c:c.execute('insert or ignore into monitor_home_review_cache values(?,?,?,?)',(*key,encode(result)))
  cache[key]=result;audit['new_cache']+=1
  return result
 active={k:d for k,d in D.items() if site.active(d)}
 market=collections.defaultdict(dict)
 for k,f,v in c.execute('select dwelling_key,field,payload from monitor_independent_market where version=?',(im.VERSION,)):market[k][f]=json.loads(v)
 captured={str(r[0]) for r in c.execute('select distinct listing_id from monitor_listing_detail_captures')}
 family={}
 for k,d in active.items():
  a=d['address'];m=d['market']
  assert address_key(a)==k
  o=site.for_dossier(d);ex=extra.for_dossier(d)
  if set(site.FIELDS)-set(o) or set(extra.FIELDS)-set(ex):
   audit['site_missing']+=1;audit['calls'].append(['site',a])
   try:response=None if '--address-review' in __import__('sys').argv else call('nsw_property_site_context',address=a,fetch_missing=True)
   except RuntimeError as exc:
    audit.setdefault('site_fetch_errors',[]).append([a,str(exc)[:250]])
    response=None
   if response is not None:
    if address_key(response['address'])!=k:raise ValueError('Wrong site returned')
    audit['site_writes']+=sum((response.get(n) or {}).get('new_field_outcomes',0) for n in ('receipt','additional_receipt'))
   o=site.for_dossier(d);ex=extra.for_dossier(d)
  # An absent stored outcome is neutral. This report-only placeholder is not source evidence.
  o={f:o.get(f,{'status':'NO_STORED_OUTCOME'}) for f in site.FIELDS}
  ex={f:ex.get(f,{'status':'NO_STORED_OUTCOME'}) for f in extra.FIELDS}
  for f,z in {**o,**ex}.items():
   count=audit['status'].setdefault(f,collections.Counter());count[z['status']]+=1
  m.update(official_site_context=o,official_extra_context=ex,official_site_rows=site.report_rows(o),official_extra_rows=extra.report_rows(ex))
  for field,name in [('valuation','nsw_property_valuation'),('rent','nsw_rental_benchmark'),('growth','nsw_suburb_growth'),('demographics','nsw_suburb_demographics')]:
   if not (m.get('independent_market') or {}).get(field):
    val=market[k].get(field) or missing(k,a,'market_'+field,name,im.VERSION)
    m.setdefault('independent_market',{})[field]=val
  ids=[str(z['listing_id']) for z in d['campaigns']]
  if not set(ids)&captured:
   r=missing(k,a,'listing','nsw_property_listing_evidence',','.join(ids))
   for entry in r.get('captures',[]):
    if str(entry['listing_id']) in ids and entry.get('description'):m['fallback_description']=entry['description'];break
  if not m.get('outgoing_evidence'):
   r=missing(k,a,'costs','nsw_property_ownership_costs',','.join(ids))
   m['outgoing_evidence']=r.get('reported_fees') or {}
   m['official_outgoing_estimates']=r.get('government_scenarios') or {}
  if not m.get('property_size') or not d.get('building_age'):
   r=missing(k,a,'area','nsw_property_area_title',','.join(ids))
   m['property_size']=m.get('property_size') or r.get('area') or {}
   d['building_age']=d.get('building_age') or r.get('building_age') or {}
  p=sm.for_address(a,m.get('schools')) or m.get('school_performance')
  # The neighbourhood tool reads the stored dossier, including earlier exact notes.
  # Cache unavailable outcomes too. New field data or a changed location changes the key.
  if not p or not m.get('station') or not d['fields'].get('commute',{}).get('value'):
   rev=hashlib.sha256(encode([site.point(d),d['fields'].get('commute'),m.get('station'),m.get('schools'),sm.STANDARD_ID]).encode()).hexdigest()
   result=missing(k,a,'neighbourhood','nsw_property_neighbourhood',rev)
   p=p or result.get('school_performance')
   if not m.get('station') and result.get('station'):m['station']=result['station']
   if not d['fields'].get('commute',{}).get('value') and (result.get('commute') or {}).get('value'):d['fields']['commute']=result['commute']
  m['school_performance']=p
  family[k]=schools(p)
 return audit,family
def enrich(D,doc,run,rid):
 import property_mcp_tools as mcp
 ctx=mcp.review_context.set(doc)
 try:
  with closing(sqlite3.connect(DB,timeout=30)) as c:
   ensure(c,rid)
   return prepare(c,D,run,rid)
 finally:mcp.review_context.reset(ctx)
def persist(j):
 with closing(sqlite3.connect(DB,timeout=25)) as c,c:
  c.execute('begin immediate')
  state=dict(c.execute('select name,value from monitor_state'))
  if j['rid']!=state['inventory_review_id'] or j['run']!=state['current_search_run']:raise ValueError('Inventory changed')
  for x in j['rows']:
   assessment={f:x[f] for f in ['a','ids','address_resolved','hazard_evidence','contract_blockers','year','age','age_source','group','scores','school_fallback','overlay_ranking','value_cost_context','priority_recovery','score','parts','tr','station','bus','condition','notes','works','reasons','scorerank','baserank','hi','lo']}
   assessment['address_location']=x.get('address_location',{})
   c.execute("""insert into monitor_home_decisions values(?,?,?,?,?,?) on conflict(review_id,dwelling_key,version) do update set disposition=excluded.disposition,history=excluded.history,assessment=excluded.assessment where history!=excluded.history or assessment!=excluded.assessment or disposition!=excluded.disposition""",(j['rid'],x['k'],VERSION,x['group'],encode(x['history']),encode(assessment)))
  c.execute('insert or replace into monitor_home_runs values(?,?,?)',(j['rid'],VERSION,encode(j['audit'])))
