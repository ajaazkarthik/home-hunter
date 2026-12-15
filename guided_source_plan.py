"""Always show all registered sources and guided work. No network, no credentials.
Outputs a reproducible queue based on actual source evidence and current shortlist.
"""
import argparse,csv,datetime,json,pathlib
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data'
def load(p,default):
 try:return json.loads(p.read_text())
 except FileNotFoundError:return default
def main():
 p=argparse.ArgumentParser();p.add_argument('--show',action='store_true');args=p.parse_args()
 registry=load(ROOT/'source_registry.json',[]);health=load(D/'pipeline_health_current.json',{})
 states={r['id']:r for r in health.get('sources',[])}
 actual=[r for r in csv.DictReader((ROOT/'reports/buyer_summary.csv').open()) if 'shortlist' in r['tier'].lower()]
 ids={r['id'] for r in registry}
 local={'builder','parcel','transit','rail_hazard','vg','crime','schools','market','locality','free_spatial','openlandfabric'}
 guided={
 'rea_alerts':'BEFORE local refresh: connected Gmail first-party messages since last import, overlap 7 days; save authorized drop; no unattended Gmail.',
 'bowerbird':'Before local refresh: if export older than 30 days or absent, node bowerbird_export.mjs; local import always runs.',
 'propertylookup':'After new leads: node public_property_review.mjs propertylookup "exact address"; avoid repeating recent failures without new evidence.',
 'buildingtrace':'After new attached leads: node public_property_review.mjs buildingtrace "exact address"; scheme corroboration only.',
 'proplo':'After new shortlisted leads with valuation gaps: python3 hunter.py supplement proplo "street" "suburb" "postcode". Single exact address, guarded LightPanda, saves dated supplementary result. Native adapter retained for existing guided workflow, no blind retry.',
 'nsw_strata':'After Open Land Fabric: node guided_strata_order_review.mjs strata "exact address" "SP12345"; validate registered address.',
 'building_orders':'After scheme match: node guided_strata_order_review.mjs orders "exact address" "SP12345 or street keyword"; review all returned pages and aliases.',
 'knest':'Use existing signed-in Personal Brave for guided exact-address full free report; no paid reports. Public LightPanda preview technically tested, not unattended-qualified.',
 'instant_reports':'Blocked form; do not repeat without new evidence.',
 'domain':'Blocked licensed API. No direct portal automation.',
 'nsw_certificate_open_data':'Dedicated building-age investigation paused by owner; reuse existing cached evidence only. No external age lookup or mandatory age audit.',
 'additional_free_sources':'Read free_source_review.json; check each pending source, never count untested as integrated.'}
 records=[]
 for r in registry:
  k=r['id'];h=states.get(k,{})
  mode='LOCAL_STAGE' if k in local else 'GUIDED' if k in guided else 'DATED_EVIDENCE_REVIEW'
  instruction=guided.get(k,'Local refresh stage; check receipt and evidence date.' if k in local else 'Keep dated evidence separate; review if stale or missing; no claim of live API.')
  records.append({'id':k,'name':r['name'],'mode':mode,'status':h.get('status','NOT CHECKED'),'evidence_date':h.get('coverage_date'),'action':instruction})
 if not (local|set(guided))<=ids:raise ValueError('Required source missing from registry')
 supplementary=load(ROOT/'free_provider_catalog.json',[])
 result={'supplementary_sources':supplementary,'purpose':'Personal first-home purchase only','generated':datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(),'registry_count':len(records),'sources':records,'shortlist':[{'address':r['address'],'type':r['dwelling_type']} for r in actual],'building_age_queue':'data/building_age_agent_queue_current.json','completion_rule':'Fresh local run receipts + guided actions completed or individually documented unavailable/stale, excluding paused dedicated age research. Never infer complete market coverage.'}
 if not args.show:
  f=D/'guided_source_plan_current.json';t=f.with_suffix('.tmp');t.write_text(json.dumps(result,indent=2)+'\n');t.replace(f)
 print('SOURCE PLAN:',len(records),'registered; shortlist',len(actual))
 for r in records:print(r['mode'],r['id'],r['status'],'|',r['action'])
 for r in supplementary:print('SUPPLEMENTARY',r['id'],r['status'],'|',r['action'])
if __name__=='__main__':main()
