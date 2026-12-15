"""Append-only recommendation cohorts and observed outcomes. No live scraping or ranking changes."""
import argparse,collections,datetime as dt,json,sqlite3,statistics
from contextlib import closing
from pathlib import Path
import market_liquidity_agent as m
from home_evidence import rea_source
from price_movement import local_campaign
from listing_facts import address_key
DB=m.DB
ROOT=Path(__file__).resolve().parent
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_recommendation_snapshots(
 snapshot_id TEXT PRIMARY KEY, review_id TEXT NOT NULL, inventory_run TEXT NOT NULL,
 captured_at TEXT NOT NULL, dwelling_key TEXT NOT NULL, payload TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS rec_snapshot_dwelling ON monitor_recommendation_snapshots(dwelling_key,captured_at);
CREATE TABLE IF NOT EXISTS monitor_recommendation_outcomes(
 snapshot_id TEXT NOT NULL, evidence_digest TEXT NOT NULL, checked_at TEXT NOT NULL,
 payload TEXT NOT NULL, PRIMARY KEY(snapshot_id,evidence_digest));
CREATE TRIGGER IF NOT EXISTS rec_snapshot_no_update BEFORE UPDATE ON monitor_recommendation_snapshots BEGIN SELECT RAISE(ABORT,'immutable recommendation snapshot'); END;
CREATE TRIGGER IF NOT EXISTS rec_snapshot_no_delete BEFORE DELETE ON monitor_recommendation_snapshots BEGIN SELECT RAISE(ABORT,'immutable recommendation snapshot'); END;
CREATE TRIGGER IF NOT EXISTS rec_outcome_no_update BEFORE UPDATE ON monitor_recommendation_outcomes BEGIN SELECT RAISE(ABORT,'append-only outcomes'); END;
CREATE TRIGGER IF NOT EXISTS rec_outcome_no_delete BEFORE DELETE ON monitor_recommendation_outcomes BEGIN SELECT RAISE(ABORT,'append-only outcomes'); END;
"""
def stamp(s):
 try:
  x=dt.datetime.fromisoformat(str(s).replace('Z','+00:00'))
  return x if x.tzinfo else None
 except (ValueError,TypeError):return None
def capture(c):
 c.executescript(SCHEMA)
 state=dict(c.execute('select name,value from monitor_state'))
 rid=state['inventory_review_id'];run=state['current_search_run']
 if state.get('published_review_id')!=rid:raise ValueError('Unpublished review')
 rows=c.execute("select dwelling_key,assessment,history from monitor_home_decisions where review_id=? and version='family-v2'",(rid,)).fetchall()
 scope={k:(s,json.loads(p)) for k,s,p in c.execute('select dwelling_key,status,payload from monitor_active_research_scope where run_at=?',(run,))}
 if not rows or set(scope)!={r[0] for r in rows}:raise ValueError('Review/scope mismatch')
 now=m.now().isoformat();n=0
 for k,a,h in rows:
  a,h=json.loads(a),json.loads(h)
  s,p=scope[k]
  v=a.get('value_cost_context',{}).get('valuation',{})
  q=dict(schema=1,assessment=a,history=h,original_status=s,campaigns=p['campaigns'],group=a['group'],rank=a.get('scorerank'),guide=[a.get('lo'),a.get('hi')],valuation=v,negotiation_range=None,selling_duration_prediction=None,valuation_confidence='EXPLORATORY_UNCALIBRATED' if v.get('status')=='MATCHED_DWELLING_RESEARCH_RANGE' else 'UNAVAILABLE',scope='Frozen as actually captured; inventory date is not recommendation publication date. No invented negotiation range or prediction.')
  sid=m.digest([rid,run,k,q])
  n+=c.execute('insert or ignore into monitor_recommendation_snapshots values(?,?,?,?,?,?)',(sid,rid,run,now,k,m.canonical(q))).rowcount
 c.commit()
 return dict(review=rid,inventory_run=run,new_snapshots=n,scope_count=len(rows))
def evaluate_one(snap,captured,scope,obs,sales,asof):
 start=stamp(captured)
 if not start:raise ValueError('No qualified capture timestamp')
 ids=set(map(str,snap['campaigns']))
 seen=[];last=snap['original_status'];campaigns=set(ids);events=[]
 for t,s,ii in sorted(scope,key=lambda x:x[0]):
  if not stamp(t) or not start<stamp(t)<=asof:continue
  ii=set(map(str,ii));same=bool(ids&ii)
  seen.append(dict(observed_at=t,status=s,campaign_ids=sorted(ii),original_campaign_observed=same))
  if ii and not ii&campaigns:events.append(dict(observed_at=t,type='NEW_CAMPAIGN_ID_OBSERVED_NOT_CONFIRMED_RELIST',campaign_ids=sorted(ii)))
  if same and s!=last:
   events.append(dict(observed_at=t,type='UNDER_OFFER_OBSERVED' if s=='UNDER_OFFER_OR_CONTRACT' else 'RETURNED_TO_FOR_SALE_OBSERVED' if last=='UNDER_OFFER_OR_CONTRACT' and s=='OBSERVED_FOR_SALE_UNCONFIRMED' else 'STATUS_OBSERVED',status=s))
   last=s
  campaigns.update(ii)
 price=[]
 for i in ids:
  data=[r for r in obs.get(i,[]) if stamp(r['seen_at']) and stamp(r['seen_at'])<=asof and rea_source(r['source'])]
  # Use the actual pre-capture observation as baseline; retain only later events.
  for e in local_campaign(data)['events']:
   if stamp(e['date']) and start<stamp(e['date'])<=asof:price.append(dict(e,listing_id=i))
 price.sort(key=lambda x:(x['date'],x['listing_id']))
 matched=[];other=[]
 for r in sales:
  d=m.day(r['sold_date'])
  if not d or not start.date()<d<=asof.date():continue
  if r.get('listing_id') in ids and not r.get('id_conflict') and not r.get('price_conflict'):matched.append(r)
  else:other.append(r)
 sale=matched[0] if len(matched)==1 else None
 milestones={}
 for n in (30,60,90,180):
  target=start+dt.timedelta(days=n)
  # Explicit positive sightings within seven days after a milestone; not continuous availability.
  hits=[r for r in seen if r['original_campaign_observed'] and target<=stamp(r['observed_at'])<=target+dt.timedelta(days=7)]
  if asof<target:status='NOT_DUE'
  elif sale and m.day(sale['sold_date'])<=target.date():status='REPORTED_SOLD_BY_MILESTONE'
  elif hits:status=hits[0]['status']
  else:status='UNKNOWN_NO_QUALIFYING_OBSERVATION'
  milestones[str(n)]=dict(status=status,evidence=hits)
 registered=sale.get('registry_reconciliation') if sale else None
 if registered and not start.date()<m.day(registered['contract_date'])<=asof.date():registered=None
 return dict(registered_sale=registered,status='REGISTERED_SALE_EXACT_CAMPAIGN' if registered else 'REPORTED_SOLD_EXACT_CAMPAIGN' if sale else 'CONFLICTING_SALE_REPORTS' if len(matched)>1 else 'OBSERVATION_AVAILABLE' if seen else 'UNOBSERVED_AFTER_CAPTURE',reported_sale=sale,other_dwelling_sale_reports=other,price_events=price,status_events=events,observations=seen,milestones=milestones,scope='Reported sale not registered sale unless independently linked. No disappearance-to-sale or withdrawal inference. New campaign ID is not confirmed relisting.')
def update(c):
 from outcome_evidence_extension import SCHEMA as ES,extend,import_events
 import independent_market as im
 c.executescript(SCHEMA+ES);now=m.now();scope=collections.defaultdict(list);obs=collections.defaultdict(list);sales=collections.defaultdict(list)
 for t,k,s,p in c.execute('select run_at,dwelling_key,status,payload from monitor_active_research_scope'):scope[k].append((t,s,json.loads(p)['campaigns']))
 for i,t,s,l,h in c.execute('select listing_id,seen_at,source,price_low,price_high from observations'):obs[str(i)].append(dict(seen_at=t,source=s,price_low=l,price_high=h))
 from recent_sales_agent import attach_registry_links
 for r in attach_registry_links(c,m.reconcile([json.loads(p) for p, in c.execute('select payload from monitor_liquidity_sale_evidence')])):
  sales[r['key']].append(r)
 inbox=ROOT/'data/verified_campaign_events'
 for f in sorted(inbox.glob('*.json')):import_events(c,json.loads(f.read_text()))
 events=collections.defaultdict(list)
 for k,p in c.execute('select dwelling_key,payload from monitor_verified_campaign_status'):events[k].append(json.loads(p))
 n=0;status=collections.Counter()
 latest=m.day(im.meta()['latest_contract'])
 with closing(im.ro(im.VG)) as v:
  for sid,rid,k,t,p in c.execute('select snapshot_id,review_id,dwelling_key,captured_at,payload from monitor_recommendation_snapshots').fetchall():
   snap=json.loads(p);q=evaluate_one(snap,t,scope[k],obs,sales[k],now)
   q=extend(c,v,snap,rid,k,stamp(t),now,latest,q,events);status[q['status']]+=1
   n+=c.execute('insert or ignore into monitor_recommendation_outcomes values(?,?,?,?)',(sid,m.digest(q),now.isoformat(),m.canonical(q))).rowcount
 c.commit()
 return dict(new_outcome_versions=n,snapshots=sum(status.values()),statuses=dict(status))
def records(c):
 return c.execute("""select s.snapshot_id,s.dwelling_key,s.captured_at,s.payload,o.payload from monitor_recommendation_snapshots s
 left join monitor_recommendation_outcomes o on o.rowid=(select rowid from monitor_recommendation_outcomes where snapshot_id=s.snapshot_id order by checked_at desc,rowid desc limit 1) order by s.captured_at,s.snapshot_id""")
def performance(c):
 # Earliest snapshot per dwelling, avoids repeat-recommendation outcome weighting.
 counts=collections.Counter();cohorts=collections.defaultdict(list);registered_cohorts=collections.defaultdict(list);seen=set()
 for sid,k,t,p,o in records(c):
  if k in seen:continue
  seen.add(k);p=json.loads(p);o=json.loads(o) if o else {}
  group='top_20_per_type' if p['group'] in ('House','Townhouse') and type(p['rank']) is int and p['rank']<=20 else 'other_ranked' if p['group'] in ('House','Townhouse') else 'not_ranked'
  counts[group]+=1
  v=p['valuation'];r=o.get('reported_sale')
  if v.get('status')!='MATCHED_DWELLING_RESEARCH_RANGE' or not r or not r.get('price'):continue
  actual=r['price'];pred=v['median_aud'];delta=pred-actual
  rec=dict(snapshot_id=sid,actual=actual,reference=pred,error_aud=delta,error_pct=100*delta/actual,inside=v['p25_aud']<=actual<=v['p75_aud']);cohorts[group].append(rec)
  if o.get('registered_sale'):registered_cohorts[group].append(rec)
 def metrics(a):return dict(n=len(a),mean_absolute_error_aud=round(statistics.mean(abs(r['error_aud']) for r in a),2) if a else None,mean_absolute_percentage_error=round(statistics.mean(abs(r['error_pct']) for r in a),2) if a else None,mean_signed_error_pct=round(statistics.mean(r['error_pct'] for r in a),2) if a else None,within_observed_quartiles=round(sum(r['inside'] for r in a)/len(a),4) if a else None)
 out={g:dict(cohort=n,reported_price_metrics=metrics(cohorts[g]),registered_price_metrics=metrics(registered_cohorts[g])) for g,n in counts.items()}
 return dict(cohorts=out,unique_dwellings=len(seen),scope='Exploratory reference-range errors against future exact-campaign reported prices, not a validated AVM. No family suitability inference, no automatic changes. Registered-sale validation and representative inspection feedback separately required.',selling_duration_accuracy=None,ranking_calibration_status='NOT_VALIDATED')
def read_query(address=None,limit=10):
 if type(limit) is not int or not 1<=limit<=50:raise ValueError('limit 1–50')
 with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as c:
  if address is None:return performance(c)
  k=address_key(address);out=[]
  for sid,key,t,p,o in records(c):
   if key==k:out.append(dict(snapshot_id=sid,captured_at=t,snapshot=json.loads(p),outcome=json.loads(o) if o else None))
  return dict(address=address,total=len(out),records=out[-limit:])
def main():
 p=argparse.ArgumentParser();p.add_argument('action',choices=['capture','update','performance']);a=p.parse_args()
 if a.action=='performance':
  q=read_query()
 else:
  with closing(sqlite3.connect(DB,timeout=30)) as c:q=capture(c) if a.action=='capture' else update(c)
 m.atomic(ROOT/'reports'/('recommendation_'+a.action+'_current.json'),q)
 print(json.dumps(q,indent=2))
if __name__=='__main__':main()
