#!/usr/bin/env python3
"""Audit-friendly recurring strata/council/water updates; never assumes omitted fees=0."""
import argparse,csv,datetime,json,pathlib,urllib.parse
from property_policy import amount, annual_outgoings, family_fit_status
P=pathlib.Path(__file__).resolve().parent
FILE=P/"data"/"watchlist.csv"
LOG=P/"data"/"outgoings_evidence.csv"
FIELDS=("strata_levy_quarterly","council_rates_quarterly","water_rates_quarterly",
        "insurance_annual","maintenance_annual")
def main():
 parser=argparse.ArgumentParser(description="Record published fees ONLY with provenance")
 parser.add_argument("--address",required=True,help="Exact address in watchlist.csv")
 parser.add_argument("--source",required=True,help="URL of agent/council/strata evidence")
 parser.add_argument("--observed-on",required=True,help="YYYY-MM-DD evidence date")
 for key in FIELDS:parser.add_argument("--"+key.replace("_","-"),dest=key)
 args=parser.parse_args()
 try:datetime.date.fromisoformat(args.observed_on)
 except ValueError:parser.error("Invalid ISO date")
 url=urllib.parse.urlparse(args.source)
 if url.scheme!="https" or not url.netloc:parser.error("Evidence source must use https")
 provided={key:getattr(args,key) for key in FIELDS if getattr(args,key) is not None}
 if not provided:parser.error("At least one fee is required")
 if any(amount(v) is None for v in provided.values()):parser.error("Fee must be nonnegative number")
 with FILE.open(newline="",encoding="utf8") as f:
  reader=csv.DictReader(f)
  fields=reader.fieldnames
  rows=list(reader)
  if not fields or any(k not in fields for k in [*FIELDS,"fee_source","fee_observed_at"]):
   parser.error("Watchlist missing schema; no changes")
 match=[r for r in rows if r["address"].strip().casefold()==args.address.strip().casefold()]
 if len(match)!=1:parser.error("Address must match exactly one existing property")
 row=match[0]
 prior={key:row.get(key,"") for key in provided}
 prior_source=row.get("fee_source","")
 prior_date=row.get("fee_observed_at","")
 for key,value in provided.items():row[key]=str(amount(value))
 row["fee_source"]=args.source
 row["fee_observed_at"]=args.observed_on
 # Save full CSV using atomic replace
 temp=FILE.with_suffix(".csv.tmp")
 with temp.open("w",newline="",encoding="utf8") as f:
  writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
 temp.replace(FILE)
 new_log=not LOG.exists()
 with LOG.open("a",newline="",encoding="utf8") as f:
  fields_log=["changed_at","address","source","source_observed_on","field","old_value","new_value","prior_source","prior_date"]
  writer=csv.DictWriter(f,fieldnames=fields_log)
  if new_log:writer.writeheader()
  for key,new in provided.items():
   writer.writerow({"changed_at":datetime.datetime.now(datetime.timezone.utc).isoformat(),
     "address":args.address,"source":args.source,"source_observed_on":args.observed_on,
     "field":key,"old_value":prior[key],"new_value":new,
     "prior_source":prior_source,"prior_date":prior_date})
 print(json.dumps({"address":args.address,"annual_cost_summary":annual_outgoings(row),
  "screening":family_fit_status(row),"source":args.source,"recorded":args.observed_on},indent=2))
if __name__=="__main__":main()
