"""Read-only evidence coverage and calibration readiness; never changes ranking."""
import json,sqlite3,collections
from pathlib import Path
import recommendation_outcome_agent as o
ROOT=Path(__file__).resolve().parent
def main():
 with sqlite3.connect(o.DB.resolve().as_uri()+'?mode=ro',uri=True) as c:
  state=dict(c.execute('select name,value from monitor_state'));run=state['current_search_run'];rid=state['inventory_review_id']
  rows=[(k,json.loads(a)) for k,a in c.execute("select dwelling_key,assessment from monitor_home_decisions where review_id=? and version='family-v2'",(rid,))]
  ranked=[(k,a) for k,a in rows if a['group'] in ('House','Townhouse') and type(a.get('scorerank')) is int]
  coverage=collections.defaultdict(collections.Counter);fields={}
  keys={k for k,a in ranked}
  for k,f,s in c.execute('select dwelling_key,field,status from monitor_active_field_coverage where run_at=?',(run,)):
   if k in keys:coverage[f][s]+=1;fields[k,f]=s
  gaps=[];neutral=0;violations=[];cohorts=collections.Counter()
  for k,a in ranked:
   for name,f in a.get('overlay_ranking',{}).get('fields',{}).items():
    if f.get('evidence')=='unavailable_neutral':
     neutral+=1
     if f.get('points')!=0:violations.append([k,name,f.get('points')])
   v=a.get('value_cost_context',{}).get('valuation',{})
   cohorts[(a['group'],v.get('status','UNAVAILABLE'))]+=1
   fees={f:fields.get((k,f),'NOT_CHECKED') for f in ('council_rates','water_rates','strata')}
   gaps.append(dict(address=a['a'],rank=a['scorerank'],kind=a['group'],fee_evidence=fees,required_documents=['current council rates notice','current water rates notice','insurance quote']+(['strata levy notice','strata records including special levies and capital works'] if a['group']=='Townhouse' else []),scope='Reported fees are not verified actual bills; no contact or document acquisition implied.'))
  result=dict(review=rid,inventory_run=run,ranked=len(ranked),coverage={f:dict(s) for f,s in sorted(coverage.items())},neutral_overlay_fields=neutral,neutral_overlay_violations=violations,valuation_cohorts=[dict(kind=k,status=s,n=n) for (k,s),n in cohorts.items()],outcome_performance=o.performance(c),ranking_calibration_status='NOT_VALIDATED',scope='Coverage and neutral missingness audit, not predictive backtest. No weight optimization or changes.',ownership_document_queue=gaps)
 (ROOT/'reports/phase2_readiness_audit.json').write_text(json.dumps(result,indent=2))
 print(json.dumps({k:v for k,v in result.items() if k not in ('coverage','ownership_document_queue')},indent=2))
 print('selected coverage',json.dumps({k:v for k,v in result['coverage'].items() if k in ('floor','council_rates','water_rates','strata','extra_traffic_volume','extra_lot_slope','extra_rear_orientation','extra_solar_geometry','extra_digital_connectivity')}))
if __name__=='__main__':main()
