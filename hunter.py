#!/usr/bin/env python3
import argparse,sys,csv,datetime as dt,html,io,json,pathlib,re,urllib.request,zipfile
from collections import defaultdict
from zoneinfo import ZoneInfo
from property_policy import budget_status,kind
R=pathlib.Path(__file__).resolve().parent
D=R/"data"
M="https://agent.casa/property-values"
C="https://bocsarblob.blob.core.windows.net/bocsar-open-data/SuburbData.zip"
TYPES={"Non-domestic assault":"Non-domestic violence related assault","Home break-in":"Break and enter dwelling","Motor vehicle theft":"Motor vehicle theft","Property damage":"Malicious damage to property"}
HEAD=["address","suburb","type","beds","guide_low","guide_high","url","seen","school","commute","flood","strata","parks","comps","status","bathrooms","parking","property_flood_status","strata_status","tenancy_status","listing_source_date","property_priority","title_type","title_ref","strata_levy_quarterly","council_rates_quarterly","water_rates_quarterly","insurance_annual","maintenance_annual","special_levies","fee_source","fee_observed_at","school_catchment_verified","flood_risk_status","title_verified","parking_verified"]
def current():
 return dt.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds")
def save(f,obj):
 f.parent.mkdir(parents=True,exist_ok=True)
 tmp=f.with_suffix(".tmp");tmp.write_text(json.dumps(obj,indent=2)+"\n",encoding="utf8");tmp.replace(f)
def read(f):
 """A missing or empty optional file counts as no data. Damaged JSON still raises."""
 text=f.read_text(encoding="utf8") if f.exists() else ""
 return json.loads(text) if text.strip() else {}
def fetch(url):
 req=urllib.request.Request(url,headers={"User-Agent":"NSWFirstHomeHunter/1.0"})
 with urllib.request.urlopen(req,timeout=45) as res:return res.read(16000000)
def market():
 page=fetch(M).decode("utf-8","replace")
 entries=re.findall(r'title="([^"]+?): median house \$([\d,]+), ([+-][\d.]+)% over 12 months"',page)
 rows=[{"suburb":name,"median":int(price.replace(",","")),"change":float(change)} for name,price,change in entries]
 if len(rows)<20 or "Casula" not in [r["suburb"] for r in rows]:
  raise RuntimeError("Unexpected market layout; old source retained")
 data={"fetched":current(),"scope":"Liverpool LGA house medians ONLY; provider cites Domain/Allhomes, accessed 11 Nov 2026","url":M,"rows":rows}
 save(D/"market.json",data)
 save(D/"snapshots"/("market-"+current()[:10]+".json"),data)
 print("MARKET",len(rows))
def crime():
 suburbs=set(read(R/"config.json")["suburbs"])
 raw=fetch(C)
 output=defaultdict(lambda:defaultdict(dict))
 with zipfile.ZipFile(io.BytesIO(raw)) as archive:
  reader=csv.DictReader(io.TextIOWrapper(archive.open("SuburbData.csv"),encoding="utf-8-sig",newline=""))
  cols={year:[k for k in reader.fieldnames if k.endswith(" "+year)] for year in ["2024","2025"]}
  if len(cols["2024"])!=12 or len(cols["2025"])!=12:raise RuntimeError("BOCSAR columns changed")
  for row in reader:
   name=row["Suburb"]
   if not name.strip():continue
   for key,subcategory in TYPES.items():
    if row["Subcategory"]!=subcategory:continue
    for year,months in cols.items():
     values=[row[k].strip() for k in months]
     if all(v.isdigit() for v in values):output[name][year][key]=sum(map(int,values))
 rows=[dict(suburb=name,year=year,**counts) for name,years in sorted(output.items()) for year,counts in years.items()]
 if len(rows)<500:raise RuntimeError("Unexpected statewide BOCSAR data size; prior file retained")
 save(D/"crime.json",{"fetched":current(),"source":C,"scope":"Statewide available suburb recorded incident counts, NOT per-capita rates","rows":rows})
 print("CRIME",len(rows))
def ensure():
 D.mkdir(exist_ok=True)
 if not (D/"watchlist.csv").exists():
  with (D/"watchlist.csv").open("w",newline="") as f:csv.DictWriter(f,fieldnames=HEAD).writeheader()
def listings():
 with (D/"watchlist.csv").open(newline="") as f:return list(csv.DictReader(f))

SEED=[
("Dundas","all units",645000,-18.2,26,"Nov 2025-Oct 2026"),
("Dundas","3-bed units",1070000,7.0,7,"Nov 2025-Oct 2026"),
("Rydalmere","all units",740000,1.4,None,"Nov 2025-Oct 2026"),
("Rydalmere","3-bed units",1030000,11.7,14,"Nov 2025-Oct 2026"),
("Westmead","3-bed units",752500,0.3,43,"Oct 2025-Sep 2026"),
("Blacktown","3-bed units",800000,4.8,79,"Nov 2025-Oct 2026"),
("Toongabbie","3-bed units",900000,10.4,57,"Nov 2025-Oct 2026"),
("Pendle Hill","3-bed units",850000,6.3,9,"Nov 2025-Oct 2026")]
SEED.extend([
('Doonside','3-bed units',722500,-12.5,4,'Nov 2025-Oct 2026'),
('Kingswood','3-bed units',800000,12.7,46,'Oct 2025-Sep 2026'),
('St Marys','3-bed units',812000,8.3,61,'Nov 2025-Oct 2026'),
('Mount Druitt','3-bed units',715000,10.0,46,'Nov 2025-Oct 2026'),
('Quakers Hill','3-bed units',900000,4.1,61,'Oct 2025-Sep 2026'),
('Seven Hills','3-bed units',870000,10.1,11,'Nov 2025-Oct 2026')])
SEED.extend([
('Carlingford','3-bed units',950000,-15.1,65,'Nov 2025-Oct 2026'),
('West Ryde','3-bed units',1350000,1.7,23,'Nov 2025-Oct 2026'),
('Ryde','3-bed units',1210000,-1.1,45,'Nov 2025-Oct 2026')])
def source(suburb):
 slugs={"Dundas":"dundas-2117","Rydalmere":"rydalmere-2116","Westmead":"westmead-2145","Blacktown":"blacktown-2148","Toongabbie":"toongabbie-2146","Pendle Hill":"pendle-hill-2145","Doonside":"doonside-2767","Kingswood":"kingswood-2747","St Marys":"st-marys-2760","Mount Druitt":"mount-druitt-2770","Quakers Hill":"quakers-hill-2763","Seven Hills":"seven-hills-2147","Carlingford":"carlingford-2118","West Ryde":"west-ryde-2114","Ryde":"ryde-2112"}
 return "https://www.realestate.com.au/nsw/"+slugs[suburb]+"/"
def money(n):
 try:return chr(36)+"{:,.0f}".format(float(n))
 except (ValueError,TypeError):return "Unknown"
def esc(n):
 return html.escape(str(n),quote=True)
def listing_verification(row):
 """Fail closed: even complete data is flagged for human confirmation, never automatically safe."""
 try:
  bedrooms=int(row.get("beds") or 0)
  high=float(row.get("guide_high") or 0)
  commute=int(row.get("commute") or 0)
 except (ValueError,TypeError):
  return "UNVERIFIED"
 if bedrooms<3 or int(row.get("bathrooms") or 0)<1 or not budget_status(row).startswith("BUDGET PASS") or commute<=0 or commute>90:
  return "UNVERIFIED"
 if row.get("status","")!="ACTIVE_AGENT_CONFIRMED":
  return "UNVERIFIED"
 if row.get("commute_evidence_type")!="LIVE_OR_PUBLISHED_PEAK_DOOR_TO_DOOR":
  return "UNVERIFIED"
 if not row.get("commute_source","").strip() or not row.get("commute_date","").strip():
  return "UNVERIFIED"
 try:
  am=float(row.get("commute_am_inbound_min") or 0)
  pm=float(row.get("commute_pm_return_min") or 0)
 except (ValueError,TypeError):return "UNVERIFIED"
 if not 0<am<=90 or not 0<pm<=90:
  return "UNVERIFIED"
 if row.get("title_verified","").lower() not in ("yes","verified","pass"):
  return "UNVERIFIED"
 if kind(row)!="House" and row.get("fee_source","").strip()=="":
  return "UNVERIFIED"
 for key in ["school","flood","strata","parks","comps"]:
  if row.get(key,"").strip().lower() not in ("verified","yes","pass"):
   return "UNVERIFIED"
 return "READY FOR INDEPENDENT REVIEW, NOT PURCHASE APPROVAL"

def report():
 a=read(D/"market.json");c=read(D/"crime.json");cfg=read(R/"config.json")
 drops=sorted((r for r in a.get("rows",[]) if r["change"]<=-10),key=lambda x:x["change"])
 budget=[r for r in drops if r["median"]<=cfg["budget_aud"]]
 rows=["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>NSW Home Hunter</title><style>body{background:#f8fafc;color:#24344a;font:15px system-ui;max-width:1200px;margin:auto;padding:24px}section{background:white;padding:18px;margin:17px 0;border:1px solid #e2e8f0;border-radius:12px;overflow:auto}table{width:100%;border-collapse:collapse}td,th{border-bottom:1px solid #e2e8f0;padding:9px;text-align:left;white-space:nowrap}a{color:#1750ac}.warn{padding:12px;background:#fdf3d7}</style></head><body>"]
 rows.append("<h1>NSW Family Home Hunter</h1><p><a href='housing_review_current.html'><strong>Open the current property and condition review</strong></a> for later contract findings, inspection issues and submitted listings. This screen uses historical data.</p><p>Updated "+esc(current())+" · Detached ≤950,000 AUD (exceptional 1m); Townhouse/Villa ≤900,000; Apartment ≤800,000 HARD CAP · 3 bed / 2 bath · Parramatta 90 min max · 2 children</p>")
 rows.append("<p class='warn'>Unverified school catchments, flood, parks, commute, building/strata and sold comparables require checks. Social/public housing is not evidence of crime. Crime counts below are not safety rankings.</p>")

 vg=read(D/"valuer_general_sales_20261117.json")
 if vg:
  prov=vg.get("provenance",{})
  rows.append("<section><h2>NSW Valuer General-derived completed-sale comparables</h2><p>"+str(prov.get("total_source_rows",0))+" published NSW registered transactions sourced via independently cleaned non-commercial mirror; "+str(prov.get("subset_rows_distinct",0))+" rows indexed in monitored suburbs. "+'<a href="valuer_general_comparables.html">Open actual completed-sales comparisons</a>'+" · "+'<a href="tyler_independent_valuation_research.html">16 Tyler Street individual research dossier</a>'+". NOT a full bank/Cotality report, professional valuation or registered title document.</p></section>")
 clear=read(D/"prepurchase_clearance_current.json")
 if clear:
  rows.append("<section><h2>Mandatory offer-readiness checks: commute, title and flood</h2><p>"+str(clear.get("houses_requiring_review",0))+" house records reviewed; "+str(clear.get("official_single_parcel_matches",0))+" government spatial lot matches, but ZERO registered title, council flood or two-direction peak work commutes cleared. "+'<a href="prepurchase_clearance.html">Open the property-level clearance matrix</a>'+ ". TfNSW requires your own Open Data API key; council 10.7 certificate and registered LRS instruments still require source documents.</p></section>")
 idx=read(D/"search_index_discovery_current.json")
 if idx:
  rows.append("<section><h2>Optional broader indexed discovery</h2><p>"+str(idx.get("query_count_planned",0))+" NSW market and observed lead search areas planned using Tavily official search API, "+str(idx.get("query_count_completed",0))+" actually queried. "+'<a href="search_index_discovery.html">Open permitted search-index provider connection status</a>'+". Not a licensed complete current property listing feed.</p></section>")
 alternate=read(D/"alternative_listing_discovery_current.json")
 if alternate:
  summ=alternate.get("summary",{})
  rows.append("<section><h2>Wider first-party and alternative listing discovery</h2><p>"+str(summ.get("deduplicated_properties",0))+" individually researched alternative portal observations added to the property-first queue; "+str(summ.get("price_and_layout_screen_house",0))+" advertise house/3-bed/2-bath/under-$950k but are NOT agent verified. "+'<a href="alternative_listing_discovery.html">Open alternative market search and subscribed-feed options</a>'+". Incoming licensed agency REAXML exports can also be imported with explicit permission. The weekly job does not currently fetch live listings from Homely, View, REA or Domain.</p></section>")
 govt=read(D/"additional_research_status_current.json")
 if govt:
  rows.append("<section><h2>Official NSW parcel and bank report diligence</h2><p>Public NSW Government address/parcel records now checked for "+str(len(govt.get("property_checks",[])))+" houses; exact lot and plan linked in "+'<a href="additional_research_sources.html">government property evidence and free bank-report access</a>'+". Police Bank CoreLogic PDF still requires owner consent/contact form and has not been retrieved.</p></section>")
 cross=read(D/"cross_source_assessment_current.json").get("meta",{})
 if cross:
  rows.append("<section><h2>Cross-source verification</h2><p>"+str(cross.get("properties_assessed"))+" house-level studies; source disputes downgrade listing status and risky auction guides. "+'<a href="cross_source_assessment.html">Open full seven-site assessment</a>'+"</p></section>")
 feed=read(D/"property_first_candidates.json").get("summary",{})
 if feed:
  rows.append("<section><h2>PRIMARY PROPERTY-FIRST LISTINGS QUEUE</h2><p>"+str(feed.get("deduplicated_all_property_references"))+" personal property references; "+str(feed.get("house_prospects_not_ownership_certified"))+" advertised price/layout house prospects needing title, agent, safety and commute verification. "+'<a href="property_first_shortlist.html">Open property-first queue</a>'+". REA inbox alert snapshot is not refreshed unattended by Mac.</p></section>")
 wide=read(D/"discovery_coverage.json")
 if wide:
  rows.append("<section><h2>Sydney-wide suburb discovery</h2><p>"+str(wide["published_median_suburbs"])+" Sydney house median suburbs scanned, "+str(wide["median_at_or_below_950k"])+" at or below $950k in one source and "+str(wide["known_property_lead_suburbs_above_median_cutoff_or_unpriced"])+" extra known house-lead suburbs. No suburb's 90-minute peak commute has been verified. "+'<a href="sydney_wide_discovery.html">Open full price + road commute report</a>'+"</p></section>")
 schools=read(D/"school_master.json")
 evidence=read(D/"school_evidence.json")
 rows.append("<section><h2>Schools: real evidence, catchments still UNVERIFIED</h2><p>Official NSW school locations/enrolment and 2025 recognition. ICSEA describes students' background, NOT academic quality; confirm school-level NAPLAN, wellbeing, OSHC and catchment at exact address.</p>")
 rows.append("<table><tr><th>School</th><th>Suburb</th><th>Enrolment</th><th>ICSEA (context only)</th><th>OC</th></tr>")
 for school in schools.get("schools",[]):
  rows.append("<tr><td>"+esc(school["school"])+"</td><td>"+esc(school["suburb"])+"</td><td>"+esc(school["enrolment"])+"</td><td>"+esc(school["ICSEA"])+"</td><td>"+esc(school["opportunity_class"])+"</td></tr>")
 rows.append("</table><p>2025 official Schools Making a Difference: "+", ".join(esc(x["school"]) for x in evidence.get("recognised_2025",[]))+". These recognitions do not confirm eligibility for a particular property. <a href='https://schoolfinder.education.nsw.gov.au/school-finder'>Official School Finder</a>.</p></section>")
 rows.append("<section><h2>House median falls 10%+ (Liverpool LGA only)</h2><p>Source: <a href='"+M+"'>agent.casa</a>, reporting Domain/Allhomes data as accessed 11 Nov 2026. Snapshot: "+esc(a.get("fetched","missing"))+". Medians change with sales mix.</p><p>"+str(len(drops))+" suburbs down at least 10%; "+str(len(budget))+" also have house median ≤950,000 AUD.</p>")
 rows.append("<table><tr><th>Suburb</th><th>Median house</th><th>Annual change</th><th>Under budget?</th></tr>")
 for r in drops:
  rows.append("<tr><td>"+esc(r["suburb"])+"</td><td>"+money(r["median"])+"</td><td>"+str(r["change"])+"%</td><td>"+("YES" if r in budget else "NO")+"</td></tr>")
 rows.append("</table></section><section><h2>Bedroom-specific market evidence</h2><p>Dated observation: 15 November 2026, realestate.com.au suburb pages, NOT auto-refreshed. Direct portal calls returned 429.</p>")
 rows.append("<table><tr><th>Suburb</th><th>Segment</th><th>Median</th><th>Annual change</th><th>Sales</th><th>Source</th></tr>")
 for s,segment,median,change,sales,period in sorted(SEED,key=lambda z:(z[1]!="3-bed units",z[2])):
  rows.append("<tr><td>"+esc(s)+"</td><td>"+esc(segment)+"</td><td>"+money(median)+"</td><td>"+str(change)+"%</td><td>"+str(sales or "N/A")+"</td><td><a href='"+source(s)+"'>"+esc(period)+"</a></td></tr>")
 rows.append("</table></section>")
 parks=read(D/"parks.json")
 rows.append("<section><h2>Family parks (not distance-to-home verified)</h2><table><tr><th>Park</th><th>Suburb</th><th>Features</th><th>Location</th><th>Official source</th></tr>")
 for park in parks.get("parks",[]):
  rows.append("<tr><td>"+esc(park["park"])+"</td><td>"+esc(park["suburb"])+"</td><td>"+esc(", ".join(park["features"]))+"</td><td>"+esc(park["address"])+"</td><td><a href='"+esc(park["source"])+"'>Council</a></td></tr>")
 rows.append("</table><p>Verify actual park walking route, traffic crossings and facilities from each listing address.</p></section>")
 rows.append("<section><h2>NSW BOCSAR suburb incident counts (NOT population-adjusted)</h2><p>Official source: <a href='"+C+"'>SuburbData.zip</a>. Updated "+esc(c.get("fetched","not fetched"))+". Counts reflect population size, policing and commercial areas and must not be turned into an unadjusted safety ranking.</p>")
 rows.append("<table><tr><th>Suburb</th><th>Year</th>"+''.join("<th>"+esc(k)+"</th>" for k in TYPES)+"</tr>")
 for r in c.get("rows",[]):
  rows.append("<tr><td>"+esc(r["suburb"])+"</td><td>"+esc(r["year"])+"</td>"+''.join("<td>"+esc(r.get(k,"—"))+"</td>" for k in TYPES)+"</tr>")
 rows.append("</table></section>")

 rows.append("<section><h2>Property watchlist (individually checked, never inferred)</h2><table><tr><th>Address</th><th>Beds</th><th>Guide range</th><th>Advert status / warning</th><th>Due diligence</th><th>Listing</th></tr>")
 for r in listings():
  try:mid=(float(r["guide_low"])+float(r["guide_high"]))/2
  except (ValueError,TypeError):mid=None
  checks=["school","commute","flood","strata","parks","comps"]
  flag=listing_verification(r)
  rows.append("<tr><td>"+esc(r["address"])+"</td><td>"+esc(r["beds"])+"</td><td>"+money(r["guide_low"])+" – "+money(r["guide_high"])+"</td><td>"+esc(r.get("status",""))+"</td><td>"+flag+"</td><td><a href='"+esc(r["url"])+"'>Open</a></td></tr>")
 rows.append("</table></section><section><h2>Cross-provider price-guide conflicts</h2><p>Observations are time-stamped; different provider estimates or guides are NOT proof of a price reduction. Verify agent status before relying on a listing.</p><table><tr><th>Address</th><th>Source</th><th>Guide range</th><th>Status</th><th>Observed</th></tr>")
 guides=D/"guide_observations.csv"
 if guides.exists():
  for x in csv.DictReader(guides.read_text(encoding="utf8").splitlines()):
   rows.append("<tr><td>"+esc(x["property"])+"</td><td><a href='"+esc(x["url"])+"'>"+esc(x["source"])+"</a></td><td>"+money(x["low"])+" – "+money(x["high"])+"</td><td>"+esc(x["status"])+"</td><td>"+esc(x["observed_at"])+"</td></tr>")
 rows.append("</table></section><section><h2>Exact-address checks required before offer</h2><ul>")
 urls=[("NSW School Finder","https://schoolfinder.education.nsw.gov.au/school-finder"),("ACARA My School","https://www.myschool.edu.au/"),("NSW Planning / flood","https://www.planningportal.nsw.gov.au/spatialviewer/"),("Transport NSW","https://transportnsw.info/trip"),("BOCSAR crime data","https://bocsar.nsw.gov.au/statistics-dashboards/open-datasets/criminal-offences-data.html"),("NSW home buyer support","https://www.nsw.gov.au/housing-and-construction/buying-and-selling-property/home-buying-assistance/first-home-buyers-assistance-scheme")]
 for name,url in urls:rows.append("<li><a href='"+url+"'>"+name+"</a></li>")
 rows.append("</ul></section></body></html>")
 out=R/"reports"/"latest.html"
 out.parent.mkdir(exist_ok=True)
 out.write_text("\n".join(rows),encoding="utf8")
 print("REPORT",out,"drops:",len(drops),"budget-compatible median:",len(budget),"tracked properties:",len(listings()))
 from area_baseline import main as generate_baseline_report
 generate_baseline_report()
def add(args):
 if args.low>args.high or args.low<1:raise ValueError("Invalid guide")
 if any(r["address"].lower()==args.address.lower() for r in listings()):raise ValueError("Duplicate address")
 row=dict.fromkeys(HEAD,"")
 row.update(address=args.address,suburb=args.suburb,type=args.type,beds=str(args.beds),bathrooms=str(args.baths),guide_low=str(args.low),guide_high=str(args.high),url=args.url,seen=current(),status="UNVERIFIED")
 with (D/"watchlist.csv").open(newline="") as f:fields=csv.DictReader(f).fieldnames
 if not fields:raise RuntimeError("CSV has no columns")
 with (D/"watchlist.csv").open("a",newline="") as f:csv.DictWriter(f,fieldnames=fields,extrasaction="ignore").writerow(row)
 print("ADDED (unverified):",args.address)
def main():
 if sys.argv[1:2]==['age']:
  from building_age import main as age
  raise SystemExit(age(sys.argv[2:]))
 if sys.argv[1:2]==['supplement']:
  from personal_provider_lookup import main as supplement
  raise SystemExit(supplement(sys.argv[2:]))
 if sys.argv[1:2]==['review']:
  from housing_review import main as review
  review(sys.argv[2:])
  return
 p=argparse.ArgumentParser()
 s=p.add_subparsers(dest="cmd",required=True)
 for cmd in ["refresh","market","crime","report"]:s.add_parser(cmd)
 s.add_parser("review",help="Screen one or more addresses, links or a supplied file")
 s.add_parser("supplement",help="Run a single qualified free-provider lookup and save evidence")
 a=s.add_parser("add")
 for name in ["address","suburb","type","url"]:a.add_argument("--"+name,required=True)
 for name in ["beds","baths","low","high"]:a.add_argument("--"+name,required=True,type=int)
 args=p.parse_args()
 ensure()
 if args.cmd in ["market","refresh"]:market()
 if args.cmd in ["crime","refresh"]:crime()
 if args.cmd in ["report","refresh"]:report()
 if args.cmd=="add":
  add(args);report()
  from housing_review import main as review
  review(['--offline',args.address])
if __name__=="__main__":main()
