#!/usr/bin/env python3
"""Sydney-wide suburb discovery: provenance-first, no claims of peak-hour certification.

One-off source refresh from published aggregate research and open geographies. Road demo routing for research
only, modest use <=1 request/sec; never equate no-traffic routes with real commute.
"""
import argparse,csv,datetime,html,io,json,math,pathlib,re,time,urllib.error,urllib.request,urllib.parse
from collections import Counter
from zoneinfo import ZoneInfo

ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
CACHE=DATA/"discovery_sources"
CACHE.mkdir(exist_ok=True)
GEOG="https://publicdata.au/d/au-localities-nsw/v/2026-08-17/data.csv"
POST="https://raw.githubusercontent.com/matthewproctor/australianpostcodes/master/australian_postcodes.csv"
MARKET="https://property.carto.au/sydney/house-prices/by-suburb/list"
ROUTE="https://routing.openstreetmap.de/routed-car/table/v1/driving/"
PARRAMATTA=(-33.8145,151.0065)
UA="NSWFirstHomeHunter/1.0 (personal noncommercial research)"
def now():return datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds")
def norm(text):return re.sub(r"\s+"," ",re.sub(r"\s*\([^)]*\)","",str(text)).strip()).casefold()
def get(url,limit=12000000):
 req=urllib.request.Request(url,headers={"User-Agent":UA,"Accept":"text/html,text/csv,application/json,*/*"})
 with urllib.request.urlopen(req,timeout=28) as res:return res.read(limit+1)
def get_cached(name,url,refresh=False,minlength=1000):
 f=CACHE/name
 if refresh or not f.exists():
  try:
   b=get(url)
   if not minlength<=len(b)<=12000000:raise RuntimeError("Unexpected source size "+str(len(b)))
   f.write_bytes(b)
   print("SOURCE_FRESH",name,len(b))
  except Exception as e:
   if not f.exists():raise
   print("SOURCE_STALE",name,str(e)[:130])
 return f.read_bytes()
def haversine(a,b):
 lat1,lon1=a;lat2,lon2=b
 p1,p2=math.radians(lat1),math.radians(lat2)
 dlat=p2-p1;dlon=math.radians(lon2-lon1)
 return 6371*2*math.asin(math.sqrt(math.sin(dlat/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dlon/2)**2))
def read_geo(data):
 rows=list(csv.DictReader(io.StringIO(data.decode("utf8-sig"))))
 if len(rows)<15000:raise RuntimeError("Postcode coordinate set unexpectedly small")
 out={}
 for r in rows:
  if r.get("state")!="NSW" or "delivery area" not in (r.get("type") or "").casefold():continue
  if (r.get("status") or "").casefold() in ("removed","deleted"):continue
  try:
   # Postcode centroids are often identical for multiple suburbs in the same postcode.
   lat=float(r.get("Lat_precise") or r["lat"])
   lon=float(r.get("Long_precise") or r["long"])
  except (ValueError,TypeError):continue
  if not -37<lat<-31 or not 149<lon<153:continue
  name=norm(r["locality"])
  item={"lat":lat,"lon":lon,"postcode":r["postcode"],
        "source":"Community Australian suburb coordinates (Lat_precise/Long_precise)"}
  # NSW duplicates such as St Clair (Hunter versus outer Sydney): nearest to Parramatta.
  if name not in out or haversine(PARRAMATTA,(lat,lon)) < haversine(PARRAMATTA,(out[name]["lat"],out[name]["lon"])):
   out[name]=item
 return out
def read_official(data):
 rows=list(csv.DictReader(io.StringIO(data.decode("utf8-sig"))))
 if len(rows)<4500:raise RuntimeError("Official NSW localities undercount")
 return {norm(r["locality_name"]):r["locality_name"] for r in rows if r.get("state")=="NSW" and "Gazetted" in r.get("locality_class","")}
def read_prices(data):
 text=data.decode("utf8","replace")
 find=r'<a href="/suburbs/nsw/[^"]+/house-prices/chart">([^<]+)</a></td><td[^>]*>\s*\$([0-9.,]+)([MK]?)</td><td[^>]*>\s*([0-9,]+)</td>'
 rows=re.findall(find,text,re.I)
 if len(rows)<550:raise RuntimeError("Published Sydney house median table layout changed: "+str(len(rows)))
 period=re.search(r"based on sales in the 12 months from\s*<time[^>]*>([^<]+)</time>.*?to\s*<time[^>]*>([^<]+)</time>",text,re.I|re.S)
 if not period:raise RuntimeError("Unable to verify source 12-month date range")
 market_period=html.unescape(period.group(1))+" - "+html.unescape(period.group(2))
 out={}
 for suburb,n,unit,num in rows:
  median=round(float(n.replace(",",""))*{"M":1e6,"K":1e3,"":1}[unit.upper()])
  out[norm(html.unescape(suburb))]={"suburb":html.unescape(suburb),"house_median_aud":median,
     "house_sales_12m":int(num.replace(",","")),"market_period":market_period,
     "market_source":MARKET}
 return out
def request_matrix(rows):
 """Public OSRM demo data: no traffic / no peak / suburb centroid, not a promise."""
 coords=[PARRAMATTA]+[(r["lat"],r["lon"]) for r in rows]
 loc=";".join(f"{lon:.6f},{lat:.6f}" for lat,lon in coords)
 # Forward: Parramatta to suburb; reverse: suburb to Parramatta.
 output={}
 for label,options in [("outbound",f"sources=0&destinations={';'.join(str(i) for i in range(1,len(coords)))}"),
                       ("inbound",f"sources={';'.join(str(i) for i in range(1,len(coords)))}&destinations=0")]:
  url=ROUTE+loc+"?"+options+"&annotations=duration,distance"
  try:
   response=json.loads(get(url,limit=2500000))
   if response.get("code")!="Ok":raise RuntimeError(str(response.get("code")))
   values=response.get("durations",[])
   km=response.get("distances",[])
   for i,row in enumerate(rows):
    secs=values[0][i] if label=="outbound" else values[i][0]
    length=km[0][i] if label=="outbound" else km[i][0]
    output.setdefault(norm(row["suburb"]),{})[label]={
      "road_minutes_no_traffic":round(secs/60,1) if secs is not None else None,
      "road_km":round(length/1000,1) if length is not None else None}
  except Exception as e:
   print("ROUTE_CHECK_UNAVAILABLE",label,str(e)[:160])
  time.sleep(1.2)
 return output
def route_screen(row):
 bound=row.get("outbound",{}).get("road_minutes_no_traffic")
 inbound=row.get("inbound",{}).get("road_minutes_no_traffic")
 if bound is None or inbound is None:return "ROUTE_UNKNOWN"
 raw=max(bound,inbound)
 # Risk buffer is a screening assumption; NOT measured peak traffic!
 buffered=1.6*raw+15
 row["conservative_proxy_minutes"]=round(buffered,1)
 if buffered<=90:return "PROMISING_ROAD_PROXY__PEAK_UNVERIFIED"
 if raw<=90:return "BORDERLINE_ROAD_PROXY__RAIL_OR_PEAK_CHECK"
 return "ROAD_BASELINE_OVER_90__PUBLIC_TRANSPORT_CHECK"
def price_screen(row,property_places):
 median=row.get("house_median_aud")
 if row.get("house_median_quality")=="DISPUTED_PROVIDER":
  return "DISPUTED_PRICE_SOURCE__DO_NOT_ASSUME_AFFORDABLE"
 if row.get("house_median_quality")=="IMPLAUSIBLE":
  return "IMPLAUSIBLE_MARKET_DATA__DO_NOT_ASSUME_AFFORDABLE"
 if row.get("house_median_quality")=="3BED_SPECIFIC_OVER_BUDGET":
  return "THREE_BED_HOUSE_MEDIAN_OVER_950K__MANUAL_LISTINGS_ONLY"
 if row.get("house_median_quality")=="RARE_SUPPLY":
  return "LOW_3BED_SALES_AND_NO_CURRENT_STOCK__VERIFY"
 if median is None:
  return "ACTUAL_LISTING_LEAD_ONLY__SUBURB_MEDIAN_UNKNOWN" if norm(row["suburb"]) in property_places else "NO_PUBLISHED_SUBURB_MEDIAN"
 if median<=950000:
  if row["house_sales_12m"]<10:return "MEDIAN_UNDER_950K__LOW_SAMPLE"
  return "MEDIAN_UNDER_950K__HOUSE_3BED_2BATH_NOT_CONFIRMED"
 return "MEDIAN_OVER_950K__QUALIFYING_LISTING_POSSIBLE" if norm(row["suburb"]) in property_places else "MEDIAN_OVER_950K__LOWER_PRICED_LISTING_MAY_EXIST"
def run(refresh=False,route=True):
 geo=read_geo(get_cached("australian_postcodes.csv",POST,refresh,minlength=1000000))
 official=read_official(get_cached("nsw_localities_official_2026.csv",GEOG,refresh,minlength=200000))
 prices=read_prices(get_cached("sydney_house_medians_20261105.html",MARKET,refresh,minlength=150000))
 with (DATA/"watchlist.csv").open(newline="",encoding="utf8") as f:
  listings=list(csv.DictReader(f))
 observed={}
 for x in listings:
  name=norm(x["suburb"])
  if x.get("type","").casefold() in ("house","detached","duplex","villa","townhouse"):
   observed.setdefault(name,[]).append({
    "address":x["address"],"dwelling":x.get("type"),"beds":x.get("beds"),
    "bathrooms":x.get("bathrooms"),"guide_low":x.get("guide_low"),
    "guide_high":x.get("guide_high"),"status":x.get("status"),
    "link":x.get("url")})
 # FULL inventory: official NSW locality names with a known published postcode centroid within a broad 115km
 # geographic window; plus all Sydney median rows even when missing a centroid.
 inventory={}
 for key,name in official.items():
  location=geo.get(key)
  if not location:continue
  dist=haversine(PARRAMATTA,(location["lat"],location["lon"]))
  if dist>115:continue
  inventory[key]={"suburb":name,**location,"straight_line_km":round(dist,1),
       "official_locality_source":GEOG,"geocoding_status":"COMMUNITY_POSTCODE_CENTROID__NOT_PROPERTY"}
 for key,market in prices.items():
  location=geo.get(key)
  if key not in inventory:
   inventory[key]={"suburb":official.get(key,market["suburb"]),
                  **(location or {}),"official_locality_source":GEOG if key in official else "",
                  "geocoding_status":"COMMUNITY_POSTCODE_CENTROID__NOT_PROPERTY" if location else "NO_CENTROID"}
   if location:inventory[key]["straight_line_km"]=round(haversine(PARRAMATTA,(location["lat"],location["lon"])),1)
  inventory[key].update(market)
  inventory[key]["suburb"]=official.get(key,market["suburb"])
 checks=json.loads((DATA/"median_crosschecks.json").read_text()).get("rows",[])
 for check in checks:
  key=norm(check["suburb"])
  if key not in inventory:continue
  row=inventory[key]
  row["crosscheck_source"]=check["source_b"]
  row["crosscheck_house_median_aud"]=check.get("source_b_median")
  row["crosscheck_three_bed_house_median_aud"]=check.get("source_b_three_bed_median")
  row["market_crosscheck_issue"]=check["issue"]
  orig=row.get("house_median_aud")
  alt=check.get("source_b_median")
  if orig and alt and abs(orig-alt)/max(orig,alt)>.20:
   row["house_median_quality"]="DISPUTED_PROVIDER"
  elif orig is not None and orig<400000:
   row["house_median_quality"]="IMPLAUSIBLE"
  elif check["suburb"]=="Liverpool":
   row["house_median_quality"]="3BED_SPECIFIC_OVER_BUDGET"
  elif check["suburb"]=="Hillsdale":
   row["house_median_quality"]="RARE_SUPPLY"
  else:row["house_median_quality"]="PROVIDER_CORROBORATION_PRESENT"
 for key,properties in observed.items():
  if key not in inventory:
   location=geo.get(key)
   inventory[key]={"suburb":official.get(key,properties[0]["address"].split(",")[1].strip().split(" NSW")[0] if "," in properties[0]["address"] else key.title()),
                   **(location or {}),"official_locality_source":GEOG if key in official else "",
                   "geocoding_status":"COMMUNITY_POSTCODE_CENTROID__NOT_PROPERTY" if location else "NO_CENTROID"}
   if location:inventory[key]["straight_line_km"]=round(haversine(PARRAMATTA,(location["lat"],location["lon"])),1)
  inventory[key]["observed_house_and_townhouse_leads"]=properties
 # Route only financially interesting suburbs and existing property-lead suburbs.
 candidate_keys=set(k for k,r in inventory.items() if r.get("house_median_aud",1e99)<=950000)
 candidate_keys.update(observed)
 routing=[inventory[k] for k in sorted(candidate_keys) if "lat" in inventory[k]]
 route_results={}
 if route:
  # Public demonstration server limits. At most 32 locations per source+destination matrix pair.
  for i in range(0,len(routing),30):
   batch=routing[i:i+30]
   route_results.update(request_matrix(batch))
   print("ROUTED",min(i+30,len(routing)),"/",len(routing))
 else:
  cache=DATA/"discovery_road_routes_20261115.json"
  if cache.exists():route_results=json.loads(cache.read_text()).get("routes",{})
 if route_results:
  (DATA/"discovery_road_routes_20261115.json").write_text(json.dumps({"as_of":now(),"method":"OSRM no-traffic road routing to Parramatta centre, NOT peak traffic","source":ROUTE,"routes":route_results},indent=2)+"\n")
 for key,r in inventory.items():
  if r.get("house_median_aud") is not None and r["house_median_aud"]<400000:
   r.setdefault("house_median_quality","IMPLAUSIBLE")
  r.update(route_results.get(key,{}))
  r["commute_screen"]=route_screen(r)
  r["price_screen"]=price_screen(r,observed)
  r["within_90m_peak_verified"]=False
  r["eligible_3bed_2bath_detached_active_guide_verified"]=False
  r["observed_leads_count"]=len(observed.get(key,[]))
  r["government_locality_confirmed"]=bool(r.get("official_locality_source"))
  if "straight_line_km" not in r:r["straight_line_km"]=None
 # Auditable counts; do not claim pricing or peak-commute coverage for unpriced/route unknown.
 rows=sorted(inventory.values(),key=lambda r:(r.get("house_median_aud",10**12),r["suburb"]))
 affordable=[r for r in rows if r.get("house_median_aud",10**12)<=950000]
 reasonably_sampled=[r for r in affordable if r.get("house_sales_12m",0)>=10]
 opportunities=[r for r in rows if r["observed_leads_count"] and r not in affordable]
 shortlist=sorted({norm(r["suburb"]):r for r in affordable+opportunities}.values(),
   key=lambda r:(r["price_screen"].startswith("NO_"),r["commute_screen"]!="PROMISING_ROAD_PROXY__PEAK_UNVERIFIED",
      r.get("house_median_aud",100000000),r["suburb"]))
 coverage={"assembled":now(),"official_localities_total":len(official),
   "postcodes_with_geocoordinates":len(geo),"published_median_suburbs":len(prices),
   "geographic_and_market_universe":len(rows),
   "median_at_or_below_950k":len(affordable),
   "median_at_or_below_950k_sales_at_least_10":len(reasonably_sampled),
   "median_at_or_below_950k_small_sample":len(affordable)-len(reasonably_sampled),
   "price_median_conflicts_requiring_manual_check":sum(r.get("house_median_quality") in ("DISPUTED_PROVIDER","IMPLAUSIBLE","3BED_SPECIFIC_OVER_BUDGET","RARE_SUPPLY") for r in affordable),
   "median_affordable_geocoded_road_proxy_likely_count":sum(r["commute_screen"].startswith("PROMISING") for r in affordable),
   "known_property_lead_suburbs_above_median_cutoff_or_unpriced":len(opportunities),
   "suburbs_routed_using_no_traffic_car_model":sum(bool(r.get("outbound")) and bool(r.get("inbound")) for r in rows),
   "suburbs_proven_within_90min_peak_door_to_door":0,
   "excluded_from_hard_eligibility_due_to_no_verified_peak_commute":len(shortlist),
   "warnings":["This is not exhaustive CURRENT LISTING inventory: Domain API still unlicensed",
      "Suburb house median does not confirm an individual 3-bed, 2-bath detached house",
      "OSRM road times have NO TRAFFIC, no school dropoff, no door-to-door buffer validation",
      "Rail/bus may beat car; no suburb is definitively excluded solely by its car proxy",
      "Community postcode centroids are not property address coordinates",
      "Published Carto house medians conflict with some other provider series; sold comps needed"]}
 (DATA/"discovery_coverage.json").write_text(json.dumps(coverage,indent=2)+"\n")
 (DATA/"suburb_discovery_universe.json").write_text(json.dumps({"as_of":now(),"sources":dict(official=GEOG,
    geocoding=POST,medians=MARKET,routing=ROUTE),"rows":rows},indent=2)+"\n")
 cols=["suburb","house_median_aud","house_sales_12m","price_screen","house_median_quality","crosscheck_house_median_aud","crosscheck_three_bed_house_median_aud","market_crosscheck_issue","commute_screen",
        "outbound_minutes_no_traffic","inbound_minutes_no_traffic","conservative_proxy_minutes",
        "straight_line_km","observed_leads_count","within_90m_peak_verified",
        "eligible_3bed_2bath_detached_active_guide_verified","postcode","market_source"]
 with (DATA/"suburb_discovery_shortlist.csv").open("w",newline="",encoding="utf8") as f:
  writer=csv.DictWriter(f,fieldnames=cols);writer.writeheader()
  for r in shortlist:
   writer.writerow({**{k:r.get(k,"") for k in cols},
                   "outbound_minutes_no_traffic":r.get("outbound",{}).get("road_minutes_no_traffic",""),
                   "inbound_minutes_no_traffic":r.get("inbound",{}).get("road_minutes_no_traffic","")})
 print("COVERAGE",json.dumps(coverage,indent=2))
 print("NEW_SUBURBS_CANDIDATE",", ".join(r["suburb"] for r in affordable))
 print("OBSERVED_EXPENSIVE_MEDIAN",", ".join(r["suburb"] for r in opportunities))
 return coverage,rows,shortlist
def money(value):
 return "n/a" if value is None else "$"+f"{int(value):,}"
def E(value):return html.escape(str(value),quote=True)
def report():
 path=DATA/"suburb_discovery_universe.json"
 coverage=json.loads((DATA/"discovery_coverage.json").read_text())
 rows=json.loads(path.read_text())["rows"]
 shortlistkeys={norm(r["suburb"]) for r in csv.DictReader((DATA/"suburb_discovery_shortlist.csv").open())}
 shortlist=[x for x in rows if norm(x["suburb"]) in shortlistkeys]
 shortlist.sort(key=lambda r:(
   not r["price_screen"].startswith("MEDIAN_UNDER"),
   r["commute_screen"]!="PROMISING_ROAD_PROXY__PEAK_UNVERIFIED",
   r.get("house_median_aud",10000000),r["suburb"]))
 css="body{font-family:system-ui,sans-serif;background:#f6f8fa;color:#15212d;margin:24px auto;max-width:1500px;padding:0 18px}section{padding:16px;background:white;border-radius:12px;margin:18px 0;border:1px solid #ddd;overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-bottom:1px solid #eee;padding:8px;white-space:nowrap;text-align:left}a{color:#1450a0}.warning{background:#fff5e0;padding:12px;border-radius:6px}.chip{background:#eef1f6;padding:10px;display:inline-block;margin:4px;border-radius:8px}.muted{color:#536474;font-size:13px}.ok{color:#12692d}.maybe{color:#835e09}.fail{color:#a22a2a}"
 text=["<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Sydney-Wide House Discovery</title><style>"+css+"</style></head><body>","<h1>Sydney-wide search: $950k detached houses and 90-minute Parramatta commute</h1>"]
 text.append("<p>Sources: <a href='"+MARKET+"'>12-month Sydney house medians (publisher-dated)</a> · <a href='"+GEOG+"'>official NSW localities (Geoscape)</a> · <a href='"+POST+"'>community postcode coordinates</a> · <a href='https://routing.openstreetmap.de/about.html'>OSRM OpenStreetMap, no traffic</a></p>")
 for caption,value in [("Official NSW localities",coverage["official_localities_total"]),("Sydney price-median observations",coverage["published_median_suburbs"]),("Median ≤$950k",coverage["median_at_or_below_950k"]),("Of those ≥10 sales",coverage["median_at_or_below_950k_sales_at_least_10"]),("Other observed lead suburbs",coverage["known_property_lead_suburbs_above_median_cutoff_or_unpriced"]),("Proven peak 90min commutes",coverage["suburbs_proven_within_90min_peak_door_to_door"])]:
  text.append("<span class='chip'><strong>"+str(value)+"</strong> "+E(caption)+"</span>")
 text.append("<p class='warning'><b>NO verified suburb-wide 90-minute peak-hour commute proof yet.</b> The driving screen uses OpenStreetMap shortest no-traffic routes between suburb postcode centroids and central Parramatta. The conservative 1.6x +15min adjustment is only a modelling assumption, not observed peak traffic. Bus/train may be faster; all homes need address-to-work peak departure/return verification. A suburb median is not proof a legal 3-bed/2-bath detached house is currently available. Listing prices and statuses must be confirmed with the agent.</p>")
 text.append("<section><h2>Why Jordan Springs was missed</h2><p>The original system had a hand-entered list and a Liverpool-only market source; it did not discover the full suburb universe. Further, Jordan Springs itself has a 12-month house median near $1.13m (169 sales), so a simple median ≤$950k rule still would miss its individual affordable houses. We now combine ALL published Sydney medians with separately observed listing leads and never use median as a hard exclusion.</p></section>")
 text.append("<section><h2>Price and travel screening — all qualifying median suburbs plus current known property leads</h2><p class='muted'>Price source disagreements must be investigated. Very small samples or unusually low medians (for example land-dominated suburbs) do not establish typical detached-house affordability.</p>")
 text.append("<table><thead><tr><th>Suburb</th><th>Median HOUSE (12m)</th><th>House sales</th><th>Price interpretation</th><th>Second provider / 3-bed*</th><th>AM suburb→Parramatta*</th><th>PM Parramatta→suburb*</th><th>1.6x+15 proxy</th><th>Commute screen</th><th>Observed listing leads</th><th>Action</th></tr></thead><tbody>")
 for r in shortlist:
  med=r.get("house_median_aud")
  link="https://www.google.com/search?q="+urllib.parse.quote(r["suburb"]+" NSW three bedroom two bathroom detached house under $950,000 for sale")
  inb=r.get("inbound",{}).get("road_minutes_no_traffic")
  outb=r.get("outbound",{}).get("road_minutes_no_traffic")
  proxy=r.get("conservative_proxy_minutes")
  cls="ok" if r["commute_screen"].startswith("PROMISING") else "maybe"
  text.append("<tr><td>"+E(r["suburb"])+"</td><td>"+money(med)+"</td><td>"+E(r.get("house_sales_12m","?"))+"</td><td>"+E(r["price_screen"])+"</td><td>"+(E(money(r.get("crosscheck_three_bed_house_median_aud") or r.get("crosscheck_house_median_aud")))+" <a href='"+E(r.get("crosscheck_source") or MARKET)+"'>src</a>" if r.get("crosscheck_source") else "Not yet checked")+"</td><td>"+(E(inb)+" min" if inb is not None else "Not routed")+"</td><td>"+(E(outb)+" min" if outb is not None else "Not routed")+"</td><td>"+(E(proxy)+" min" if proxy is not None else "Unknown")+"</td><td class='"+cls+"'>"+E(r["commute_screen"])+"</td><td>"+str(r["observed_leads_count"])+"</td><td><a href='"+link+"' target='_blank' rel='noopener'>Manual listing review</a></td></tr>")
 text.append("</tbody></table><p class='muted'>* No-traffic road-route centroid estimates; NOT verified door-to-door travel times. Public transport might be faster. To decide a property, use <a href='https://transportnsw.info/trip'>TfNSW Trip Planner</a> and a peak-time car routing check. Historic pub median may not match other providers due to market sample/methods.</p></section>")
 text.append("<section><h2>Price source disagreements requiring caution</h2><p>The broad market prices are a discovery index, not reliable purchase eligibility. Directly checked Bringelly ($744k versus $3.6m), Menangle Park ($838k versus $1.25m), Macquarie Park ($745k versus $972.5k), Liverpool (3-bedroom house $1.04m), and Hillsdale (very few three-bedroom sales). These are marked disputed or rare-supply; investigate settled 3-bedroom house sales before calling them affordable. Source and issue are saved in <code>data/median_crosschecks.json</code>.</p></section>")
 text.append("<section><h2>Coverage and exclusions: full discovery inventory</h2><p>Data file <code>data/suburb_discovery_universe.json</code> contains "+str(coverage["geographic_and_market_universe"])+" locality/market entries, including higher-median suburbs and suburbs with no published market price. The report deliberately shows only the financially interesting shortlists, but <b>keeps expensive-median suburbs where a below-$950k listing may exist</b>. The scan is a research lead generator, not a licensed end-to-end listing feed.</p><p>Read <code>data/discovery_coverage.json</code> for exact date, source coverage, missing markets and sample counts.</p><p>Official suburb boundary/source attribution: Incorporates or developed using Administrative Boundaries © Geoscape Australia, licensed by the Commonwealth of Australia under CC BY 4.0, via publicdata.au.</p></section>")
 text.append("</body></html>")
 result=ROOT/"reports"/"sydney_wide_discovery.html";result.write_text("\n".join(text),encoding="utf8")
 print("WIDE_REPORT",result,"rows",len(shortlist))
def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--refresh",action="store_true",help="Refresh aggregate publication + geocodes once")
 parser.add_argument("--no-routes",action="store_true",help="Reuse validated no-traffic route results or leave unknown")
 parser.add_argument("--report-only",action="store_true")
 args=parser.parse_args()
 if not args.report_only:
  coverage,rows,shortlist=run(refresh=args.refresh,route=not args.no_routes)
  # Include all discoverable affordable-median suburbs AND suburbs with known house leads in existing official crime monitoring.
  cfgp=ROOT/"config.json";cfg=json.loads(cfgp.read_text())
  added=sorted({r["suburb"] for r in shortlist}-set(cfg["suburbs"]))
  cfg["suburbs"]=list(dict.fromkeys(cfg["suburbs"]+added))
  cfg["suburb_discovery"]={"source_snapshot":"Published 12-month Carto house median (date stored on every suburb row)","all_published_suburbs":coverage["published_median_suburbs"],
    "affordable_median_suburbs":coverage["median_at_or_below_950k"],
    "peak_90min_commutes_verified":0,
    "new_suburbs_added":added,"last_discovery":now(),
    "comment":"Median-priced and observed-lead suburbs included for research, NOT certified active listings or 90-min peak trip."}
  cfgp.write_text(json.dumps(cfg,indent=2)+"\n")
  print("DISCOVERED_ADDED",len(added),added)
 report()
if __name__=="__main__":main()
