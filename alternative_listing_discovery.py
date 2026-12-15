#!/usr/bin/env python3
"""Multi-source buyer listing discovery, evidence-first.

Inputs: (1) individually reviewed public search-index observations (manual
snapshot, NEVER a licensed or live full-market feed);
(2) owner-submitted authorised listing-alert or agency-feed export JSON dropped
into data/authorized_feed_drops (requires an approved provider subscription).
Only normalized property facts survive; never saves tracking/unsubscribe links.
Actual availability, legality, title, transport and asking price remain unverified.
"""
import datetime,html,json,pathlib,re,urllib.parse
from zoneinfo import ZoneInfo
from property_policy import kind,budget_status,POLICY,OWNER_SEARCH_POLICY
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
OUT=DATA/"alternative_listing_discovery_current.json"
HTML=ROOT/"reports"/"alternative_listing_discovery.html"
DROP=DATA/"authorized_listing_drops"
SRC=DATA/"alternate_portal_observations_20261117.json"
TZ=ZoneInfo("Australia/Sydney")
ALLOWED_SOURCE_DOMAINS={"homely.com.au","view.com.au","propertynow.com.au",
 "soho.com.au","sohoapp.com","homes.com.au","realty.com.au","listit.com.au",
 "property.com.au","onthehouse.com.au","propertywhispers.com.au","quietlistings.com.au","realestate.com.au","domain.com.au","aussie.com.au","regencyre.com.au","agiuspropertygroup.com.au","ljhooker.com.au","harcourts.net","starrpartners.com.au"} # Incoming user-provided sources only
def esc(x):return html.escape(str(x),quote=True)
def link(url,label):
 if isinstance(url,str) and re.fullmatch(r"[A-Za-z0-9_-]+\.html",url):
  return "<a href='"+esc(url)+"'>"+esc(label)+"</a>"
 try:
  u=urllib.parse.urlparse(url)
  if u.scheme=="https" and u.hostname:
   return "<a href='"+esc(url)+"' target='_blank' rel='noopener noreferrer'>"+esc(label)+"</a>"
 except (ValueError,TypeError):pass
 return esc(label)
def compact_date(s):
 try:return datetime.date.fromisoformat(str(s)[:10])
 except ValueError:return None
def clean_observation(o,source="reviewed_web_index"):
 addr=" ".join(str(o.get("address") or "").split())
 if not re.fullmatch(r".{4,125},\s*[^,]+\s+NSW\s+\d{4}",addr,re.I):return None
 url=o.get("exact_listing_url") or o.get("source_url") or ""
 try:u=urllib.parse.urlparse(url)
 except (ValueError,TypeError):return None
 if u.scheme!="https" or not u.hostname:return None
 host=u.hostname.lower().removeprefix("www.")
 if not (host in ALLOWED_SOURCE_DOMAINS or any(host.endswith("."+good) for good in ALLOWED_SOURCE_DOMAINS)) and source!="approved_agency_feed":return None
 beds=int(o.get("beds") or 0);baths=int(o.get("bathrooms") or 0)
 def price(x):
  if x is None or str(x).strip()=="":return None
  try:return int(float(str(x).replace("$","").replace(",","")))
  except ValueError:return None
 low,high=price(o.get("low")),price(o.get("high"))
 if (low is not None and low<=0) or (high is not None and high<=0):return None
 status=str(o.get("status") or "STATUS_UNVERIFIED")[:65].upper()
 typ=str(o.get("type") or "Unknown")[:30]
 checked=compact_date(o.get("checked_on"))
 age=(datetime.datetime.now(TZ).date()-checked).days if checked else None
 if age is None or age>14:verification="STALE_SOURCE_RECHECK"
 elif any(x in status for x in ("SOLD","WITHDRAWN","UNDER_OFFER","UNDER CONTRACT","UNDER_CONTRACT")):verification="NOT_ACTIVE_ON_SOURCE"
 elif "PRICE_GUIDE_CONFLICT" in status:verification="HOLD_SOURCE_CONFLICT_OR_MAIN_DWELLING_NOT_2_BATH"
 elif low is None or high is None:verification="PRICE_UNKNOWN"
 elif (high<=OWNER_SEARCH_POLICY["max_purchase_price_aud"] and high>=low
       and beds>=OWNER_SEARCH_POLICY["minimum_layout"][0]
       and baths>=OWNER_SEARCH_POLICY["minimum_layout"][1]
       and int(o.get("parking") or 0)>=OWNER_SEARCH_POLICY["minimum_layout"][2]
       and kind({"type":typ}) in POLICY):
  target=kind({"type":typ})
  verification={"House":"ADVERTISED_HOUSE_FITS_BUDGET__NOT_CURRENT_AGENT_VERIFIED",
   "Townhouse":"SECOND_TIER_TOWNHOUSE__TITLE_FEES_UNKNOWN",
   "Apartment":"THIRD_TIER_APARTMENT__TITLE_FEES_UNKNOWN"}[target]
 else:verification="NOT_PRIMARY_BUDGET_OR_LAYOUT_FIT"
 return {"address":addr,"suburb":re.search(r",\s*([^,]+)\s+NSW\s+\d{4}$",addr,re.I).group(1),
  "beds":beds,"bathrooms":baths,"parking":o.get("parking"),"type":typ,
  "guide_low":low,"guide_high":high,"land_m2":o.get("land_m2"),"status":status,
  "source_url":url,"search_page_url":o.get("source_url",url),
  "source_name":str(o.get("source_name") or "Authorised listing alert")[:85],
  "observed_on":str(o.get("checked_on") or "")[:10],"source_age_days":age,
  "source_kind":source,"screening":verification,"risk_notes":str(o.get("notes") or "")[:350],
  "availability_verified_by_agent":False,"title_verified":False,"peak_60min_verified":False,
  "strata_levy_quarterly":o.get("strata_levy_quarterly"),
  "council_rates_quarterly":o.get("council_rates_quarterly"),
  "water_rates_quarterly":o.get("water_rates_quarterly")}
def ingest():
 raw=json.loads(SRC.read_text()) if SRC.exists() else {"rows":[]}
 checks=json.loads((DATA/"alternative_listing_crosschecks_20261117.json").read_text()) if (DATA/"alternative_listing_crosschecks_20261117.json").exists() else {"entries":[]}
 updates={x["address"].casefold():x for x in checks.get("entries",[])}
 enriched=[]
 for row in raw.get("rows",[]):
  r=dict(row)
  update=updates.get(r["address"].casefold())
  if update:
   for field in ("type","low","high","status"):r[field]=update[field]
   r["notes"]=(str(row.get("notes") or "")+"; AGENT/DIRECT LISTING CROSSCHECK: "+update["notes"])[:500]
   r["exact_listing_url"]=update["source"]
   r["source_name"]="Individual published sale listing (crosschecked)"
  enriched.append(r)
 # Owner-directed dated one-off individual listing review is separate from
 # claims of a licensed bulk feed.
 reviewed=DATA/"individually_reviewed_listing_observations_current.json"
 reviewed_rows=json.loads(reviewed.read_text()).get("rows",[]) if reviewed.exists() else []
 evidence=[x for x in (clean_observation(x) for x in enriched) if x]
 evidence.extend(x for x in (clean_observation(r,source="reviewed_web_index") for r in reviewed_rows) if x)
 registered=0
 if DROP.exists():
  for p in sorted(DROP.glob("*.json"))[:200]:
   if not p.is_file() or p.stat().st_size>1000000:continue
   doc=json.loads(p.read_text())
   if doc.get("permission")!="OWNER_AUTHORIZED_FIRST_PARTY_ALERT_OR_AGENT_FEED":continue
   for row in doc.get("listings",[])[:1500]:
    source="approved_agency_feed" if doc.get("source_type")=="approved_agency_feed" else "owner_alert"
    item=clean_observation({**row,"checked_on":row.get("checked_on") or doc.get("received_on")},source=source)
    if item:evidence.append(item);registered+=1
 # Dedup by normalized address, preserve best corroborated evidence recency.
 latest={}
 for p in evidence:
  k=re.sub(r"[^a-z0-9]","",re.sub(r"\bnsw\b","",p["address"].casefold()))
  old=latest.get(k)
  if not old or str(p["observed_on"])>str(old["observed_on"]):latest[k]=p
 now=datetime.datetime.now(TZ).isoformat(timespec="seconds")
 rows=sorted(latest.values(),key=lambda a:(a["screening"]!="ADVERTISED_HOUSE_FITS_BUDGET__NOT_CURRENT_AGENT_VERIFIED",
   a["guide_high"] if a["guide_high"] is not None else 99999999,a["suburb"],a["address"]))
 stats={"generated":now,"observations":len(evidence),"deduplicated_properties":len(rows),
   "price_and_layout_screen_house":sum(x["screening"]=="ADVERTISED_HOUSE_FITS_BUDGET__NOT_CURRENT_AGENT_VERIFIED" for x in rows),
   "secondary_townhouse":sum(x["screening"]=="SECOND_TIER_TOWNHOUSE__TITLE_FEES_UNKNOWN" for x in rows),
   "third_tier_apartment":sum(x["screening"]=="THIRD_TIER_APARTMENT__TITLE_FEES_UNKNOWN" for x in rows),
   "unpriced":sum(x["screening"]=="PRICE_UNKNOWN" for x in rows),
   "owner_provided_new_feed_records":registered,"source_snapshot_as_of":raw.get("checked_on",""),
   "continuous_feed_authorized":False,
   "factual_status":"One-time public-search evidence + first-party owner-approved drops. Never call this complete live listing inventory."}
 OUT.write_text(json.dumps({"summary":stats,"rows":rows},indent=2)+"\n",encoding="utf8")
 return rows,stats
def html_report(rows,summary):
 css="body{max-width:1350px;margin:22px auto;padding:14px;background:#f6f8fb;color:#29394a;font:14px/1.5 system-ui,sans-serif}section,header{border:1px solid #e0e6f0;border-radius:11px;padding:18px;margin-bottom:16px;background:white}table{border-collapse:collapse;width:100%;font-size:13px}td,th{padding:8px;border-bottom:1px solid #e1e6ef;text-align:left;vertical-align:top}h1{font-size:24px}h2{font-size:18px}a{color:#1b5cac}.warning{background:#fff7e7;border-left:3px solid #bc8730;padding:12px}"
 out=["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Multi-source Sydney property discovery</title><style>"+css+"</style></head><body>"]
 out.append("<header><h1>Wider Sydney listing discovery — houses and townhouses first</h1><p>Source snapshot "+esc(summary["source_snapshot_as_of"])+". "+str(summary["deduplicated_properties"])+" researched property mentions beyond the old hand-selected suburbs. "+str(summary["price_and_layout_screen_house"])+" fit the <b>advertised</b> 3+bed / 2+bath and upper guide ≤$1,000,000 rules; none is currently verified by a selling agent or cleared for purchase.</p>")
 out.append("<p class='warning'><b>Not a complete live inventory.</b> Alternative portal public search results are an individually researched snapshot, not a live feed or licensed API. Listing pages may change price, be withdrawn or classify duplexes as houses. Further validation: 60-min peak commute, genuine legal detached Torrens title, strata/community fees, flood/schools and agent status.</p></header>")
 out.append("<section><h2>Properties and source links</h2><table><tr><th>Property</th><th>Advertised</th><th>Guide</th><th>Evidence</th><th>Limitations</th></tr>")
 for x in rows:
  gu=("$"+f'{x["guide_low"]:,}'+"–$"+f'{x["guide_high"]:,}') if x["guide_low"] and x["guide_high"] else "Contact agent — price UNKNOWN"
  out.append("<tr><td>"+link(x["source_url"],x["address"])+"</td><td>"+esc(x["type"])+" · "+str(x["beds"])+"/"+str(x["bathrooms"])+"/"+esc(x["parking"])+"</td><td>"+gu+"</td><td>"+esc(x["screening"])+"<p>"+link(x["search_page_url"],"Search page")+"</p></td><td>"+esc(x["risk_notes"])+"</td></tr>")
 out.append("</table></section>")
 out.append("<section><h2>Broader recurring discovery when an authorized search API is connected</h2><p>The "+link("search_index_discovery.html","Tavily indexed web-search search report")+" can check up to 60 official NSW locality/observed lead areas each weekly run without crawling property portals. Free search tier offers 1,000 credits/month with no card. <strong>Not connected today:</strong> the user must provide an API key; search results are only links, NOT live property certificates.</p></section>")
 out.append("<section><h2>More legitimate, ongoing discovery channels</h2><p>"+link("https://www.homely.com.au/app","Homely instant/daily listing alerts")+" · "+link("https://view.com.au/account/settings/notification/","View saved-search email notifications")+" · "+link("https://www.domain.com.au/property-alerts","Domain official alerts")+" · "+link("https://help.realestate.com.au/hc/en-us/articles/115005323287-How-to-save-searches-and-get-property-alerts","REA official new-property email alerts")+"</p><p>For automated importing, owner-authorised listing-alert or agency-feed exports may be dropped as JSON into <code>data/authorized_listing_drops/</code>. Nothing here licenses bulk scraping from these sites. Configuring actual first-party subscriptions and an authorised Gmail → Mac delivery path remains an access/setup step.</p></section></body></html>")
 HTML.write_text("\n".join(out),encoding="utf8")
 print("ALTERNATIVE_DISCOVERY_REPORT",HTML,"sources",summary["deduplicated_properties"])
def main():
 rows,summary=ingest()
 html_report(rows,summary)
 print("ALTERNATIVE_LISTING_STATS",json.dumps(summary,indent=2))
if __name__=="__main__":main()
