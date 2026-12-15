#!/usr/bin/env python3
"""Fail-closed due-diligence matrix for shortlisted NSW family houses."""
import datetime,html,json,pathlib
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
REPORT=ROOT/"reports/prepurchase_clearance.html"
OUT=DATA/"prepurchase_clearance_current.json"
BASE={
 "title":"https://online.nswlrs.com.au/",
 "10.7":"https://www.service.nsw.gov.au/transaction/apply-online-for-a-planning-certificate",
 "planning":"https://www.planningportal.nsw.gov.au/spatialviewer/",
 "flood":"https://flooddata.ses.nsw.gov.au/",
 "bushfire":"https://www.rfs.nsw.gov.au/plan-and-prepare/building-on-bush-fire-prone-land/bush-fire-prone-land",
 "school":"https://schoolfinder.education.nsw.gov.au/school-finder",
 "transport":"https://transportnsw.info/trip",
 "transport_api":"https://opendata.transport.nsw.gov.au/dataset/trip-planner-apis"
}
COUNCIL={
 "Jordan Springs":"Penrith","St Clair":"Penrith","Cranebrook":"Penrith",
 "Whalan":"Blacktown","Woodcroft":"Blacktown","Doonside":"Blacktown",
 "Blacktown":"Blacktown","Bardia":"Campbelltown","St Helens Park":"Campbelltown"
}
PENRITH={
 "planning":"https://penrithcity.nsw.gov.au/building-development/planning-zoning/planning-certificates",
 "flood":"https://penrithcity.nsw.gov.au/services/other-services/floodplain-management",
 "fees":{"basic_10_7_aud":71,"full_10_7_aud":178}
}
def read(f):
 p=DATA/f
 return json.loads(p.read_text()) if p.exists() else {}
def key(s):return "".join(c for c in str(s).casefold() if c.isalnum())
def E(v):return html.escape(str(v),quote=True)
def a(u,label):
 return "<a href='"+E(u)+"' target='_blank' rel='noopener noreferrer'>"+E(label)+"</a>"
def planned_transit_screen(j):
 def best(direction):
  values=[x['planned_minutes'] for x in j.get(direction,[]) if isinstance(x.get('planned_minutes'),(int,float)) and 0<x['planned_minutes']<500]
  return min(values,default=None)
 am,pm=best('am'),best('pm')
 return {'am_minutes':am,'pm_minutes':pm,'status':'INCOMPLETE' if am is None or pm is None else 'WITHIN_90_MIN' if max(am,pm)<=90 else 'OVER_90_MIN'}
def main():
 listing=read("property_first_candidates.json")
 official=read("nsw_official_parcels_current.json")
 trips=read("tfnsw_commute_evidence.json")
 om={key(x["address"]):x for x in official.get("properties",[])}
 tm={key(x["address"]):x for x in trips.get("results",[])}
 all_leads=listing.get("rows",[])
 from builder_refresh import merged_rows
 new=[x for x in merged_rows() if x.get("new_kind","").startswith("New completed") and key(x["address"]) in om]
 focus=[x for x in all_leads if x["feed_screen"].startswith(("HOUSE UNDER $1M","SECOND PREFERENCE","THIRD PREFERENCE"))]
 focus.extend(x for x in all_leads if (x.get("cross_source_review_on") or (x["feed_screen"].startswith("HOLD") and key(x["address"]) in om)) and x not in focus)
 focus.extend(x for x in new if x["address"] not in {r["address"] for r in focus})
 results=[]
 for r in focus:
  addr=r["address"];sub=r.get("suburb") or ""
  g=om.get(key(addr)) or {}
  lots=g.get("cadastre_parcels") or []
  found=(g.get("verification")=="ADDRESS_POINT_MATCHED__CADASTRE_PARCELS_FOUND" and len(lots)==1)
  location={"status":"OFFICIAL_SPATIAL_PARCEL_MATCH_NOT_TITLE" if found else "NO_SINGLE_OFFICIAL_PARCEL_MATCH",
      "lot_dp":lots[0].get("lotidstring") if found else None,
      "area_m2":lots[0].get("planlotarea") if found else None,
      "latitude":g.get("lat"),"longitude":g.get("lon"),"location_scope":"Building address point only" if g.get("verification")=="ADDRESS_POINT_MATCHED_BUILDING_ONLY" else "Exact address point (not title)" if g.get("lat") is not None else "Unverified"}
  j=tm.get(key(addr)) or {}
  council=COUNCIL.get(sub,"UNVERIFIED")
  req={
   "legal_torrens_title_and_easements":"PENDING_LRS_REGISTERED_TITLE_AND_CONVEYANCER_REVIEW",
   "strata_community_levies":"PENDING_TITLES_AND_IF_APPLICABLE_S184_AND_FINANCIALS",
   "planning_section_10_7":"PENDING_SELLERS_CERTIFICATE_IN_CONTRACT",
   "flood_overland_flow":"PENDING_SPECIFIC_COUNCIL_FLOOD_ADVICE_AND_INSURANCE",
   "bushfire_contamination_ground_settlement":"PENDING_COUNCIL_PLANNING_AND_ENGINEER_IF_NEEDED",
   "legal_bedrooms_bathrooms":"PENDING_BUILDING_CERTIFICATE_DA_APPROVALS",
   "school_catchment":"PENDING_OFFICIAL_ADDRESS_LOOKUP",
   "am_pm_door_to_door_commute":"PENDING_OFFICIAL_TRANSIT_OR_REAL_PEAK_TRAFFIC",
   "council_water_insurance_levies":"PENDING_QUOTED_FIGURES",
   "building_pest_and_possession":"PENDING_PROFESSIONAL_REPORT_AND_CONTRACT"}
  if r.get("new_kind"):
   req["occupancy_certificate_and_new_build_warranty"]="PENDING_OCCUPATION_CERTIFICATE_BUILDER_LICENCE_WARRANTY_AND_CONTRACT"
  if sub=="Jordan Springs":
   req["jordan_springs_east_engineered_fill"]="PENDING_EXACT_PRECINCT_ENGINEERING_AND_PENRITH_S10_7_REVIEW"
  entry={
   "address":addr,"suburb":sub,"listing_screen":r["feed_screen"],
   "published_guide_low":r.get("guide_low"),"published_guide_high":r.get("guide_high"),
   "official_spatial":location,"council":council,
   "official_transport_status":j.get("status","NOT_QUERIED"),
   "planned_transit_screen":planned_transit_screen(j),
   "official_transport_am_options":j.get("am",[])[:3],
   "official_transport_pm_options":j.get("pm",[])[:3],
   "parramatta_destination_is_benchmark_not_office":True,
   "council_basic_10_7_fee_aud":71 if council=="Penrith" else None,
   "council_full_10_7_fee_aud":178 if council=="Penrith" else None,
   "planning_certificate_url":PENRITH["planning"] if council=="Penrith" else BASE["10.7"],
   "flood_council_url":PENRITH["flood"] if council=="Penrith" else BASE["flood"],
   "required":req,"all_purchase_gates_verified":False}
  results.append(entry)
 obj={"generated":datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds"),
   "houses_requiring_review":len(results),"official_single_parcel_matches":sum(x["official_spatial"]["status"].startswith("OFFICIAL_") for x in results),
   "legal_title_cleared":0,"flood_cleared":0,"actual_peak_commute_both_directions_cleared":0,
   "planned_transit_within_90_min":sum(x["planned_transit_screen"]["status"]=="WITHIN_90_MIN" for x in results),"planned_transit_over_90_min":sum(x["planned_transit_screen"]["status"]=="OVER_90_MIN" for x in results),"offer_ready":0,"source_of_truth":"NSW Spatial Services cadastre, TfNSW API if user key, council 10.7, registered NSW LRS, certificate reviews",
   "records":results}
 OUT.write_text(json.dumps(obj,indent=2)+"\n")
 print("PREPURCHASE_GATE",len(results),"properties","spatial lots matched",obj["official_single_parcel_matches"],"purchase_ready",0)
 return obj
def render(obj):
 css="body{font:14px/1.5 system-ui,sans-serif;max-width:1300px;margin:18px auto;padding:14px;background:#f5f6f9;color:#263343}section{background:white;padding:18px;border:1px solid #e0e6ed;border-radius:10px;margin:16px 0}table{border-collapse:collapse;width:100%;font-size:13px}th,td{padding:8px;vertical-align:top;border-bottom:1px solid #e2e6ee;text-align:left}h1{font-size:24px}h2{font-size:19px}.warn{background:#fff5e8;border-left:4px solid #b78126;padding:12px}.sub{font-size:12px;color:#526177}a{color:#1854a6}"
 out=["<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Prepurchase clearance</title><style>"+css+"</style></head><body>"]
 out.append("<section><h1>House clearance: commute, registered title and flood</h1><p>Source date "+E(obj["generated"])+". "+E(obj["houses_requiring_review"])+" house leads under review; "+E(obj["official_single_parcel_matches"])+" government spatial lot records independently matched.</p><p class='warn'><b>No house is purchase-ready.</b> Official cadastre is NOT an LRS legal title. Flood needs council-specific written advice, usually a section 10.7 certificate. Commuting needs two sourced peak journeys to the actual Parramatta destination, not a suburb centroid or uncongested driving estimate.</p></section>")
 out.append("<section><h2>Individual property status</h2><table><tr><th>Address / guide</th><th>NSW land identifier</th><th>Commute</th><th>Flood + planning</th><th>Outstanding</th></tr>")
 for p in obj["records"]:
  lot=p["official_spatial"];c=p["council"]
  addr=E(p["address"]);status=E(p["listing_screen"])
  t=p['planned_transit_screen']; transit='AM '+str(t['am_minutes'] if t['am_minutes'] is not None else 'unavailable')+' / PM '+str(t['pm_minutes'] if t['pm_minutes'] is not None else 'unavailable')+' min; '+t['status']
  fees=("Full 10.7: $"+str(p["council_full_10_7_fee_aud"])) if p["council_full_10_7_fee_aud"] else "Confirm council fee"
  out.append("<tr><td><b>"+addr+"</b><div class='sub'>"+status+"<br>Asking guide $"+E(p["published_guide_low"])+"–$"+E(p["published_guide_high"])+"</div></td><td><b>"+E(lot["lot_dp"] or "UNMATCHED")+"</b><div class='sub'>"+E(lot["area_m2"] or "Size not published")+" m²; not registered legal title</div></td><td>"+E(transit)+"<div class='sub'>Planned central Parramatta journeys; no verified exact work commute</div></td><td>"+E(c)+" Council; "+E(fees)+"<p>"+a(p["planning_certificate_url"],"10.7 planning certificate")+" / "+a(p["flood_council_url"],"Council flood information")+"</p></td><td>"+str(len(p["required"]))+" mandatory checks still pending, including title, bushfire, property costs, legal beds/baths, school and insurance</td></tr>")
 out.append("</table></section><section><h2>Official sources and necessary proof</h2><p>"+' · '.join(a(v,k) for k,v in BASE.items())+"</p><p><b>Required before offering:</b> Conveyancer-reviewed contract with registered title/DP and all easements or strata/community obligations; the section 10.7 certificate and property-specific council flood and hazard advice; condition/engineering inspections; correct school zone and two actual AM/PM commutes. For Penrith Council the basic 10.7 is $71 and full 10.7(2)+(5) is $178 (published November 2026). Request the vendor's existing contract certificate before buying a second copy.</p></section>")
 out.append("<p class='sub'>No bank report, title or flood certificate purchased. Source data JSON: data/prepurchase_clearance_current.json.</p></body></html>")
 REPORT.write_text("\n".join(out))
 print("PREPURCHASE_REPORT",REPORT)
if __name__=="__main__":render(main())
