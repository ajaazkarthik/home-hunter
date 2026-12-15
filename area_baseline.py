#!/usr/bin/env python3
"""Meadowbank/West Ryde property dashboard. Source-dated and conservative."""
from pathlib import Path
import json,csv,html,datetime
from zoneinfo import ZoneInfo
from property_policy import kind,budget_status,strata_alert,annual_outgoings,purchase_priority,POLICY,family_fit_status
ROOT=Path(__file__).resolve().parent
DATA=ROOT/"data"
OUTPUT=ROOT/"reports"/"baseline_comparison.html"
def load(name,default=None):
 p=DATA/name
 return json.loads(p.read_text()) if p.exists() else (default if default is not None else {})
def E(value):
 return html.escape(str(value),quote=True)
def money(value):
 try:return "$"+f"{int(float(value)):,.0f}"
 except (ValueError,TypeError):return "Unpriced"
def link(url,txt):
 return "<a target='_blank' rel='noopener noreferrer' href='"+E(url)+"'>"+E(txt)+"</a>"
def main():
 cfg=json.loads((ROOT/"config.json").read_text())
 housing=load("housing_tenure_2021.json").get("rows",[])
 rate=load("crime_percapita_2026.json").get("rows",[])
 recorded=load("crime.json").get("rows",[])
 schools=load("school_master.json").get("schools",[])
 parks=load("parks.json").get("parks",[])
 with (DATA/"watchlist.csv").open(newline="") as fd: properties=list(csv.DictReader(fd))
 hidx={x["suburb"]:x for x in housing}
 ridx={x["suburb"]:x for x in rate}
 cidx={(x["suburb"],x["year"]):x for x in recorded}
 base_rate=ridx.get("West Ryde",{}).get("rate_per_100k")
 css="body{font:15px/1.48 system-ui;background:#f5f7fa;color:#233146;max-width:1260px;margin:auto;padding:28px}h1{font-size:27px}h2{font-size:19px}section{border:1px solid #dbe2ea;border-radius:10px;background:white;padding:20px;margin:20px 0;overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;border-bottom:1px solid #e4e8ed;padding:9px;white-space:nowrap}a{color:#235bb3}.red{color:#aa2525;font-weight:700}.green{color:#167048}.amber{color:#95621e}.muted{color:#667389;font-size:13px}.hint{background:#f0f3f7;border-radius:7px;padding:12px}.notice{background:#fff5de;padding:12px;border-radius:6px}.chips{display:flex;gap:12px;flex-wrap:wrap}.chip{background:#e9edf6;border-radius:8px;padding:10px 16px}"
 out=["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>West Ryde–Meadowbank Family Property Benchmark</title><style>"+css+"</style></head><body>"]
 out.append("<h1>West Ryde & Meadowbank — Family Home Benchmark</h1>")
 now=datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="minutes")
 out.append("<p>Assembled "+E(now)+" · Parramatta workplace · two children · 90-minute maximum door-to-door</p>")
 out.append("<div class='chips'><div class='chip'><strong>DETACHED: $950,000</strong><div>Exceptional stretch $1m, title check</div></div><div class='chip'><strong>TOWNHOUSE/VILLA: $900,000</strong><div>Provisional maximum, low strata preferred</div></div><div class='chip'><strong>APARTMENT: $800,000</strong><div>Non-negotiable cap</div></div><div class='chip'><strong>3 bed / 2 bath</strong><div>Parramatta <=90 min; West Ryde/Meadowbank benchmark</div></div></div>")
 out.append("<p class='notice'>Data provenance matters: social housing counts are 2021 Census-derived household rentals, NOT current public housing stock or address coordinates. The user-specified red marker below means public-housing rental presence in that historical dataset; it is NOT a crime or safety judgement. No suburb receives an automatic safe/unsafe verdict. Property-level flood, school intake, building condition and commute remain unverified.</p>")
 clear=load("prepurchase_clearance_current.json")
 if clear:
  out.append("<section><h2>Pre-purchase clearance — official lot vs legal title and flood</h2><p>"+E(clear.get("official_single_parcel_matches"))+" house locations matched to the government's open cadastre; no complete title, council flood certificate or real peak commute certified. "+link("prepurchase_clearance.html","Open house-by-house commute, title and flood checklist")+"</p></section>")
  feed=load("property_first_candidates.json").get("summary",{})
 if feed:
  out.append("<section><h2>PRIMARY SEARCH: property-first, not suburb-first</h2><p>The authorised REA saved-search alerts, individually checked property advertisements and existing watchlist produce "+E(feed.get("deduplicated_all_property_references"))+" deduplicated property references (not all currently available or legally detached). "+E(feed.get("house_prospects_not_ownership_certified"))+" have an advertised under-$950k house guide, ≥3 beds and ≥2 baths, with Torrens title and peak commute STILL unverified. "+link("property_first_shortlist.html","Open full property-first queue, guide/risk evidence and excluded listings")+"</p><p>Email alerts were last imported "+E((feed.get("last_alert_received") or "")[:10])+". The Mac weekly job regenerates the queue but DOES NOT refresh Gmail inbox content automatically.</p></section>")
  vg=load("valuer_general_sales_20261117.json")
 if vg:
  prov=vg.get("provenance") or {}
  out.append("<section><h2>NEW: completed-sale prices from NSW Valuer General records</h2><p>"+E(prov.get("total_source_rows"))+" raw transactions accessed privately via the independently cleaned PSI mirror; "+E(prov.get("subset_rows_distinct"))+" sale rows in monitored suburb index. "+link("valuer_general_comparables.html","Open completed-sales comparisons")+" · "+link("tyler_independent_valuation_research.html","16 Tyler Street independent research report")+". No licensed full Cotality PDF obtained and no peak commute verified.</p></section>")
  idx=load("search_index_discovery_current.json")
 if idx:
  out.append("<section><h2>Automatic indexed listing lead discovery — external API status</h2><p>"+E(idx.get("query_count_planned",0))+" sourced Sydney locations scheduled for optional Tavily search, "+E(idx.get("query_count_completed",0))+" searched so far. "+link("search_index_discovery.html","View index search and access limitations")+". Not active without user's key, and not a substitute for selling-agent listing confirmation.</p></section>")
  alternate=load("alternative_listing_discovery_current.json").get("summary",{})
 if alternate:
  out.append("<section><h2>Wider current house discovery</h2><p>"+E(alternate.get("deduplicated_properties",0))+" alternative public-index property mentions, of which "+E(alternate.get("price_and_layout_screen_house",0))+" meet marketed layout and upper-guide filters. First-party alert and authorized agency feeds supported. "+link("alternative_listing_discovery.html","See alternative portal and owner-supplied listing evidence")+"</p></section>")
  gov=load("additional_research_status_current.json")
 if gov:
  checks=gov.get("property_checks",[])
  success=sum("CADASTRE_PARCELS_FOUND" in row.get("official_address_check","") for row in checks)
  out.append("<section><h2>New: free official NSW parcel and property due diligence</h2><p>"+E(success)+" of "+E(len(checks))+" researched houses matched to the NSW Government's public address/lot data. One unmatched address requires written clarification. Police Bank's full CoreLogic PDF has NOT been obtained, because its form requires contact details. "+link("additional_research_sources.html","View 14 additional government/bank research sources and official parcel results")+"</p></section>")
  cross=load("cross_source_assessment_current.json").get("meta",{})
 if cross:
  out.append("<section><h2>Cross-source house diligence now integrated</h2><p>"+E(cross.get("properties_assessed"))+" detailed house checks using property valuation and sales histories, HtAG supply/demand, RedSuburbs crime and ABS tenure. Direct .id Atlas neighbourhood data remains unavailable without site access. "+link("cross_source_assessment.html","Open source evidence and property comparisons")+"</p></section>")
  coverage=load("discovery_coverage.json")
 if coverage:
  out.append("<section><h2>Sydney-wide automatic suburb discovery</h2><p>"+E(coverage.get("published_median_suburbs"))+" house medians checked, "+E(coverage.get("median_at_or_below_950k"))+" under $950k in one provider, plus "+E(coverage.get("known_property_lead_suburbs_above_median_cutoff_or_unpriced"))+" more known-lead suburbs. "+E(coverage.get("suburbs_routed_using_no_traffic_car_model"))+" no-traffic road routes screened, but ZERO peak-hour 90-minute door-to-door commutes verified. "+link("sydney_wide_discovery.html","Open the broad Sydney discovery report")+"</p></section>")
 segments=load("family_segment_market_20261115.json").get("rows",[])
 out.append("<section><h2>Three-bedroom unit market corrections</h2><p>Carlingford 3-bedroom median down 15.1% on 65 sales. Different dwelling types must not be combined.</p><table><tr><th>Suburb</th><th>3-bed median</th><th>Change</th><th>Sales</th><th>Source</th></tr>")
 for r in segments:
  out.append("<tr><td>"+E(r["suburb"])+"</td><td>"+money(r["median_aud"])+"</td><td>"+E(str(r["annual_change_pct"])+"%")+"</td><td>"+E(r["sales"])+"</td><td>"+link(r["source"],r["period"])+"</td></tr>")
 out.append("</table></section>")
 out.append("<section><h2>Area comparison: housing mix versus crime are SEPARATE columns</h2><p class='muted'>Crime rates cover Jul 2025–Jun 2026 and use ABS 2021 residents as denominators; small and fast-growing suburb estimates can be distorted. Compare home break-ins by address, not only overall crime rates. Public rental counts refer to 2021 only. An empty count means missing evidence, not zero.</p>")
 out.append("<table><thead><tr><th>Suburb</th><th>Public rentals (2021)</th><th>Community rentals</th><th>Presence flag</th><th>Total crime/100k</th><th>vs West Ryde</th><th>2025 home break-ins</th><th>Source</th></tr></thead><tbody>")
 scan_path=DATA/"suburb_discovery_shortlist.csv"
 discovered=[x["suburb"] for x in csv.DictReader(scan_path.open(newline="",encoding="utf8"))] if scan_path.exists() else []
 names=list(dict.fromkeys(["Meadowbank","West Ryde","Westmead","Jordan Springs","St Clair","Glenmore Park","Colyton","Doonside","Whalan","St Marys","Rooty Hill","Wentworth Point","Carlingford","Epping","Ryde","Eastwood","Quakers Hill","Ermington","Blacktown","Rydalmere","Northmead","Toongabbie"]+discovered))
 for name in names:
  h=hidx.get(name);r=ridx.get(name);c=cidx.get((name,"2025"),{})
  gov=h.get("public_housing_authority_rentals") if h else None
  ch=h.get("community_housing_rentals") if h else None
  flag=("<span class='red'>RED: present</span>" if gov and gov>0 else "<span class='green'>0 recorded (2021)</span>") if gov is not None else "<span class='amber'>UNKNOWN</span>"
  diff=("<span class='"+("green" if r["rate_per_100k"]<=base_rate else "red")+"'>"+f"{(r['rate_per_100k']/base_rate-1)*100:+.1f}%</span>" if r and base_rate else "N/A")
  value=f"{r['rate_per_100k']:,.0f}" if r else "Unavailable"
  sources=[]
  if h:sources.append(link(h["source"],"Housing"))
  if r:sources.append(link(r["source"],"Crime"))
  out.append("<tr><td><strong>"+E(name)+"</strong>"+(" · BASELINE" if name in cfg["primary_baseline_suburbs"] else "")+"</td><td>"+E(gov if gov is not None else "Unknown")+"</td><td>"+E(ch if ch is not None else "Unknown")+"</td><td>"+flag+"</td><td>"+E(value)+"</td><td>"+diff+"</td><td>"+E(c.get("Home break-in","Unknown"))+"</td><td>"+", ".join(sources)+"</td></tr>")
 out.append("</tbody></table><p class='muted'>BOCSAR source: "+link("https://bocsar.nsw.gov.au/statistics-dashboards/open-datasets/criminal-offences-data.html","Official recorded incidents")+" · 2025 crime count downloaded by Mac. No rates for Meadowbank in comparable external population-normalised subset; raw incident counts must not be equated to a rate.</p></section>")
 out.append("<section><h2>Jordan Springs: special land / geotechnical and flood due diligence</h2><p>Penrith City Council reports Jordan Springs East developer-fill and differential settlement matters. Council amended s10.7 planning-certificate notations for 818 properties in Jordan Springs East in 2021. That is NOT a finding that all Jordan Springs houses are defective. Establish whether each address is within Jordan Springs East, obtain the section 10.7 certificate and geotechnical lot classification/engineer reports where relevant, and commission an independent structural inspection; do not assume a standard pre-purchase inspection covers subsidence.</p><p>Penrith Council is also undertaking the Cambridge Park and Jordan Springs overland-flow flood study. Verify street-level flood risk directly with Council and insurer. Require exact Torrens/strata/community title search and any annual community levies; a house-labelled listing might have community obligations.</p><ul><li>"+link("https://penrithcity.nsw.gov.au/building-development/development/jordan-springs-east","Penrith City Council Jordan Springs East settlement/notations")+"</li><li>"+link("https://penrithcity.nsw.gov.au/services/other-services/floodplain-management","Council floodplain management and Jordan Springs flood study")+"</li><li>"+link("https://www.ses.nsw.gov.au/local-information/penrith","NSW SES Penrith flood risk")+"</li><li>"+link("https://transportnsw.info/trip","Peak-hour door-to-door route planner (bus 783/Werrington + T1)")+"</li></ul><p>Estimated bus + train journey Jordan Springs to Parramatta from public route source ~57 minutes BEFORE household door-to-door adjustments; verify peak timetable, bus stops, service reliability and return trip. Jordan Springs primary school 2025 enrolment ~1,119; exact catchment via NSW School Finder.</p></section>")
 out.append("<section><h2>Listing priority — detached house first, townhouse/villa second, apartment last</h2><p>Apartment guides above $800k are explicitly rejected, even if the old $950k budget would have included them. Townhouse/villa cap $900k is provisional. A freestanding villa on a registered strata plan does NOT qualify as a Torrens-title standalone detached house. Both asking price and strata/rates need independent confirmation.</p>")
 ranked=sorted(properties,key=purchase_priority)
 for group,description in [("House","1. DETACHED HOUSES (first preference)"),("Townhouse","2. TOWNHOUSES, VILLAS & DUPLEXES (second preference)"),("Apartment","3. APARTMENTS, $800k HARD CAP (third preference)")]:
  out.append("<h3>"+E(description)+"</h3><table><tr><th>Property</th><th>Layout</th><th>Guide</th><th>Price gate</th><th>Overall screen</th><th>Title</th><th>Strata/q</th><th>Council/q</th><th>Water/q</th><th>Known recurring annual charges*</th><th>Strata / title risk</th><th>Listing / flood status</th></tr>")
  for row in ranked:
   if kind(row)!=group:continue
   low,high=row.get("guide_low"),row.get("guide_high")
   guide=(money(low)+" – "+money(high)) if low and high else "Agent quote needed"
   annual=annual_outgoings(row)
   known=annual["annual_known_sum"]
   cost=(money(known)+" (PARTIAL; "+str(len(annual["missing"]))+" missing)") if known else "UNKNOWN - request documents"
   title=str(row.get("title_type") or "Not verified").strip()+" "+str(row.get("title_ref") or "")
   out.append("<tr><td>"+link(row.get("url") or "#",row["address"])+"</td><td>"+E(row.get("beds") or "?")+" bed / "+E(row.get("bathrooms") or "?")+" bath</td><td>"+E(guide)+"</td><td>"+E(budget_status(row))+"</td><td>"+E(family_fit_status(row))+"</td><td>"+E(title)+"</td><td>"+money(row.get("strata_levy_quarterly"))+"</td><td>"+money(row.get("council_rates_quarterly"))+"</td><td>"+money(row.get("water_rates_quarterly"))+"</td><td>"+E(cost)+"</td><td>"+E(strata_alert(row))+"</td><td>"+E(row.get("status","")+"; "+row.get("flood_risk_status",row.get("property_flood_status","")))+"</td></tr>")
  out.append("</table>")
 out.append("<p class='muted'>* Annual known charges are the sum of available published strata, council and water figures, plus separately disclosed insurance and maintenance if provided. If any are missing, the total is PARTIAL, never a claim that the missing cost is zero. Costs are advertisements until verified against current levy notices and council/water records.</p></section>")
 out.append("<section><h2>Strata and council charges: mandatory financial check</h2><p>For every strata property, request the latest levy notice (administration + capital works), previous AGM minutes, ten-year capital works plan, statement of funds, pending special levies and NSW section 184 certificate. Check lot unit entitlement and the strata-plan number. Council rates and water bills are separate charges, often quarterly, and must not be hidden in purchase price.</p><p>Our screening preference is townhouse levies up to about $900/quarter, with scrutiny above $1,200/quarter; apartment levies up to about $1,000/quarter, with scrutiny above $1,400/quarter. These are your provisional value filters, NOT NSW official benchmarks. Low levies can mean an underfunded capital works fund.</p><p>Published example: 2/149 Toongabbie Road — strata $799.58/q, council $414/q, water $216.53/q = $5,720.44/year of these three only, or about $476.70/month, before missing insurance/maintenance/special levies.</p><p>"+link("https://www.nsw.gov.au/housing-and-construction/strata/buying-a-strata-property","NSW strata buyer checks")+" · "+link("https://www.service.nsw.gov.au/referral/search-for-a-strata-scheme","Search registered strata plans")+" · "+link("https://www.nsw.gov.au/housing-and-construction/buying-and-selling-property/buying-property-nsw/planning-your-finances/costs-when-buying-a-home","NSW recurring ownership costs")+"</p></section>")
 performance=load("school_performance_evidence.json").get("schools",[])
 out.append("<section><h2>School performance evidence — partial and source-labelled</h2><p>Not a school ranking. Carlingford West Year 5 2025 NAPLAN strong+exceeding published: reading 74.7%, numeracy 71.0%. Schools without like-for-like figures remain unknown; no inferred scores or catchment guarantees.</p><table><tr><th>School</th><th>Year</th><th>Reading</th><th>Numeracy</th><th>Source</th></tr>")
 for x in performance:
  reading=str(x["year5_reading_strong_and_exceeding_pct"])+"%" if x["year5_reading_strong_and_exceeding_pct"] is not None else "Not verified"
  numeracy=str(x["year5_numeracy_strong_and_exceeding_pct"])+"%" if x["year5_numeracy_strong_and_exceeding_pct"] is not None else "Not verified"
  out.append("<tr><td>"+E(x["name"])+"</td><td>"+E(x["year"])+"</td><td>"+E(reading)+"</td><td>"+E(numeracy)+"</td><td>"+link(x["source"],"Source")+"</td></tr>")
 out.append("</table></section>")
 out.append("<section><h2>Nearby school inventory (NOT catchment or school-quality ranking)</h2><p>NSW Department of Education school master data. For each shortlisted ADDRESS, check "+link("https://schoolfinder.education.nsw.gov.au/school-finder","NSW School Finder")+" and "+link("https://www.myschool.edu.au/","ACARA My School")+" for catchment, NAPLAN trends, wellbeing and before/after-school care.</p>")
 target=set(names)|{"Kingswood","West Ryde","Meadowbank"}
 selected=[r for r in schools if r["suburb"].strip().title() in target]
 out.append("<table><tr><th>School</th><th>Suburb</th><th>Type / selectivity</th><th>Enrolment</th><th>School site</th></tr>")
 for school in sorted(selected,key=lambda x:(x["suburb"],x["school"])):
  name=school["school"]
  typ="Opportunity class" if school.get("opportunity_class")=="Y" else "General school"
  href=school.get("website")
  out.append("<tr><td>"+E(name)+"</td><td>"+E(school["suburb"])+"</td><td>"+E(typ)+"</td><td>"+E(school.get("enrolment"))+"</td><td>"+(link(href,"Official") if href and href.startswith("http") else "See school finder")+"</td></tr>")
 out.append("</table><p class='muted'>Official master dataset: "+link("https://data.nsw.gov.au/data/dataset/78c10ea3-8d04-4c9c-b255-bbf8547e37e7/resource/3e6d5f6a-055c-440d-a690-fc0537c31095","NSW school master")+" · census background ICSEA is not a school quality score.</p></section>")
 out.append("<section><h2>Verified parks and playgrounds</h2><p>From official council sources where available. Travel and safe walking route from each apartment still NOT verified.</p><table><tr><th>Park</th><th>Suburb</th><th>Facilities</th><th>Address</th><th>Official source</th></tr>")
 for park in parks:
  out.append("<tr><td>"+E(park['park'])+"</td><td>"+E(park['suburb'])+"</td><td>"+E(", ".join(park['features']))+"</td><td>"+E(park['address'])+"</td><td>"+link(park["source"],"Council")+"</td></tr>")
 out.append("</table></section>")
 out.append("<section><h2>Flood, bushfire, strata and construction due diligence</h2><p class='notice'>A source reporting no flood overlay does NOT clear a property. Review council flood studies, 1% AEP and PMF inundation layers, overland flows, basement car park flooding and insurance quotes, not only the unit floor.</p><ul>")
 checks=[
 ("City of Ryde flood study and maps","https://www.ryde.nsw.gov.au/Planning-and-Development/Planning-Controls/Other-Planning-Considerations/Floodplain-Risk-Management"),
 ("NSW Planning Portal spatial viewer","https://www.planningportal.nsw.gov.au/spatialviewer/"),
 ("NSW SES Local Flood Insights","https://www.ses.nsw.gov.au/local-flood-insights"),
 ("NSW strata records and building inspection guidance","https://www.nsw.gov.au/housing-and-construction/strata"),
 ("NSW School Finder exact address","https://schoolfinder.education.nsw.gov.au/school-finder"),
 ("Transport NSW trip planner","https://transportnsw.info/trip"),
 ("Revenue NSW first-home concession","https://www.nsw.gov.au/housing-and-construction/buying-and-selling-property/home-buying-assistance/first-home-buyers-assistance-scheme")]
 for name,url in checks:out.append("<li>"+link(url,name)+"</li>")
 out.append("</ul></section>")
 out.append("<section><h2>First-home duty makes $950k a material jump from $800k</h2><p>Concessional duty under NSW 2026-27 schedule (verify personal eligibility). Higher property price also increases deposit, debt and strata risk.</p><table><tr><th>Purchase price</th><th>Eligible FHB transfer duty</th></tr><tr><td>$800,000</td><td>$0</td></tr><tr><td>$850,000</td><td>$9,796.75</td></tr><tr><td>$900,000</td><td>$19,593.50</td></tr><tr><td>$950,000</td><td>$29,390.25</td></tr><tr><td>$1,000,000</td><td>Concession not available at $1 million; ordinary duty applies</td></tr></table></section>")
 out.append("<section><h2>System state</h2><p>Full suburb-wide live listings API is NOT authorised. Domain requires corporate email registration and commercial API access/plan assignment; no paid package created. The authorized Mac has open BOCSAR and public school datasets, dated market sources, and an isolated browser workflow. Housing counts are static from 2021 and should NOT be silently refreshed as if they are current.</p><p>Local project: "+E(str(ROOT))+"</p></section>")
 out.append("</body></html>")
 OUTPUT.parent.mkdir(exist_ok=True)
 OUTPUT.write_text("\n".join(out),encoding="utf8")
 print("BASELINE REPORT:",OUTPUT,"suburbs:",len(names),"properties:",len(properties),"schools:",len(selected))
if __name__=="__main__":
 main()
