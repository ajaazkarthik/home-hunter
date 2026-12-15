#!/usr/bin/env python3
"""Owner-guided local refresh. No unattended scheduling or paid API."""
import datetime, pathlib, subprocess, sys, fcntl, json, os, time, argparse
from zoneinfo import ZoneInfo
root=pathlib.Path(__file__).resolve().parent
parser=argparse.ArgumentParser(description="Owner-guided property refresh. Read MASTER_PROPERTY_RESEARCH.md first.")
parser.add_argument("--plan",action="store_true",help="List all local stages and guided source plan; no network or report changes")
args=parser.parse_args()
tasks=[["rea_saved_brave_native.py"],["alert_drop_import.py"],["rea_sold_vs_asking.py"],["builder_refresh.py"],["discover_suburbs.py","--refresh"],["hunter.py","market"],["hunter.py","crime"],["schools.py"],["legacy_listing_import.py"],["alternative_listing_discovery.py"],["property_feed.py"],["nsw_official_parcels.py"],["nsw_official_parcels.py","--new-prospects"],["property_feed.py"],["valuer_sales.py","--refresh"],["valuer_sales_report.py"],["source_assessment.py"],["additional_sources.py"],["commute_official.py"],["property_clearance.py"],["hunter.py","report"],["hazard_rail.py"],["free_spatial_sources.py"],["bowerbird_import.py"],["buyer_dashboard.py"],["openlandfabric_refresh.py"],["refresh_candidate_enrichment.py"],["integrate_five_sources.py"],["buyer_dashboard.py"],["pipeline_health.py"],["guided_source_plan.py"]]
if args.plan:
 print(json.dumps({"mode":"owner-guided","stages":tasks},indent=2))
 subprocess.run([sys.executable,"guided_source_plan.py","--show"],cwd=root,check=True)
 sys.exit(0)
date=datetime.datetime.now(ZoneInfo("Australia/Sydney")).date()
if date>datetime.date(2027,5,16):
 print("Original monitoring period ended; explicit owner review required before extending")
 sys.exit(1)
lock=(root/"data"/".weekly_refresh.lock").open("a")
try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
except BlockingIOError:raise SystemExit("Property refresh already active; no concurrent run")
started=datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat()
failed=[];receipts=[]
for step in tasks:
 print("STEP",str(date),*step,flush=True)
 start=time.monotonic();status="OK"
 try:
  res=subprocess.run([str(root/".venv_spatial/bin/python") if step[0] in ("free_spatial_sources.py","refresh_candidate_enrichment.py") else sys.executable,*step],cwd=root,timeout=(420 if step[0] in ("commute_official.py","hazard_rail.py") else 160),check=False)
  if res.returncode:
   status="EXIT "+str(res.returncode);failed.append(" ".join(step)+" "+status)
 except Exception as ex:status="FAILED "+type(ex).__name__;failed.append(" ".join(step)+" "+status)
 receipts.append({"step":step,"status":status,"seconds":round(time.monotonic()-start,2)})
 p=root/"data"/"pipeline_run_current.json";t=p.with_suffix(".tmp");t.write_text(json.dumps({"started":started,"steps":receipts,"completed":len(receipts)==len(tasks),"failures":failed},indent=2));os.replace(t,p)
if failed:
 print("PARTIAL FAILURE:",*failed,sep="\n",file=sys.stderr)
 sys.exit(1)
print("VERIFIED local stages completed; consult guided source queue before claiming full refresh:",str(date))
