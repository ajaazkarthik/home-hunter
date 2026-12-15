"""Current-inventory gap ledger and locally held evidence; no restricted-provider collection.
Current sale campaign status is a dated observation, not live verification.
Keep historical sold transactions as price evidence, not research targets.
"""
import collections,sqlite3,json,hashlib,re,pathlib
from contextlib import closing
from listing_facts import address_key
import property_size as s
ROOT=s.ROOT
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_active_research_scope(run_at TEXT,dwelling_key TEXT,address TEXT,status TEXT,payload TEXT,PRIMARY KEY(run_at,dwelling_key));
CREATE TABLE IF NOT EXISTS monitor_active_field_coverage(run_at TEXT,dwelling_key TEXT,field TEXT,status TEXT,payload TEXT,PRIMARY KEY(run_at,dwelling_key,field));
CREATE TABLE IF NOT EXISTS monitor_supplementary_provider_evidence(fingerprint TEXT PRIMARY KEY,dwelling_key TEXT,provider TEXT,observed_on TEXT,source TEXT,status TEXT,payload TEXT);
CREATE TABLE IF NOT EXISTS monitor_listing_characteristic_evidence(capture_id TEXT,field TEXT,evidence TEXT,PRIMARY KEY(capture_id,field,evidence));
"""
FIELDS={
 'orientation':r'\b(?:north|south|east|west)(?:[- ](?:east|west))?[- ]facing\b|\b(?:north|south|east|west)(?:[- ](?:east|west))?\s+(?:aspect|orientation)\b',
 'terrain':r'\b(?:level block|flat block|level land|flat land|sloping block|sloping land|elevated block|elevated position|steep driveway|gentle slope)\b',
 'privacy':r'\b(?:private courtyard|private backyard|private garden|private outdoor|not overlooked|no rear neighbours|no rear neighbors|secluded)\b',
 'street_context':r'\b(?:quiet street|quiet cul-de-sac|cul-de-sac|busy road|main road|corner block|battle-axe|battleaxe)\b',
 'title_wording':r'\b(?:Torrens title|community title|strata title|no strata fees|no strata levies|no body corporate)\b'
}
def extract(text):
 for field,pat in FIELDS.items():
  for match in re.finditer(pat,text or '',re.I):
   start=max(0,match.start()-75);end=min(len(text),match.end()+75)
   yield field,text[start:end].strip()
def sync(report):
 run=report.get('inventory_run');assert run
 ds=list(report['dossiers'].values());stamp=s.now()
 guided=json.loads((ROOT/'data/personal_guided_provider_notes.json').read_text()) if (ROOT/'data/personal_guided_provider_notes.json').exists() else {}
 provider_pcts={address_key(x['address']):x['verified_reduction_pct'] for x in guided.get('rows',[]) if x.get('provider')=='DropBee' and x.get('verified_reduction_pct') is not None}
 with closing(s.connect()) as c:
  import independent_market as im
  c.executescript(SCHEMA+im.SCHEMA)
  from free_provider_review import owner_price_history, OWNER_PRICE_STATUS, STRUCTURED_PRICE_STATUSES
  owner_prices=owner_price_history(c)
  with c:
   for d in ds:
    a=d['address'];k=address_key(a);av=str(d.get('availability') or '')
    status='EXCLUDED_SOLD_OR_WITHDRAWN' if re.search(r'\bsold\b|withdrawn',av,re.I) else 'UNDER_OFFER_OR_CONTRACT' if re.search(r'under offer|under contract',av,re.I) else 'OBSERVED_FOR_SALE_UNCONFIRMED'
    qs=d.get('campaigns',[]);ids=[str(q['listing_id']) for q in qs]
    c.execute('INSERT OR REPLACE INTO monitor_active_research_scope VALUES(?,?,?,?,?)',(run,k,a,status,json.dumps(dict(availability=av,campaigns=ids,as_of=run,checked_at=stamp))))
    # Preserve the existing permitted guided evidence only, not new provider retrieval.
    for x in d.get('free_provider_evidence',[]):
     if x.get('status') in STRUCTURED_PRICE_STATUSES and isinstance(x.get('summary'),dict) and k in owner_prices:continue # Already stored with original provenance.
     raw=json.dumps(x,sort_keys=True,ensure_ascii=False);sig=hashlib.sha256((k+raw).encode()).hexdigest()
     c.execute('INSERT OR IGNORE INTO monitor_supplementary_provider_evidence VALUES(?,?,?,?,?,?,?)',(sig,k,x.get('provider'),x.get('observed_on'),x.get('source'),x.get('status'),raw))
    if k in owner_prices:
     op=dict(owner_prices[k]);g=d.get('guide') or {};lo=g.get('lower_aud');hi=g.get('upper_aud')
     price=op['summary']['provider_current_price']
     op.update(inventory_run=run,match_state=status,latest_rea_guide_low=lo,latest_rea_guide_high=hi,
       rea_comparison='NO_CURRENT_REA_NUMERIC_GUIDE' if lo is None or hi is None else 'WITHIN_LATEST_REA_GUIDE' if lo<=price<=hi else 'DIFFERS_FROM_LATEST_REA_GUIDE')
     c.execute('INSERT OR REPLACE INTO monitor_active_field_coverage VALUES(?,?,?,?,?)',(run,k,'dropbee_reported_price_history',op.get('status',OWNER_PRICE_STATUS),json.dumps(op,ensure_ascii=False)))
    from price_movement import assess as price_movements
    moves=price_movements(d,owner_prices.get(k,{}).get('summary'))
    c.execute('INSERT OR REPLACE INTO monitor_active_field_coverage VALUES(?,?,?,?,?)',(run,k,'price_movement_counts',moves['pressure_signal'],json.dumps(moves,ensure_ascii=False)))
    if status!='OBSERVED_FOR_SALE_UNCONFIRMED':continue
    m=d.get('market',{});size=s.assess(c,a);fees=m.get('outgoing_evidence',{});est=m.get('official_outgoing_estimates',{})
    caps=[x for x in c.execute('SELECT capture_id,listing_id,coverage,description FROM monitor_listing_detail_captures WHERE dwelling_key=?',(k,)) if x[1] in ids]
    for cap,lid,cov,text in caps:
     for f,ev in extract(text):c.execute('INSERT OR IGNORE INTO monitor_listing_characteristic_evidence VALUES(?,?,?)',(cap,f,ev))
    def put(f,st,p):
     c.execute('INSERT OR REPLACE INTO monitor_active_field_coverage VALUES(?,?,?,?,?)',(run,k,f,st,json.dumps(p,ensure_ascii=False)))
    put('asking_price_history','AVAILABLE' if any(q.get('observations') for q in qs) else 'NOT_AVAILABLE',{'campaigns':ids,'observations':sum(len(q.get('observations',[])) for q in qs),'events':sum(len(q.get('events',[])) for q in qs)})
    from price_history import observed_reduction_percent
    reduction=observed_reduction_percent(d)
    put('observed_price_reduction_pct',reduction['status'],reduction)

    # Provider percentage is separate: only previously verified personal evidence, no bulk collection.
    provider_pct=provider_pcts.get(k)
    if provider_pct:
     put('dropbee_reduction_pct','VERIFIED_GUIDED_PCT',provider_pct)
    else:
     put('dropbee_reduction_pct','NOT_VERIFIED',{'reduction_pct':None,'reason':'No verified provider percentage available; no systematic retrieval authorized.'})
    q=d.get('opportunity') or {}
    if q:
     put('opportunity_ranking',q['lane'],q)
     put('price_history_verification',q['price_verification_status'],{'local_status':q['price_history_status'],'external_evidence':q['external_guide_evidence'],'verification':q['verification']})
     put('street_hotspot_context',q['street_crime'],{'at_point':q['high_at_point'],'nearby':q['nearby'],'suburb_pct':q['suburb_crime_pct']})
    put('registered_sale_history','AVAILABLE' if m.get('own_sales') else 'NO_EXACT_SALE_MATCH',{'sales':m.get('own_sales',[])})
    put('description','VISIBLE_MAIN_LISTING' if any(x[2]=='VISIBLE_MAIN_LISTING' for x in caps) else 'PARTIAL_ONLY' if caps else 'NOT_CAPTURED',{'captures':[x[0] for x in caps]})
    for f in s.FIELDS:put(f,size[f]['status'],size[f])
    put('strata_plan',(m.get('strata_plan') or {}).get('status','NOT_ESTABLISHED'),m.get('strata_plan') or {})
    for f in ('strata','council_rates','water_rates'):put(f,fees.get(f,{}).get('status','NOT_CHECKED'),{'reported':fees.get(f),'official_scenario':est.get('strata' if f=='strata' else 'council' if f=='council_rates' else 'water')})
    put('crime','AVAILABLE' if (m.get('crime') or {}).get('vs_nsw_pct') is not None else 'NOT_AVAILABLE',m.get('crime') or {})
    sc=m.get('school_performance') or {};academic=any((x.get('standard_score') or {}).get('score') is not None for x in (sc.get('primary') or [])+(sc.get('secondary') or []))
    put('school_academic','AVAILABLE' if academic else 'NOT_AVAILABLE',sc)
    for f in FIELDS:
     matches=[{'capture_id':x[0],'evidence':x[1]} for x in c.execute('SELECT capture_id,evidence FROM monitor_listing_characteristic_evidence WHERE field=? AND capture_id IN (SELECT capture_id FROM monitor_listing_detail_captures WHERE dwelling_key=?)',(f,k)) if x[0] in {v[0] for v in caps}]
     put(f,'AGENT_REPORTED_CLUE' if matches else 'NOT_STATED_IN_CAPTURE' if caps else 'NOT_CAPTURED',matches)
    for field,value in (m.get('independent_market') or {}).items():
     put('independent_'+field,value['status'],value)
     c.execute('INSERT OR REPLACE INTO monitor_independent_market VALUES(?,?,?,?,?)',(k,field,im.VERSION,value['status'],json.dumps(value,ensure_ascii=False)))
    for field,value in (m.get('official_extra_context') or {}).items():
     put('extra_'+field,value['status'],value)
    for field,value in (m.get('official_site_context') or {}).items():
     put('official_'+field,value['status'],value)
    for name in ('Knest AI','PropRadar','DropBee','Property Rove','StMate','Archistar'):
     matches=[x for x in d.get('free_provider_evidence',[]) if x.get('provider')==name]
     if name=='DropBee' and not matches:
      put('provider:'+name,'NOT_ATTEMPTED_PERMISSION_REQUIRED',{'source':'https://www.dropbee.au/terms','terms_date':'2026-11-19','reason':'Bulk copying not authorized; no approved export/API. No property lookup attempted; do not interpret as no price history.'})
     else:
      provider_status=('OWNER_SUPPLIED_UNVERIFIED_EVIDENCE' if matches and all(x.get('status')==OWNER_PRICE_STATUS for x in matches) else 'CACHED_GUIDED_EVIDENCE' if matches else 'GUIDED_LOOKUP_NOT_DONE')
      put('provider:'+name,provider_status,matches)
  print('SCOPE',c.execute('SELECT status,count(*) FROM monitor_active_research_scope WHERE run_at=? GROUP BY 1',(run,)).fetchall())
  print('COVERAGE',c.execute('SELECT field,status,count(*) FROM monitor_active_field_coverage WHERE run_at=? GROUP BY 1,2',(run,)).fetchall())
  print('SUPPLEMENTARY',c.execute('SELECT provider,count(*) FROM monitor_supplementary_provider_evidence GROUP BY 1').fetchall())
if __name__=='__main__':sync(s.current_review())
