"""Canonical guided recommendation entry point. Requires a *new* genuine guided discovery receipt.
The connected Gmail and public listing review are external to the Mac; never fabricate them.
"""
import argparse,datetime,json,pathlib,subprocess,sys,hashlib,fcntl
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';TZ=ZoneInfo('Australia/Sydney')
STAGES=[('alert_drop_import.py',),('alternative_listing_discovery.py',),('property_feed.py',),('search_coverage_audit.py',),('nearby_fresh_leads.py',),('buyer_dashboard.py',),('bowerbird_import.py',),('openlandfabric_refresh.py',),('refresh_candidate_enrichment.py',),('ingest_targeted_evidence.py',),('integrate_five_sources.py',),('buyer_dashboard.py',),('pipeline_health.py',),('guided_source_plan.py',)]
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('--plan',action='store_true');p.add_argument('--discovery-receipt',type=pathlib.Path);a=p.parse_args()
 if a.plan:
  print(json.dumps({'stages':STAGES,'before':'Fresh connected Gmail discovery, dated listing review and relevant guided provider checks; preserve failures and dates.','after':'Build actual receipt and invoke value_rank_gate.py. Inspect source health and disclose partial coverage.'},indent=2));return
 if not a.discovery_receipt:raise SystemExit('BLOCKED: new genuine discovery receipt required')
 data=json.loads(a.discovery_receipt.read_text());now=datetime.datetime.now(TZ)
 if not data.get('gmail_checked') or not data.get('listing_review_completed'):raise SystemExit('BLOCKED: discovery not completed')
 checked=datetime.datetime.fromisoformat(data['checked_on'])
 if checked.tzinfo is None or checked.date()!=now.date() or not 0<=(now-checked).total_seconds()<7200:raise SystemExit('BLOCKED: discovery receipt stale')
 lock=(D/'.weekly_refresh.lock').open('a')
 try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:raise SystemExit('BLOCKED: refresh already active')
 receipt=D/'recommendation_refresh_receipt.json'
 prior=json.loads(receipt.read_text()) if receipt.exists() else {}
 if prior.get('discovery_sha256')==sha(a.discovery_receipt):raise SystemExit('BLOCKED: discovery receipt already consumed')
 completed=[]
 for step in STAGES:
  exe=ROOT/'.venv_spatial/bin/python' if step[0]=='refresh_candidate_enrichment.py' else sys.executable
  subprocess.run([str(exe),*step],cwd=ROOT,check=True,timeout=180);completed.append(step[0])
 result={**data,'discovery_checked_on':data['checked_on'],'checked_on':datetime.datetime.now(TZ).isoformat(),'discovery_sha256':sha(a.discovery_receipt),'completed_stages':completed,'scope':'Targeted recommendation refresh, dated cache reuse; not complete-market data or full live refresh of every provider','dashboard_sha256':sha(ROOT/'reports/buyer_summary.csv'),'feed_sha256':sha(D/'property_first_candidates.json')}
 tmp=receipt.with_suffix('.tmp');tmp.write_text(json.dumps(result,indent=2)+'\n');tmp.replace(receipt)
 subprocess.run([sys.executable,'value_rank_gate.py'],cwd=ROOT,check=True)
if __name__=='__main__':main()
