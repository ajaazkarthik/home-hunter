"""Central gate, exact-address work routing, and versioned local research caches.
No network calls. Raw captures are archived before admission. Listing ID is not a dwelling ID.
"""
import json,sqlite3,pathlib,datetime,re,collections,functools
from contextlib import closing
from listing_facts import address_key,link_key
from twice_weekly.common import SEARCH,DATA,ROOT,load,norm
from twice_weekly import prices,crime
from school_metrics import usable_address
DB=DATA/'listing_history.sqlite'
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_intake_gate(run_at TEXT,listing_id TEXT,address TEXT,dwelling_key TEXT,eligible INTEGER NOT NULL,reason TEXT NOT NULL,lane TEXT NOT NULL,price_low INTEGER,price_high INTEGER,range_above_cap INTEGER NOT NULL,detail TEXT NOT NULL,PRIMARY KEY(run_at,listing_id));
CREATE TABLE IF NOT EXISTS monitor_enrichment_outcomes(dwelling_key TEXT,field TEXT,status TEXT NOT NULL,review_id TEXT NOT NULL,detail TEXT NOT NULL,PRIMARY KEY(dwelling_key,field));
CREATE TABLE IF NOT EXISTS monitor_dwelling_field_state(dwelling_key TEXT,field TEXT,status TEXT NOT NULL,detail TEXT NOT NULL,PRIMARY KEY(dwelling_key,field));
CREATE TABLE IF NOT EXISTS monitor_dwelling_work(dwelling_key TEXT PRIMARY KEY,last_attempt TEXT,status TEXT NOT NULL,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_suburb_value_cache(suburb_key TEXT,kind TEXT,source_version TEXT,as_of TEXT,payload TEXT NOT NULL,PRIMARY KEY(suburb_key,kind,source_version));
CREATE TABLE IF NOT EXISTS monitor_suburb_crime_cache(suburb_key TEXT,source_version TEXT,payload TEXT NOT NULL,PRIMARY KEY(suburb_key,source_version));
CREATE TABLE IF NOT EXISTS monitor_subject_sales_cache(dwelling_key TEXT,source_version TEXT,payload TEXT NOT NULL,PRIMARY KEY(dwelling_key,source_version));
CREATE VIEW IF NOT EXISTS monitor_eligible_inventory AS SELECT c.*,g.lane,g.reason AS gate_reason,g.range_above_cap FROM monitor_current_inventory c JOIN monitor_intake_gate g ON g.run_at=c.run_at AND g.listing_id=c.listing_id WHERE g.eligible=1;
CREATE VIEW IF NOT EXISTS monitor_campaign_events AS
WITH h AS (SELECT *,lag(seen_at) OVER w AS previous_seen,lag(price_low) OVER w AS previous_low,lag(price_high) OVER w AS previous_high FROM observations WINDOW w AS(PARTITION BY listing_id ORDER BY julianday(seen_at),seen_at,source))
SELECT *,CASE WHEN price_low IS NULL THEN 'PRICE_WITHHELD' WHEN previous_low IS NULL THEN 'PRICE_RESTORED' WHEN price_low<previous_low THEN 'DECREASE' WHEN price_low>previous_low THEN 'INCREASE' ELSE 'UPPER_BOUND_CHANGE' END AS event_type FROM h WHERE previous_seen IS NOT NULL AND (price_low IS NOT previous_low OR price_high IS NOT previous_high);
"""
def connect():
 c=sqlite3.connect(DB,timeout=30);c.executescript(SCHEMA);return c
def valid_address(a):
 return usable_address(a) and not re.search(r'\b(?:TBA|TBC|TBD|proposed road|unknown road|address on request)\b',str(a),re.I)
def gate(card,cr,search=None):
 search=SEARCH if search is None else search
 lo,hi=prices.parse(card.get('price_text'))
 if not lo:return 'NO_NUMERIC_PRICE',lo,hi
 if not valid_address(card.get('address')):return 'NO_USABLE_ADDRESS',lo,hi
 if any((card.get(k) or 0)<v for k,v in [(k,search[n]) for k,n in [('beds','min_beds'),('baths','min_baths'),('cars','min_cars')]]):return 'LAYOUT',lo,hi
 if lo>search['max_price']:return 'ABOVE_LOWER_GUIDE_CAP',lo,hi
 if crime.over_limit(crime.lookup(cr,card.get('suburb')),cr['nsw_rate_per_100k'],search['crime_limit_multiple_of_nsw']):return 'CRIME_THRESHOLD',lo,hi
 return 'ELIGIBLE',lo,hi
def prior_evidence():
 from housing_sources import EvidenceIndex
 from housing_review import load_entry
 idx=EvidenceIndex(ROOT)
 with closing(sqlite3.connect('file:'+str(ROOT/'data/housing_intake.sqlite')+'?mode=ro',uri=True)) as c:
  for v, in c.execute('SELECT payload FROM observations ORDER BY rowid'):load_entry(idx,json.loads(v))
 return idx
def retry_due(notes,field,point,today=None,max_age_days=None):
 import datetime as dt
 if not notes or (field!='parcel' and not point):return False
 now=today or dt.date.today()
 dates=[str(n.get('date') or '')[:10] for n in notes]
 try:age=(now-dt.date.fromisoformat(max(dates))).days
 except ValueError:return True
 # Do not clear an earlier hazard on a timeout. Retry failures after a cooldown.
 last=notes[dates.index(max(dates))]
 if last.get('severity')=='unavailable':return age>=7
 return age>=(max_age_days or {'parcel':180,'commute':7,'station':90,'flood':30,'bushfire':30}[field])

def plan(persist=True,max_age_days=None):
 sd=load(DATA/'search_latest.json');capture_search=dict(SEARCH,**sd.get('filters',{}));cr=load(DATA/'suburb_crime_rates.json');idx=prior_evidence()
 with closing(connect()) as c,c:
  known={r[0]:r[1] for r in c.execute('SELECT listing_id,first_seen FROM listings')}
  reviewed={address_key(a) for a, in c.execute('SELECT DISTINCT address FROM monitor_dossiers')}
  rawcache=load(DATA/'framework_checks.json',{})
  attempts={address_key(a):v for a,v in rawcache.items()}
  persisted=dict(c.execute('SELECT dwelling_key,status FROM monitor_dwelling_work'))
  counters=collections.Counter();eligible=[];run=sd['run_at']
  if persist:
   version=cr.get('source_last_modified') or cr.get('period')
   c.executemany('INSERT OR IGNORE INTO monitor_suburb_crime_cache VALUES(?,?,?)',((k,version,json.dumps(dict(v,period=cr['period'],nsw_rate_per_100k=cr['nsw_rate_per_100k'],source=cr['source']))) for k,v in cr['suburbs'].items()))
  for x in sd['cards']:
   reason,lo,hi=gate(x,cr,capture_search);a=x.get('address') or '';key=address_key(a) if valid_address(a) else '';lid=str(x['listing_id']);lane='EXCLUDED';detail={}
   if reason=='ELIGIBLE':
    from housing_review import admit
    k=idx.key(a);notes=list(idx.notes.get(k,[]));prior=attempts.get(key)
    if prior:notes+=prior.get('notes',[])
    if key in persisted:
     rec=c.execute('SELECT payload FROM monitor_dwelling_work WHERE dwelling_key=?',(key,)).fetchone()
     if rec:notes+=json.loads(rec[0])
    has_attempt=bool(prior or persisted.get(key) or any(n['check']=='parcel' for n in notes))
    is_known=bool(key in reviewed or idx.facts.get(k) and has_attempt)
    campaign_old=lid in known and datetime.datetime.fromisoformat(known[lid].replace('Z','+00:00'))<datetime.datetime.fromisoformat(run)
    resolved,_,identity_reason=admit(idx,dict(address=a,url=x.get('url')))
    lane=('EXISTING_CAMPAIGN' if campaign_old else 'RELISTED_DWELLING') if is_known else 'NEW_DWELLING'
    # Existing source outcomes, including dated negative findings, are not blindly retried.
    field_states={};fields=('parcel','flood','bushfire','commute','station')
    point=next((n['summary'] for n in reversed(notes) if n['check']=='parcel' and isinstance(n.get('summary'),dict) and n['summary'].get('lat') and n['summary'].get('lon') and str(n['summary'].get('verification','')).startswith('ADDRESS_POINT_MATCHED')),None)
    for f in fields:
     seen=[n for n in notes if n['check']==f]
     if not resolved:status='IDENTITY_REVIEW'
     elif any(n.get('severity') in ('evidence','hold','review') for n in seen):status='CACHED_EVIDENCE' if f!='parcel' or point else 'NO_VERIFIED_POINT'
     elif seen:status='ATTEMPTED_UNAVAILABLE'
     elif f!='parcel' and not point and has_attempt:status='BLOCKED_NO_POINT'
     else:status='UNATTEMPTED'
     if resolved and retry_due(seen,f,point,max_age_days=max_age_days):status='REFRESH_DUE'
     field_states[f]=status
     if persist:c.execute('INSERT OR REPLACE INTO monitor_dwelling_field_state VALUES(?,?,?,?)',(key,f,status,json.dumps({'observations':len(seen),'last_date':max((str(n.get('date') or '') for n in seen),default='')})))
    todo=[f for f in fields if field_states[f] in ('UNATTEMPTED','REFRESH_DUE')]
    if not has_attempt and resolved:todo=list(fields)
    if 'parcel' in todo:
     # Re-evaluate downstream checks whenever the location may have been corrected.
     todo=list(fields);point=None
    if re.search(r'under[ _](?:offer|contract)|withdrawn|sold',str(x.get('banner') or ''),re.I):todo=[]
    if not resolved:lane='IDENTITY_REVIEW';todo=[]
    elif is_known and todo:lane='EXISTING_MISSING_CHECKS'
    needs=bool(todo)
    detail=dict(official_check_required=needs,required_fields=todo,field_states=field_states,prior_official_attempt=has_attempt,known_dwelling=is_known,prior_campaign=campaign_old,identity_reason=identity_reason,identity_basis='Normalized exact advertised address including unit; not certified title identity')
    eligible.append(dict(x,_work_lane=lane,_needs_checks=needs,_required_fields=todo,_cached_point=point))
   counters[reason]+=1
   if reason=='ELIGIBLE':counters[lane]+=1;counters['OFFICIAL_LOOKUP_REQUIRED']+=int(detail['official_check_required'])
   if persist:c.execute('INSERT OR REPLACE INTO monitor_intake_gate VALUES(?,?,?,?,?,?,?,?,?,?,?)',(run,lid,a,key,int(reason=='ELIGIBLE'),reason,lane,lo,hi,int(bool(hi and hi>capture_search['max_price'])),json.dumps(detail)))
  if persist:
   c.execute("INSERT OR REPLACE INTO monitor_state VALUES('intake_gate_version','STRICT_ADDRESS_V1')")
  print('INCREMENTAL GATE',dict(counters),flush=True)
 return eligible,dict(counters)
def record_attempt(address,notes):
 key=address_key(address);status='ATTEMPTED_WITH_GAPS' if any(n.get('severity')=='unavailable' for n in notes) or len({n['check'] for n in notes})<5 else 'ATTEMPTED'
 with closing(connect()) as c,c:
  c.execute('INSERT OR REPLACE INTO monitor_dwelling_work VALUES(?,?,?,?)',(key,datetime.datetime.now().astimezone().isoformat(),status,json.dumps(notes)))
@functools.lru_cache(maxsize=1)
def sales_version():
 p=DATA/'vg_sales.sqlite';m=load(DATA/'vg_sales_meta.json',{})
 # Rolling calculation anchored to source snapshot date; refresh only when sales dataset version changes.
 return str(m.get('signature') or p.stat().st_mtime_ns)+':suburb_v1:'+str(p.stat().st_size)+':'+str(p.stat().st_mtime_ns)
@functools.lru_cache(maxsize=4096)
def suburb_value(suburb,kind):
 from twice_weekly import sales
 ver=sales_version();sub=norm(suburb)
 with closing(connect()) as c,c:
  r=c.execute('SELECT payload FROM monitor_suburb_value_cache WHERE suburb_key=? AND kind=? AND source_version=?',(sub,kind,ver)).fetchone()
  if r:return json.loads(r[0])
  with closing(sales.con()) as sc:q=dict(comps=sales.suburb_recent(sc,suburb,kind),trend=sales.year_trend(sc,suburb,kind))
  q['source_version']=ver;q['as_of']=datetime.date.today().isoformat()
  c.execute('INSERT INTO monitor_suburb_value_cache VALUES(?,?,?,?,?)',(sub,kind,ver,q['as_of'],json.dumps(q)))
  return q
@functools.lru_cache(maxsize=4096)
def own_sales(address):
 from twice_weekly import sales
 ver=sales_version();key=address_key(address)
 with closing(connect()) as c,c:
  r=c.execute('SELECT payload FROM monitor_subject_sales_cache WHERE dwelling_key=? AND source_version=?',(key,ver)).fetchone()
  if r:return json.loads(r[0])
  with closing(sales.con()) as sc:q=sales.own_history(sc,address)
  c.execute('INSERT INTO monitor_subject_sales_cache VALUES(?,?,?)',(key,ver,json.dumps(q)))
  return q
def store_enrichment_outcomes(report,review_id):
 # Dated coverage per field. Unknown is not clearance and is not a reason to re-run all research.
 with closing(connect()) as c,c:
  for key,d in report['dossiers'].items():
   m=d.get('market') or {};missing={x['field']:x['looked'] for x in m.get('missing',[])}
   mapping={'suburb sales':'suburb_sales','suburb value':'worth','suburb trend':'suburb_trend','own sale history':'own_sales','crime vs NSW average':'crime','school information':'school_performance','exact school catchment':'schools','nearest station':'station','two-way commute from the exact address':None,'year built':'year_built','listing description':'listing_text','council rates':None,'strata levies':None,'water rates':None,'negotiation':'negotiation'}
   for field,attr in mapping.items():
    val=m.get(attr) if attr else (d['fields'].get('commute') if field.startswith('two-way') else (m.get('outgoings') or {}).get({'strata levies':'strata','water rates':'water_rates','council rates':'council_rates'}.get(field,'council_rates')))
    status='CACHED_OR_COMPUTED' if val else 'PAUSED' if field=='year built' else 'NOT_APPLICABLE' if field=='strata levies' and d.get('category')=='house' and not m.get('strata_unit') and not m.get('strata_plan') else 'UNAVAILABLE_OR_PENDING'
    if field=='negotiation' and val and not val.get('available'):status='WITHHELD'
    if field in ('strata levies','council rates','water rates') and m.get('outgoing_evidence'):
     fee=m['outgoing_evidence'][{'strata levies':'strata','council rates':'council_rates','water rates':'water_rates'}[field]]
     val=fee;status=fee['status']
    c.execute('INSERT OR REPLACE INTO monitor_enrichment_outcomes VALUES(?,?,?,?,?)',(key,field,status,review_id,json.dumps({'missing_reason':missing.get(field),'source_review':review_id,'value':val})))
def campaign_history(lid):
 with closing(sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True)) as c:
  c.row_factory=sqlite3.Row
  return [dict(r) for r in c.execute('SELECT seen_at,source,price_text,price_low,price_high,banner,auction FROM observations WHERE listing_id=? ORDER BY julianday(seen_at),seen_at,source',(str(lid),))]
if __name__=='__main__':plan()
