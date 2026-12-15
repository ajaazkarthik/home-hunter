"""Evidence-gated inspection shortlist, not an offer, valuation or live-market guarantee."""
import argparse,csv,datetime,hashlib,json,pathlib,re
from zoneinfo import ZoneInfo
from buyer_dashboard import page,E,detail_table
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';R=ROOT/'reports'
TZ=ZoneInfo('Australia/Sydney')
def load(p):return json.loads(p.read_text())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def today():return datetime.datetime.now(TZ).date().isoformat()
def amount(s):
 vals=re.findall(r'\$([\d,]+(?:\.\d+)?)',s)
 return float(vals[-1].replace(',','')) if vals else None
def fresh(t):return str(t)[:10]==today()
def validate(plan,registry,health,receipt,rows):
 ids={x['id'] for x in registry}
 if not ids or ids!={x['id'] for x in plan['sources']} or ids!={x['id'] for x in health['sources']}:raise ValueError('Source registry/plan/health mismatch')
 if not fresh(plan['generated']) or not fresh(health['generated']) or not fresh(receipt['checked_on']):raise ValueError('Current dated source review/discovery receipt required')
 if not receipt.get('gmail_checked') or not receipt.get('listing_review_completed'):raise ValueError('Fresh discovery and listing review required')
 required={'alternative_listing_discovery.py','property_feed.py','search_coverage_audit.py','nearby_fresh_leads.py','buyer_dashboard.py','bowerbird_import.py','openlandfabric_refresh.py','integrate_five_sources.py','refresh_candidate_enrichment.py','ingest_targeted_evidence.py','pipeline_health.py','guided_source_plan.py'}
 if not required<=set(receipt['completed_stages']):raise ValueError('Required refresh stages missing')
 if receipt['dashboard_sha256']!=sha(R/'buyer_summary.csv') or receipt['feed_sha256']!=sha(D/'property_first_candidates.json'):raise ValueError('Dashboard/feed changed after review, regenerate receipt')
 if len(rows)!=health['rows']:raise ValueError('Row count mismatch')
 audit=load(D/'search_coverage_audit_current.json')
 if not fresh(audit.get('checked_on','')) or audit.get('status')!='PASS_KNOWN_ALERT_MESSAGES_AND_CORE_PROPERTIES_ONLY':raise ValueError('Fresh full-category connected REA saved-search coverage audit required')
 if audit.get('feed_sha256')!=sha(D/'property_first_candidates.json'):raise ValueError('Coverage test and candidate feed no longer match')
 return ids
def rank(rows):
 from listing_facts import price_parse
 rules=load(D/'rea_master_owner_policy_current.json')['type_policies']
 types={t.title():v['cap'] for t,v in rules.items() if v.get('enabled',True)}
 from housing_review import EvidenceIndex,load_entry,screen
 import sqlite3
 index=EvidenceIndex(ROOT)
 intake=D/'housing_intake.sqlite'
 if intake.exists():
  db=sqlite3.connect(intake.as_uri()+'?mode=ro',uri=True)
  try:
   for payload, in db.execute('SELECT payload FROM observations ORDER BY rowid'):load_entry(index,json.loads(payload))
  finally:db.close()
 out={k:[] for k in types};held=[]
 for x in rows:
  t=x['dwelling_type']
  if 'shortlist' not in x['tier'].lower() or t not in types:continue
  key=index.key(x['address'])
  if key in index.facts:
   current=screen(index,key)
   if current['blockers'] or current['strict']['result']=='OUTSIDE':
    held.append({**x,'rank_hold':'; '.join(current['blockers']+current['strict']['failed'])})
    continue
  guide=price_parse(x['price']);cost=guide['upper_aud'] if guide['upper_limit_known_from_ad'] else None
  max_commute=rules[t.lower()]['journey_minutes_each_way']
  layout=re.fullmatch(r'(\d+)/(\d+)/(\d+)',x['beds_baths_parking'])
  commute=re.search(r'(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?) min',x['commute'])
  fee=re.search(r'Strata/q \$([\d,]+)',x['ownership_fees'])
  if not cost or cost>types[t] or not layout or any(int(v)<m for v,m in zip(layout.groups(),(3,1,1))):continue
  if not commute or max(map(float,commute.groups()))>max_commute:held.append({**x,'rank_hold':'Missing/over-limit planned commute'});continue
  if not fee and t!='House':held.append({**x,'rank_hold':'Strata fee unknown; cannot rank as low-strata deal'});continue
  if any('Mapped:' in x[z] or x[z].startswith('UNKNOWN') for z in ('flood','bushfire')):held.append({**x,'rank_hold':'Mapped or missing hazard screen requires review'});continue
  out[t].append(x)
 for t,seq in out.items():
  if t=='House':
   # Show concrete alternatives by commute; no invented model or unconditional zero levies.
   seq.sort(key=lambda x:(max(map(float,re.search(r'(\d+(?:\.\d+)?)/(\d+(?:\.\d+)?) min',x['commute']).groups())),amount(x['price'])))
  else:
   seq.sort(key=lambda x:(amount(re.search(r'Strata/q \$[\d,]+',x['ownership_fees']).group()),amount(x['price'])))
 return out,held
def main():
 parser=argparse.ArgumentParser();parser.add_argument('--receipt',default=str(D/'recommendation_refresh_receipt.json'));args=parser.parse_args()
 p=pathlib.Path(args.receipt)
 if not p.is_file():raise SystemExit('BLOCKED: no current recommendation refresh receipt; never reuse old ranked result as fresh')
 try:
  plan=load(D/'guided_source_plan_current.json');registry=load(ROOT/'source_registry.json');health=load(D/'pipeline_health_current.json');receipt=load(p);rows=list(csv.DictReader((R/'buyer_summary.csv').open()))
  ids=validate(plan,registry,health,receipt,rows)
 except (ValueError,KeyError,OSError) as e:raise SystemExit('BLOCKED: '+str(e))
 groups,held=rank(rows)
 result={'generated':datetime.datetime.now(TZ).isoformat(),'status':'PROVISIONAL_INSPECTION_QUEUE','coverage':'Targeted run with fresh discovery, individual applicable address screening, dated reused evidence; not all 30 live refreshed or legal/title clearance','receipt':receipt,'source_inventory':plan['sources'],'groups':groups,'held':held,'reference_count':len(rows)}
 (D/'value_rank_current.json').write_text(json.dumps(result,indent=2)+'\n')
 cols=['address','price','beds_baths_parking','land','last_sale','year_built_age','commute','rail_walk','ownership_fees','school_catchment','crime_hotspots','flood','bushfire','strata_scheme','building_orders_status','avm','tenancy']
 body='<h1>Evidence-gated inspection queue</h1><p>'+E(result['coverage'])+'</p><p><a href="buyer_dashboard.html">Full dashboard</a> · <a href="pipeline_health.html">Source health</a></p>'
 for t,seq in groups.items():body+='<h2>'+E(t)+'</h2>'+detail_table(cols,[[x[k] for k in cols] for x in seq])
 body+='<h2>Held from ranking</h2>'+detail_table(['Address','Reason'],[[x['address'],x['rank_hold']] for x in held])
 body+='<h2>All registered source statuses</h2>'+detail_table(['Source','State','Date','Next action'],[[x['id'],x['status'],x['evidence_date'],x['action']] for x in plan['sources']])
 (R/'value_rank_current.html').write_text(page('Evidence-gated recommendations',body))
 print('GATE PASS',len(ids),'sources reviewed via inventory',len(rows),'references',[(k,len(v)) for k,v in groups.items()],len(held),'held; PROVISIONAL ONLY')
if __name__=='__main__':main()
