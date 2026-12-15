#!/usr/bin/env python3
"""Auditable seven-source property assessment for first-home buyer.

Reads manually verified, public, source-linked evidence.
Census values are 2021; 2025 recorded crime ranks are suburb-level; site AVMs
are estimates and HtAG's inventory is a suburb-level market indicator. No numerical
scoring of people, social housing, ethnicity or socio-economic profiles.
"""
import datetime,html,json,pathlib,statistics
from zoneinfo import ZoneInfo
from property_feed import norm,money,E,link
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
REPORT=ROOT/"reports"/"cross_source_assessment.html"
SNAPSHOT=DATA/"cross_source_evidence_20261117.json"
def snapshot():
 obj=json.loads(SNAPSHOT.read_text(encoding="utf8"))
 assert len(obj["sources"])==7,"All seven sources must be explicitly accounted for"
 assert all("source" in stat for p in obj["properties"] for stat in p["provider_statuses"])
 return obj
def determine(p):
 statuses=[s["status"] for s in p["provider_statuses"]]
 if sum(status=="OFF_MARKET" for status in statuses)>=2:
  return "HOLD — TWO PROVIDERS SAY OFF MARKET"
 if any("AUCTION" in s for s in statuses):
  return "HOLD — AUCTION TERMS CONFLICT"
 if any("AUCTION" in w.upper() for w in p["warnings"]):
  return "HOLD — AUCTION GUIDE IS NOT PRICE CAP"
 if p.get("guide_conflict",False):
  return "HOLD — INCONSISTENT ADVERTISED PRICE GUIDES"
 if p.get("guide_high",999999999)>950000:return "HOLD — HOUSE OVER $950K TARGET"
 if not (p["beds"]>=3 and p["baths"]>=2):return "REJECT — MISSING LEGAL 3BED/2BATH"
 if sum(s=="FOR_SALE" for s in statuses)>=2:return "INVESTIGATE — MULTIPLE SOURCES SAY FOR SALE; STILL UNVERIFIED"
 return "HOLD — CURRENT LISTING STATUS NOT CORROBORATED"
def values(p):
 avms=[x for x in p["estimates"] if isinstance(x.get("mid"),(float,int))]
 if not avms:return {"midpoint_mean":None,"guide_mid":(p["guide_low"]+p["guide_high"])/2,"guide_vs_avm_mean_pct":None,"provider_midpoint_disagreement_pct":None}
 mid=statistics.mean(x["mid"] for x in avms)
 guide=(p["guide_low"]+p["guide_high"])/2
 spread=max(x["mid"] for x in avms)-min(x["mid"] for x in avms)
 return {"midpoint_mean":round(mid),"guide_mid":round(guide),
         "guide_vs_avm_mean_pct":round((guide/mid-1)*100,1),
         "provider_midpoint_disagreement_pct":round(spread/mid*100,1)}
def compile():
 obj=snapshot()
 sales_file=DATA/"valuer_general_sales_20261117.json"
 sale_data=json.loads(sales_file.read_text()) if sales_file.exists() else {"subject_comparisons":[]}
 sale_index={q["subject"]["address"].casefold():q for q in sale_data.get("subject_comparisons",[])}
 parcels_file=DATA/"nsw_official_parcels_current.json"
 parcel_data=json.loads(parcels_file.read_text()) if parcels_file.exists() else {"properties":[]}
 parcel_index={p["address"].casefold():p for p in parcel_data.get("properties",[])}
 result=[]
 for prop in obj["properties"]:
  town=obj["suburbs"].get(prop["suburb"],{})
  parcel=parcel_index.get(prop["address"].casefold())
  actual_sale_evidence=sale_index.get(prop["address"].casefold())
  decision=determine(prop)
  if parcel and parcel.get("verification")=="ADDRESS_MISSING_OR_AMBIGUOUS" and decision.startswith("INVESTIGATE"):
   decision="HOLD — OFFICIAL NSW ADDRESS DOES NOT MATCH; CONFIRM LEGAL STREET NUMBER/SUBDIVISION"
  result.append({"address":prop["address"],"suburb":prop["suburb"],
     "decision":decision,"nsw_official_parcel":parcel,
     "nsw_vg_derived_completed_sale_evidence":actual_sale_evidence,
     "value_check":values(prop),
     "guide":{"low":prop["guide_low"],"high":prop["guide_high"]},
     "provider_statuses":prop["provider_statuses"],"estimates":prop["estimates"],
     "sold_comps":prop["comps"],"last_sale":prop.get("last_sale"),
     "land_m2":prop.get("land_m2"),
     "lot_plan_from_profile":prop.get("lot_plan",""),
     "data_sources":{k:town.get(k) for k in ("red","htag","abs")},
     "actions":prop["warnings"],
     "commute_am_pm_both_under_90min_verified":False,
     "title_officially_verified":False,
     "council_risk_certificate_verified":False,
     "complete_recurring_costs_verified":False})
 age=(datetime.datetime.now(ZoneInfo("Australia/Sydney")).date()-datetime.date.fromisoformat(obj["collected_on"])).days
 meta={"generated":datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds"),
       "research_date":obj["collected_on"],"evidence_age_days":age,"evidence_stale":age>14,"source_providers":len(obj["sources"]),
       "properties_assessed":len(result),
       "census_reference_year":2021,"crime_reference_year":2025,
       "all_legal_and_commute_certified":False,
       "coverage_note":"Source-specific dated public evidence, not seven fully automated licensed APIs"}
 compiled={"meta":meta,"providers":obj["sources"],"properties":result,
           "atlas_note":obj["atlas_note"],"evidence_flags":obj["evidence_flags"]}
 (DATA/"cross_source_assessment_current.json").write_text(json.dumps(compiled,indent=2)+"\n",encoding="utf8")
 return compiled
def show_pct(n):
 return "Not available" if n is None else ("%+.1f%%"%n)
def html_report(doc):
 lines=["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>",
 "<title>Cross-source evidence assessment — NSW house search</title>",
 "<style>body{font:14px/1.5 system-ui,sans-serif;background:#f6f8fa;color:#23313e;max-width:1400px;margin:20px auto;padding:0 18px}section{border:1px solid #e3e6eb;background:white;padding:18px;margin:15px 0;border-radius:10px}table{border-collapse:collapse;width:100%;font-size:13px}td,th{text-align:left;vertical-align:top;border-bottom:1px solid #eceef2;padding:8px}h1{font-size:23px}h2{font-size:18px}h3{font-size:15px}.warn{border-left:3px solid #b68b27;padding:8px;background:#fff8ed}.muted{font-size:12px;color:#626f7f}.links{font-size:12px}a{color:#245bb2}.pill{display:inline-block;background:#ebf0f5;border-radius:8px;padding:9px;margin:3px}ul{margin-top:5px}</style></head><body>"]
 lines.append("<h1>Seven-site evidence integration: detached houses ≤$950,000</h1>")
 lines.append("<p>Source research dated "+E(doc["meta"]["research_date"])+"; report regenerated "+E(doc["meta"]["generated"])+". Public pages were individually reviewed; NOT an automated bulk website feed. Check legal 3 bed/2 bath, current availability, title, costs, schools/flood and two ≤90-minute weekday peak trips to Parramatta.</p>")
 if doc["meta"]["evidence_stale"]:
  lines.append("<p class='warn'><strong>STALE EVIDENCE:</strong> Page checks are "+str(doc["meta"]["evidence_age_days"])+" days old. Verify with agents and original sources before using property statuses or price guides.</p>")
 lines.append("<p class='warn'><strong>Critical:</strong> PropertyValue/Cotality, Property.com.au/PropTrack and Domain give model estimates; they are not sale prices. HtAG inventory is for the suburb; RedSuburbs is 2025 suburb-wide reported crime. Neither neighbourhood demographics nor social-housing percentages should be used to infer an individual's behaviour. Direct .id Atlas values were inaccessible; ABS 2021 provides verified tenure information.</p>")
 lines.append("<section><h2>What each of the seven services contributed</h2><table><tr><th>Source</th><th>Actual integration status</th><th>Used for</th><th>Important limitation</th></tr>")
 for x in doc["providers"]:
  lines.append("<tr><td>"+link(x["url"],x["name"])+"</td><td>"+E(x["status"])+"</td><td>"+E(x["role"])+"</td><td>"+E(x["scope"])+"</td></tr>")
 lines.append("</table></section>")
 lines.append("<section><h2>Property-by-property findings</h2><table><tr><th>Property / NSW parcel</th><th>Guide</th><th>Cross-source assessment</th><th>AVM comparisons</th><th>Suburb: market + crime</th><th>Major blockers</th></tr>")
 for x in doc["properties"]:
  htag=x["data_sources"]["htag"] or {}
  red=x["data_sources"]["red"] or {}
  v=x["value_check"]
  estimate="<ul>"+ "".join("<li>"+link(y["source"],y["provider"])+": "+(money(y["mid"])+" midpoint" if y.get("mid") else "range only")+" "+money(y.get("low"))+"–"+money(y.get("high"))+" ("+E(y.get("as_of",""))+")</li>" for y in x["estimates"])+"</ul>"
  if not x["estimates"]:estimate="No independently accessed value model."
  comparable="".join("<li>"+link(y["source"],y["address"])+": SOLD "+money(y["amount"])+" ("+E(y["sold"])+") — not directly comparable without land/condition adjustment</li>" for y in x["sold_comps"])
  if comparable:estimate+="<details><summary>Sold comparables</summary><ul>"+comparable+"</ul></details>"
  age="Estimate average: "+money(v.get("midpoint_mean"))+", advertised guide midpoint deviation: "+show_pct(v.get("guide_vs_avm_mean_pct"))+" (indicative only)."
  htagstr=link(htag.get("source",""),"HtAG") +": 3BR "+money(htag.get("three_bed_house_typical_aud"))+"; inventory "+(str(htag.get("inventory_months"))+" months" if htag.get("inventory_months") is not None else "not found")
  redstr=link(red.get("source",""),"RedSuburbs") +": rank "+E(red.get("rank","Unknown"))+"/100 (higher is more reported crime, NOT a property safety verdict)"
  parcel=x.get("nsw_official_parcel") or {}
  lots=parcel.get("cadastre_parcels") or []
  official=("NSW Government: "+", ".join(E(y.get("lotidstring"))+" ("+E(y.get("planlotarea") if y.get("planlotarea") is not None else "area unavailable")+" m² recorded)" for y in lots)) if lots else "NSW government address/lot match not established"
  lines.append("<tr><td><strong>"+E(x["address"])+"</strong><div class='muted'>"+E(x["lot_plan_from_profile"])+" · Advertised land "+E(x["land_m2"] or "?")+"m²</div><p><strong>"+official+"</strong></p><div class='muted'>"+E(parcel.get("verification","NO OFFICIAL PARCEL CHECK"))+"</div></td><td>"+money(x["guide"]["low"])+"–"+money(x["guide"]["high"])+"</td><td><strong>"+E(x["decision"])+"</strong><p class='muted'>"+", ".join(link(z["source"],z["provider"]+": "+z["status"]) for z in x["provider_statuses"])+"</p></td><td>"+estimate+"<p class='muted'>"+E(age)+"</p></td><td>"+htagstr+"<p>"+redstr+"</p></td><td><ul>"+"".join("<li>"+E(a)+"</li>" for a in x["actions"])+"</ul></td></tr>")
 lines.append("</table></section>")
 lines.append("<section><h2>NEW: completed-sale evidence from NSW Valuer General records</h2><p>Actual contract/settlement prices from NSW Valuer General PSI, downloaded as an independently cleaned public archive from nswpropertysalesdata.com. No automatic bed/bath validation in these government sales rows. Legal non-strata plan markers filtered, but a deposited-plan lot does NOT by itself prove detached Torrens title. Price data are reproduced only as small personal research summaries, not a raw licensed dataset.</p><table><tr><th>Subject</th><th>Selected most similar parcel sales</th><th>Notes</th></tr>")
 for x in doc["properties"]:
  source=x.get("nsw_vg_derived_completed_sale_evidence") or {}
  comps=source.get("recent_similar_parcel_sales") or []
  snippets=[]
  for c in comps[:3]:
   snippets.append(E(c["property_address"])+": <b>"+money(c["price"])+"</b> · "+E(c["settlement_date"])+" · "+E(c["area_m2"])+"m²")
  lines.append("<tr><td>"+E(x["address"])+"</td><td>"+"<p>".join(snippets or ["NO MATCHING SALES RECORDS"])+"</td><td>Land-size and sale-date proximity only; bedrooms, physical condition and commute unverified. "+link("valuer_general_comparables.html","Open comprehensive recent sales")+"</td></tr>")
 lines.append("</table><p><strong>16 Tyler Street:</strong> <a href='tyler_independent_valuation_research.html'>open independent detailed comparable-sales report</a>. Next door 18 Tyler Street settled $950k July 2026 on 129.3m² and is advertised 4-bedroom, 2-bathroom; 25 and 37 Carcoola Way were 3-bedroom, 2-bathroom homes that each sold for $900k in 2025 on 174m². The full Cotality/Police Bank PDF is separate and NOT obtained.</p></section>")
 lines.append("<section><h2>Historical tenure: ABS directly, not crime proxies</h2><table><tr><th>Suburb</th><th>2021 households mortgage</th><th>Owned outright</th><th>Rented</th><th>Source</th></tr>")
 shown=set()
 for x in doc["properties"]:
  sub=x["suburb"]
  if sub in shown:continue
  shown.add(sub)
  absdata=x["data_sources"]["abs"] or {}
  lines.append("<tr><td>"+E(sub)+"</td><td>"+E(str(absdata.get("owned_mortgage_pct","Not fetched"))+("%" if absdata.get("owned_mortgage_pct") is not None else ""))+"</td><td>"+E(str(absdata.get("owned_out_right_pct","Not fetched"))+("%" if absdata.get("owned_out_right_pct") is not None else ""))+"</td><td>"+E(str(absdata.get("rented_pct","Not fetched"))+("%" if absdata.get("rented_pct") is not None else ""))+"</td><td>"+link(absdata.get("source",""),"ABS QuickStats 2021")+"</td></tr>")
 lines.append("</table><p class='muted'>2021 Census household tenure is historical; percentages may not sum to 100%. Social-housing category subcounts are distinct from all renters, and are NOT evidence of the safety of a street.</p></section>")
 lines.append("<section><h2>Official government data and the bank report</h2><p>The NSW Spatial Services government ArcGIS address/parcel lookup was queried independently; it is not a registered title search and does not prove absence of estate or strata fees. The official Valuer General sales downloads, planning viewer, SES flood library, RFS bushfire map, NSW LRS title service, TfNSW Trip Planner and School Finder are linked in the "+link("additional_research_sources.html","additional research-source dashboard")+".</p><p><strong>Police Bank / PropertyValue Cotality full PDF: NOT downloaded.</strong> "+link("https://www.propertyvalue.com.au/policebank","Open Police Bank free report")+" requires personal contact details and possibly marketing consent, which have not been supplied by the owner. The earlier property estimates are public previews, not bank reports.</p></section>")
 lines.append("<section><h2>Next verification gates</h2><p><strong>Do not offer on these figures alone.</strong> Current sale status directly confirmed by agent; legally recorded title and community levy; actual AM and PM school-run peak travel ≤90 min; local catchment and NSW official school finder; flood/ground-movement council certificates; insurance/building/pest checks; two or three CLOSE sold comparable homes adjusted for block size, building area, condition, parking and date. Strata/council/water/insurance costs remain unknown for these houses.</p></section>")
 lines.append("<p class='muted'>Evidence: <code>data/cross_source_evidence_20261117.json</code> and <code>data/cross_source_assessment_current.json</code>. The automated weekly refresh re-renders this snapshot, not paid/restricted provider datasets.</p></body></html>")
 REPORT.write_text("\n".join(lines),encoding="utf8")
 print("CROSS_SOURCE_REPORT",REPORT,"properties",len(doc["properties"]))
def main():
 doc=compile()
 html_report(doc)
if __name__=="__main__":main()
