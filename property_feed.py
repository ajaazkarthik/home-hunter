#!/usr/bin/env python3
"""Property-first lead queue from owner-authorized alert emails and researched property pages.

Not an exhaustive live listings feed. Do not infer legal
detached title or <=90-minute peak commute from portal category or no-traffic routes.
"""
import csv,datetime,html,json,pathlib,re,urllib.parse
from collections import Counter
from zoneinfo import ZoneInfo
from property_policy import budget_status,kind,family_fit_status,annual_outgoings
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
REPORT=ROOT/"reports"/"property_first_shortlist.html"
def now():return datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds")
def getjson(name,default=None):
 p=DATA/name
 return json.loads(p.read_text(encoding="utf8")) if p.exists() else ({} if default is None else default)
from listing_facts import address_key as norm, price_parse
def money(n):
 try:return "$"+f"{float(n):,.0f}"
 except (TypeError,ValueError):return "Unpriced"
def E(s):return html.escape(str(s),quote=True)
def link(url,label):
 if not url or (not url.startswith("https://") and not re.fullmatch(r"[A-Za-z0-9_-]+\.html",url)):return E(label)
 return "<a href='"+E(url)+"' target='_blank' rel='noopener noreferrer'>"+E(label)+"</a>"
def parse_alert(x):
 addr=x["address"].strip()
 unit=re.search(r"^(?:LOT\s+)?\d+[a-z]?\s*/",addr,re.I)
 status="UNVERIFIED_HOUSE_ALERT__UNIT_PREFIX_TITLE_CAUTION" if unit else "UNVERIFIED_HOUSE_ALERT"
 guide=x.get("price_text","")
 price_kind="AUCTION_OR_NONBINDING_GUIDE" if re.search(r"auction|opening bid|high \$",guide,re.I) else "ADVERTISED_GUIDE_UNVERIFIED"
 low=x.get("guide_low")
 high=x.get("guide_high")
 if price_kind=="AUCTION_OR_NONBINDING_GUIDE":
  high=None # Auction can exceed quoted estimate; do not interpret as upper cap.
 return {
  "address":addr, "suburb":re.sub(r"\s+(?:NSW\s+)?\d{4}$","",addr.split(",")[-1].strip(),flags=re.I),
  "type":x.get("reported_type","Unknown"), "beds":str(x.get("beds") or ""),"bathrooms":str(x.get("bathrooms") or ""),
  "parking":str(x.get("parking") or ""),"guide_low":str(low or ""),"guide_high":str(high or ""),
  "status":status,"listing_url":"","sources":["Owner's REA saved search alert"],
  "first_party_alert_id":x.get("source_email_id",""),"alert_date":x.get("source_email_ts",""),
  "price_kind":price_kind,"price_text":guide,
  "confidence":"EMAIL_ONLY__PROPERTY_TYPE_AND_AVAILABILITY_UNVERIFIED","research_date":x.get("source_email_ts",""),
  "risk_notes":"Listing title/legal nature and availability have not been checked",
  "from_alert":True
 }
def note(x):
 row={
  "address":x["address"],"suburb":x["suburb"],"type":x["type"],
  "beds":str(x["bedrooms"]),"bathrooms":str(x["bathrooms"]),
  "parking":str(x.get("parking") or ""),"guide_low":str(x.get("low") or ""),
  "guide_high":str(x.get("high") or ""),"status":x["status"],
  "listing_url":x["listing_url"],"sources":[x["listing_url"]]+([x["listing_source"]] if x.get("listing_source") else []),
  "risk_notes":x["notes"],"confidence":"PUBLIC_LISTING_RESEARCH__NO_AGENT_CONFIRMATION",
   "price_text":"","research_date":getjson("verified_property_observations_20261115.json").get("checked_on",""),
  "price_kind":"AUCTION_OR_NONBINDING_GUIDE" if ("AUCTION_GUIDE" in x["status"] or "AUCTION_" in x["status"] or "OPENING_BID" in x["status"]) else "ADVERTISED_GUIDE_UNVERIFIED",
  "land_m2":x.get("land_m2"),"from_alert":False
 }
 return row
def old_watchlist(x):
 # Existing property investigations. Exact sources and title evidence remain unverified.
 return {
  "address":x["address"],"suburb":x["suburb"],"type":x["type"],"beds":x.get("beds",""),
  "bathrooms":x.get("bathrooms",""),"parking":x.get("parking",""),
  "guide_low":x.get("guide_low",""),"guide_high":x.get("guide_high",""),
  "status":x.get("status",""),"listing_url":x.get("url",""),
  "sources":[x["url"]] if x.get("url","").startswith("https://") else [],
  "risk_notes":x.get("property_priority","")+"; "+x.get("flood_risk_status",""),
  "confidence":"EXISTING_WATCHLIST__ORIGINALLY_UNVERIFIED","research_date":x.get("seen",""),
  "strata_levy_quarterly":x.get("strata_levy_quarterly",""),
  "council_rates_quarterly":x.get("council_rates_quarterly",""),
  "water_rates_quarterly":x.get("water_rates_quarterly",""),
  "title_ref":x.get("title_ref",""),"title_type":x.get("title_type",""),
  "from_alert":False
 }
def score(row):
 category=kind(row)
 status=row.get("status","").upper()
 kind_score={"House":0,"Townhouse":1,"Apartment":2,"Unknown":3}.get(category,4)
 blocked=any(x in status for x in ("SOLD","UNDER_OFFER","UNDER OFFER","WITHDRAWN","OFFMARKET","OFF_MARKET","DEPOSIT_TAKEN"))
 budget=budget_status(row)
 over=budget.startswith("REJECT")
 priced=budget.startswith("BUDGET PASS")
 issue=not priced or row.get("price_kind")=="AUCTION_OR_NONBINDING_GUIDE"
 # legal title is still unverified even if marketed as a House.
 return (blocked,over,kind_score,issue,0 if row.get("confidence","").startswith("PUBLIC") else 1,
         float(row.get("guide_high") or 99999999),row.get("address",""))
def source_age_days(row):
 date=(row.get("research_date") or row.get("alert_date") or "").strip()[:10]
 try:
  return (datetime.datetime.now(ZoneInfo("Australia/Sydney")).date()-datetime.date.fromisoformat(date)).days
 except ValueError:return None

def classify(row):
 typ=kind(row)
 from property_policy import ACTIVE_TYPES
 if typ!="Unknown" and typ not in ACTIVE_TYPES:return "OUTSIDE CURRENT HOUSE/TOWNHOUSE SCOPE"
 status=row.get("status","").upper()
 if any(x in status for x in ("SOLD","UNDER_OFFER","UNDER OFFER","WITHDRAWN","DEPOSIT_TAKEN","OFFMARKET","OFF_MARKET")):
  return "INACTIVE / UNDER OFFER / NOT CERTIFIED"
 if re.search(r"AUCTION_OR_NONBINDING",row.get("price_kind","")):
  return "AUCTION / NON-BINDING PRICE — NOT UNDER CAP CONFIRMED"
 if row.get("price_kind")=="CONFLICTING_ADVERTISED_GUIDES":
  return "HOLD — CONFLICTING AGENT PRICE GUIDES"
 if row.get("government_address_check")=="ADDRESS_MISSING_OR_AMBIGUOUS":
  return "HOLD — OFFICIAL NSW ADDRESS UNMATCHED; CONFIRM LEGAL ADDRESS/TITLE"
 if row.get("alternative_listing_screen")=="HOLD_SOURCE_CONFLICT_OR_MAIN_DWELLING_NOT_2_BATH":
  return "HOLD — PUBLISHED GUIDE CONFLICT OR MAIN HOUSE HAS ONE BATHROOM"
 if row.get("long_distance_commute_pre_screen"):
  return "COMMUTE FIRST — DISTANT REGION, PEAK <=90 MIN UNPROVEN"
 age=source_age_days(row)
 if age is None or age>14:
  return "STALE OR UNDATED LISTING EVIDENCE — RECHECK BEFORE SHORTLIST"
 budget=budget_status(row)
 if row.get("confidence","").startswith("EMAIL_ONLY"):
  if int(row.get("beds") or 0)<3 or int(row.get("bathrooms") or 0)<1:
   return "EMAIL REJECTED — BEDROOM/BATHROOM REQUIREMENT"
  try:
   high=float(row.get("guide_high") or 0)
  except ValueError:high=0
  from property_policy import POLICY
  cap=POLICY.get(typ,{"preferred":1000000})["preferred"]
  if not 0<high<=cap or row.get("price_kind")=="AUCTION_OR_NONBINDING_GUIDE":
   return "EMAIL PRICE UNPROVEN OR OVER DWELLING CAP"
  if typ=="Townhouse" and budget.startswith("BUDGET PASS"):return "SECOND PREFERENCE — EMAIL TYPE REPORTED; TITLE / LEVIES REVIEW"
  if typ=="Apartment" and budget.startswith("BUDGET PASS"):return "THIRD PREFERENCE — EMAIL TYPE REPORTED; $1M HARD CAP"
  if re.match(r"^(?:LOT\s+)?\d+[A-Za-z]?\s*/",row["address"]):
   return "EMAIL LOW-PRICE LEAD — UNIT/STRATA/TOWNHOUSE RISK"
  return "EMAIL STREET-ADDRESS LEAD — HOUSE TITLE UNKNOWN"
 if budget.startswith("REJECT"):return "PRICE / LAYOUT EXCLUDED: "+budget
 if budget.startswith("EXCEPTION"):return "HOUSE GUIDE OVER PREFERRED BUDGET — ON HOLD"
 if budget.startswith("PENDING") or budget.startswith("REVIEW"):return "PRICE OR TITLE REVIEW: "+budget
 if typ=="Townhouse":return "SECOND PREFERENCE — TITLE / LEVIES REVIEW"
 if typ=="Apartment":return "THIRD PREFERENCE — $1M HARD CAP"
 if typ=="House":
  return "HOUSE UNDER $1M GUIDE — TORRENS TITLE NOT VERIFIED"
 return "UNCLASSIFIED"
def build():
 alert=getjson("rea_saved_search_alerts_latest.json").get("candidates",[])
 notes=getjson("verified_property_observations_20261115.json").get("rows",[])
 with (DATA/"watchlist.csv").open(newline="",encoding="utf8") as f:
  watch=list(csv.DictReader(f))
 props={}
 for x in watch:props[norm(x["address"])]=old_watchlist(x)
 for x in alert:
  key=norm(x["address"]);new=parse_alert(x)
  if key not in props:props[key]=new
  else:
   props[key]["from_alert"]=True
   props[key]["first_party_alert_id"]=x.get("source_email_id","")
   props[key]["alert_date"]=x.get("source_email_ts","")
 # Independently checked advertised property type and status override email portal category.
 for x in notes:
  key=norm(x["address"]);new=note(x)
  if key in props:
   old=props[key]
   new["from_alert"]=bool(old.get("from_alert"))
   new["first_party_alert_id"]=old.get("first_party_alert_id","")
   new["alert_date"]=old.get("alert_date","")
   for field in ("strata_levy_quarterly","council_rates_quarterly","water_rates_quarterly","title_ref","title_type"):
    if old.get(field):new[field]=old[field]
  props[key]=new
 # Independently researched search-index discoveries and (where authorised)
 # incoming first-party portal / agency feed exports. No bulk-site crawling.
 other=getjson("alternative_listing_discovery_current.json")
 for a in other.get("rows",[]):
  key=norm(a["address"])
  if not key:continue
  new={
   "address":a["address"],"suburb":a["suburb"],"type":a["type"],
   "beds":str(a["beds"]),"bathrooms":str(a["bathrooms"]),
   "parking":str(a["parking"] or ""), "guide_low":str(a["guide_low"] or ""),
   "guide_high":str(a["guide_high"] or ""), "status":a["status"],
   "listing_url":a["source_url"],
   "sources":[a["source_url"]]+([a["search_page_url"]] if a["search_page_url"]!=a["source_url"] else []),
   "research_date":a["observed_on"],
   "risk_notes":"Alternative listing research only — agent status not verified. "+a["risk_notes"],
   "confidence":"PUBLIC_ALTERNATIVE_LISTING_SEARCH__NOT_AGENT_VERIFIED",
   "from_alert":False,"price_kind":"ADVERTISED_GUIDE_UNVERIFIED",
   "alternative_listing_screen":a["screening"],
   "alternative_source_date":a["observed_on"],
   "land_m2":a.get("land_m2"),
   "strata_levy_quarterly":a.get("strata_levy_quarterly"),
   "council_rates_quarterly":a.get("council_rates_quarterly"),
   "water_rates_quarterly":a.get("water_rates_quarterly"),
  }
  if a["suburb"].casefold() in ("dapto","berkeley","port kembla"):
   new["risk_notes"]+="; FARTHER REGION: verified real peak-hour Parramatta commute could exceed 90 min. HOLD geographically."
   new["long_distance_commute_pre_screen"]=True
  if key not in props:
   props[key]=new
  else:
   old=props[key]
   old["sources"]=list(dict.fromkeys(old.get("sources",[])+new["sources"]))
   old["alternative_listing_screen"]=a["screening"]
   old["alternative_source_date"]=a["observed_on"]
   # Email alerts omit the literal NSW before postcode; canonicalize an
   # independently confirmed address for official NSW spatial matching.
   if " NSW " not in old["address"] and " NSW " in a["address"]:
    old["address"]=a["address"]
    old["suburb"]=a["suburb"]
   if new.get("long_distance_commute_pre_screen"):old["long_distance_commute_pre_screen"]=True
   old["risk_notes"]=old.get("risk_notes","")+"; Alt portal: "+a["risk_notes"]
   for fee_field in ("strata_levy_quarterly","council_rates_quarterly","water_rates_quarterly"):
    if a.get(fee_field) and not old.get(fee_field):old[fee_field]=a[fee_field]
   # Newer public listing research may complete an EMAIL_ONLY unknown dwelling,
   # but must NEVER overwrite independent checked sold/held/auction decisions.
   blocked_terms=("SOLD","OFF_MARKET","OFFMARKET","UNDER_OFFER","UNDER OFFER","AUCTION","CONFLICT")
   can_enrich=(old.get("confidence","").startswith("EMAIL_ONLY") and
               not any(z in str(old.get("status","")).upper() for z in blocked_terms))
   if can_enrich:
    for field in ("type","beds","bathrooms","parking","guide_low","guide_high","listing_url"):
     if new.get(field):old[field]=new[field]
    old["confidence"]="MULTISOURCE_EMAIL_AND_PORTAL_RESEARCH__NOT_AGENT_VERIFIED"
    old["research_date"]=a["observed_on"]
    old["status"]=new["status"] if "CONFLICT" in new["status"] else "ADVERTISED_FOR_SALE__NOT_AGENT_CONFIRMED"
 # Source-linked crosschecks correct stale/incorrect portal "House" classifications
 # without claiming the sites constitute live licensed bulk feeds.
 external=getjson("cross_source_evidence_20261117.json")
 for item in external.get("properties",[]):
  key=norm(item["address"])
  if key not in props:continue
  row=props[key]
  statuses={x["provider"]:x["status"] for x in item["provider_statuses"]}
  row["cross_source_review_on"]=external.get("collected_on","")
  row["cross_source_providers_checked"]=sorted(statuses)
  row["cross_source_provider_statuses"]=statuses
  row["cross_source_assessment_link"]="cross_source_assessment.html"
  row["research_date"]=external.get("collected_on",row.get("research_date",""))
  row["risk_notes"]=row.get("risk_notes","")+"; CROSS-SOURCE: "+"; ".join(item["warnings"])
  row["sources"]=list(dict.fromkeys(row.get("sources",[])+[x["source"] for x in item["provider_statuses"]]+[x["source"] for x in item["estimates"]]))
  if sum(v=="OFF_MARKET" for v in statuses.values())>=2:
   row["status"]="OFF_MARKET_CORROBORATED__AGENT_CONFIRM_BEFORE_RELIST"
  elif any("AUCTION" in v for v in statuses.values()):
   row["status"]="AUCTION_TERMS_CONFLICT__AGENT_VERIFY_PRICE"
   row["price_kind"]="AUCTION_OR_NONBINDING_GUIDE"
  elif item.get("guide_conflict"):
   row["status"]="CONFLICTING_ASKING_GUIDES__AGENT_WRITTEN_QUOTE_NEEDED"
   row["price_kind"]="CONFLICTING_ADVERTISED_GUIDES"
  # Confident advertised sale labels still require an agent confirmation,
  # especially for rented homes and unresolved title or engineering risks.
  row["corroborated_sale_ads_only"]=sum(v=="FOR_SALE" for v in statuses.values())>=2
 # Source-linked attached dwelling observations, explicit type and price, preserve pre-existing inactive/conflict holds.
 for item in getjson("attached_dwelling_evidence.json").get("rows",[]):
  k=norm(item["address"]);row=props.get(k)
  if not row:continue
  old_status=str(row.get("status","")).upper()
  if any(z in old_status for z in ("SOLD","OFF_MARKET","OFFMARKET","UNDER_OFFER","WITHDRAWN")):continue
  for field in ("type","beds","bathrooms","parking","guide_low","guide_high","listing_url"):
   row[field]=str(item[field]) if item.get(field) is not None else ""
  row["price_kind"]=item.get("price_kind","ADVERTISED_GUIDE_UNVERIFIED")
  row["research_date"]=item["checked_on"];row["confidence"]="PUBLIC_ATTACHED_DWELLING_RESEARCH__NOT_AGENT_VERIFIED"
  row["status"]="AUCTION_GUIDE_UNVERIFIED" if row["price_kind"]=="AUCTION_OR_NONBINDING_GUIDE" else "ADVERTISED_FOR_SALE__NOT_AGENT_CONFIRMED"
  row["risk_notes"]=str(row.get("risk_notes",""))+"; "+item["notes"]
  row["sources"]=list(dict.fromkeys(row.get("sources",[])+[item["listing_url"]]+item.get("sources",[])))
 # Explicit individually reviewed search observations: merge into the real feed before screening.
 for path in sorted((DATA/"reviewed_value_drops").glob("*.json")):
  doc=json.loads(path.read_text());day=doc.get("checked_on","")
  for item in doc.get("rows",[]):
   a=item.get("address","");k=norm(a);url=item.get("url","")
   if not re.fullmatch(r".+, .+ NSW [0-9]{4}",a) or not url.startswith("https://"):continue
   row=props.get(k)
   if row and str(row.get("research_date",""))[:10]>day:continue
   if row and any(z in str(row.get("status","")).upper() for z in ("SOLD","OFF_MARKET","OFFMARKET","UNDER_OFFER","WITHDRAWN","AUCTION","CONFLICT")) and not item.get("inactive"):continue
   if row is None:
    if not item.get("guide_high") or not item.get("beds"):continue
    row={"address":a,"suburb":a.split(", ")[-1].rsplit(" NSW ",1)[0],"status":"ADVERTISED_FOR_SALE__NOT_AGENT_CONFIRMED","sources":[],"risk_notes":"","from_alert":False,"price_kind":"ADVERTISED_GUIDE_UNVERIFIED"}
    props[k]=row
   for field in ("type","guide_low","guide_high","beds","bathrooms","parking","land_m2","year_built","strata_levy_quarterly","council_rates_quarterly","water_rates_quarterly"):
    if item.get(field) is not None:row[field]=str(item[field])
   row["listing_url"]=url;row["sources"]=list(dict.fromkeys(row.get("sources",[])+[url]+([item["fee_source"]] if item.get("fee_source") else [])))
   row["research_date"]=day;row["confidence"]="PUBLIC_REVIEWED_LISTING__NOT_AGENT_VERIFIED"
   row["risk_notes"]=row.get("risk_notes","")+"; "+item.get("notes","")
   if item.get("inactive"):row["status"]=item.get("inactive_status","SOLD_REVIEWED")
   if item.get("hold_reason"):
    row["alternative_listing_screen"]="HOLD_SOURCE_CONFLICT_OR_MAIN_DWELLING_NOT_2_BATH"
    row["risk_notes"]+="; "+item["hold_reason"]
 # NSW Government read-only geocoded parcel matching: independent of portals.
 official=getjson("nsw_official_parcels_current.json")
 for rec in official.get("properties",[]):
  key=norm(rec["address"])
  if key not in props:continue
  target=props[key]
  target["government_address_check"]=rec.get("verification","UNVERIFIED")
  target["government_checked_on"]=official.get("checked_on","")
  target["official_lotids"]=[l.get("lotidstring") for l in rec.get("cadastre_parcels",[])]
  target["official_parcel_areas_m2"]=[l.get("planlotarea") for l in rec.get("cadastre_parcels",[])]
  target["government_report_link"]="additional_research_sources.html"
  if rec.get("verification")=="ADDRESS_MISSING_OR_AMBIGUOUS":
   target["risk_notes"]=target.get("risk_notes","")+"; NSW official address-point did not match the advertised address; address/subdivision format requires registered-title check."
 rows=sorted(props.values(),key=score)
 for x in rows:
  x["property_type_screen"]=kind(x)
  x["budget_screen"]=budget_status(x)
  x["feed_screen"]=classify(x)
  x["full_peak_90_min_commute_verified"]=False
  x["legal_torrens_title_verified"]=False
  x["owner_purchase_ready"]=False
  x["price_upper_bound_real_offer_verified"]=False
  x["research_link"]=x.get("listing_url") or "https://www.google.com/search?q="+urllib.parse.quote(x["address"]+" NSW realestate for sale")
 note_date=getjson("verified_property_observations_20261115.json").get("checked_on")
 count=Counter(x["feed_screen"] for x in rows)
 snapshot=getjson("rea_saved_search_alerts_latest.json")
 last_alert=max((str(x.get("source_email_ts") or "") for x in alert),default="")
 summary={"generated":now(),"source_scope":"Owner REA saved-search alerts + other portal independently researched search observations + owner-approved agency feeds and existing notes; NOT all active listings",
          "alert_emails_imported":snapshot.get("email_messages_read",0),"last_alert_received":last_alert,
          "independent_page_check_date":getjson("verified_property_observations_20261115.json").get("checked_on",""),
          "alert_unique_addresses":len(alert),"verified_portal_notes":len(notes),
          "alternative_public_research_mentions":other.get("summary",{}).get("deduplicated_properties",0),
          "alternative_source_as_of":other.get("summary",{}).get("source_snapshot_as_of",""),
          "authorized_feed_import_count":other.get("summary",{}).get("owner_provided_new_feed_records",0),
          "existing_watchlist":len(watch),"deduplicated_all_property_references":len(rows),
          "house_prospects_not_ownership_certified":sum(x["feed_screen"].startswith("HOUSE UNDER $1M") for x in rows),
          "house_prospects_proven_90_min_peak":0,
          "class_counts":dict(count),
          "known_gaps":["No licensed REA or Domain bulk listings feed","No saved REA search account change: Mac resource governor refused new Chrome tab",
                        "Email alerts are previews of new-to-market homes, not every current listing, and owner account search criteria may be wrong",
                        "No unattended Gmail OAuth ingestion on Mac; connector-assisted import must be refreshed through authorised Gmail connection",
                        "Legal title, on-market status, current guide, flood/schools/strata and AM/PM peak travel require address checks"]}
 DATA.joinpath("property_first_candidates.json").write_text(json.dumps({"summary":summary,"rows":rows},indent=2)+"\n",encoding="utf8")
 return rows,summary
def render(rows,meta):
 css="body{font-family:system-ui,-apple-system,sans-serif;color:#253241;background:#f5f7fa;max-width:1500px;margin:0 auto;padding:24px}header,section{background:white;border:1px solid #e1e5ed;border-radius:10px;padding:18px;margin-bottom:18px}h1{font-size:24px}h2{font-size:18px}table{border-collapse:collapse;width:100%;font-size:13px}th,td{border-bottom:1px solid #ebedf2;text-align:left;vertical-align:top;padding:8px;min-width:70px}th{background:#f6f8fa}a{color:#245cb4}.muted{color:#546271;font-size:13px}.chip{display:inline-block;margin:5px;padding:9px;background:#f1f4f7;border-radius:6px}.status{font-size:12px;max-width:210px}.risk{font-size:12px;max-width:350px;white-space:normal}.warning{border-left:3px solid #b77d14;background:#fffaf0;padding:10px}.tip{font-size:12px;color:#526276}"
 out=["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>NSW property-first listings queue</title><style>"+css+"</style></head><body>"]
 out.append("<header><h1>Sydney property-first candidate finder · all dwelling types ≤$1,000,000</h1><p>Generated "+E(meta["generated"])+" · West Ryde–Meadowbank baseline · ≥3 bedrooms & ≥1 bathroom · 90 minutes to Parramatta max, both weekday peaks.</p>")
 for label,num in [("Alert-address candidates",meta["alert_unique_addresses"]),("Reviewed property pages",meta["verified_portal_notes"]),("Existing watchlist",meta["existing_watchlist"]),("All deduplicated references",meta["deduplicated_all_property_references"]),("Ownership-uncertified house prospects",meta["house_prospects_not_ownership_certified"])]:
  out.append("<span class='chip'><strong>"+E(num)+"</strong> "+E(label)+"</span>")
 out.append("<p><b>Inbox snapshot:</b> "+E(meta["alert_emails_imported"])+" REA emails, newest "+E(meta["last_alert_received"][:10])+". <b>Independent listing page checks:</b> "+E(meta["independent_page_check_date"])+". Listings older than 14 days without a newer review are automatically marked stale. The weekly Mac run does not itself authenticate to Gmail.</p>")
 vg=getjson("valuer_general_sales_20261117.json")
 if vg:
  count=(vg.get("provenance") or {}).get("total_source_rows",0)
  out.append("<p><b>NEW: real completed sales from NSW Valuer General-derived records:</b> "+str(count)+" raw archive transactions processed into a private local index with 20 suburb scopes. "+link("valuer_general_comparables.html","Open NSW registered-sale comparables for seven houses")+" · "+link("tyler_independent_valuation_research.html","16 Tyler Street individual valuation-research dossier")+". Government original bulk access was blocked; source data were independently cleaned and republished by nswpropertysalesdata.com. Asking guides are NOT sale prices. Full Cotality Police Bank PDF still not obtained.</p>")
 out.append("<p><b>New official NSW land records and bank report options:</b> "+link("additional_research_sources.html","Open 14 useful official/bank sources and the real government parcel results")+". For example, the advertised 1 Chad Place address did not exactly match the NSW official address service; it is on HOLD until the street/subdivision title is confirmed. Police Bank's full Cotality PDF has NOT been obtained and needs owner contact-consent before form submission.</p>")
 out.append("<p><b>Property-specific clearance:</b> "+link("prepurchase_clearance.html","Open the official NSW parcel, registered-title, flood and peak commute checklist")+". No house passes without council/planning evidence, title and two real peak journeys.</p>")
 out.append("<p><b>Optional key-based search-index discovery:</b> "+link("search_index_discovery.html","View Tavily recurring web-search source status")+" (not activated until an owner-supplied free API key). A general search API supplies index hints, not every live property listing, and does not grant permission to crawl publisher sites.</p>")
 out.append("<p><b>WIDER LISTING SEARCH:</b> "+link("alternative_listing_discovery.html","Open other portals and agent / subscribed-alert listing discovery")+". "+str(meta.get("alternative_public_research_mentions",0))+" alternative property observations (one-time as of "+E(meta.get("alternative_source_as_of","unknown"))+"); new listings are not agent-verified. Incoming owner-authorised subscribed alerts are supported via an import folder; do not confuse this snapshot with a continuously refreshed portal feed.</p>")
 out.append("<p><b>Seven-site cross-check added:</b> Property.com.au, Onthehouse, Cotality/PropertyValue, RedSuburbs, HtAG, direct ABS and .id Atlas access review. Two former house prospects have been downgraded following current status/auction evidence. "+link("cross_source_assessment.html","Open provider comparisons, value ranges, sold comps, crime and tenure")+" (source snapshot 17 November 2026).</p>")
 out.append("<p class='warning'><b>This is NOT every live listing:</b> the framework has no live REA/Domain feed (their conditions prohibit bulk-site scraping). REA emails are previews and portal price filters may show ranges above $950k. Latest owner alert was "+E(meta["last_alert_received"][:10])+"; the Mac weekly runner does not continuously ingest connected Gmail messages. No licensed Domain live API token and no automated Gmail watch on this Mac. An advertised House may legally be villa/duplex; a title check is necessary.</p></header>")
 categories=[
  ("Detached-house prospects — agent, title and commute remain UNVERIFIED",lambda r:r["feed_screen"].startswith("HOUSE UNDER $1M")),
  ("Townhouses/villas and other secondary dwelling types",lambda r:r["feed_screen"].startswith("SECOND PREFERENCE")),
  ("Email-only new-to-market leads requiring property-type confirmation",lambda r:r["feed_screen"].startswith(("EMAIL STREET-ADDRESS","EMAIL LOW-PRICE"))),
  ("Distant properties — real peak commute must be checked before shortlist",lambda r:r["feed_screen"].startswith("COMMUTE FIRST")),
  ("Apartments and units — $1m cap",lambda r:r["feed_screen"].startswith("THIRD PREFERENCE")),
  ("Out of budget, uncertain auction prices, under offer or sold",lambda r:not(r["feed_screen"].startswith(("HOUSE UNDER $1M","SECOND PREFERENCE","THIRD PREFERENCE","EMAIL STREET-ADDRESS","EMAIL LOW-PRICE","COMMUTE FIRST"))))
 ]
 for title,filter_ in categories:
  subset=[r for r in rows if filter_(r)]
  out.append("<section><h2>"+E(title)+" ("+str(len(subset))+")</h2>")
  if "Detached" in title:out.append("<p>These meet the advertised bedroom, bathroom and price-guide requirements in available sourced pages. No detached freehold title, actual sold price, school zoning, flood status or 90-minute peak commute has yet been certified.</p>")
  out.append("<table><thead><tr><th>Address</th><th>Type</th><th>Guide low–high</th><th>Beds / baths</th><th>Published status</th><th>Screening</th><th>Evidence and issues</th></tr></thead><tbody>")
  for r in subset:
   price=money(r["guide_low"])+" – "+money(r["guide_high"])
   if r.get("price_kind")=="AUCTION_OR_NONBINDING_GUIDE":price=E(r.get("price_text",""))+" (not a cap)"
   warn=(r.get("risk_notes") or "")[:400]
   out.append("<tr><td>"+link(r["research_link"],r["address"])+(("<div>"+link(r["cross_source_assessment_link"],"Cross-source review")+"</div>") if r.get("cross_source_assessment_link") else "")+"</td><td>"+E(r["property_type_screen"])+"</td><td>"+E(price)+"</td><td>"+E(r["beds"])+"/"+E(r["bathrooms"])+"</td><td class='status'>"+E(r["status"])+"</td><td class='status'>"+E(r["feed_screen"])+"</td><td class='risk'>"+E(warn)+"<p>"+", ".join(link(s,"source") for s in r.get("sources",[]) if isinstance(s,str) and s.startswith("https://"))+"</p></td></tr>")
  out.append("</tbody></table></section>")
 out.append("<section><h2>How to keep this supplied with legitimate property alerts</h2><p>Use REA's own <a href='https://help.realestate.com.au/hc/en-us/articles/115005323287-How-to-save-searches-and-get-property-alerts'>Save Search + Daily Email Alerts</a> with broad regions, minimum three bedrooms, minimum one bathroom, House AND Townhouse searches, and $1,000,000 maximum advertised price. The site may omit 2-bathroom detail in an alert search; always enforce the 3/1/1 minimum when processing an email. The connected owner's inbox contains House, Map Area, Map Area (1) and broad Western Sydney saved searches; each must be reconciled, but at least one returned homes over the price budget.</p><p><a href='https://www.realestate.com.au/buy/property-house-townhouse-with-3-bedrooms-between-0-1000000-in-western%2Bsydney%2C%2Bnsw/list-1'>Open broad Western Sydney house listings</a> · <a href='https://realestate-ai.com.au/'>Search participating agencies directly (independent aggregator)</a> · <a href='https://developer.domain.com.au/'>Domain licensed listings API</a></p><p>To import future alerts, use your authorised Gmail connector to read first-party search alerts and save sanitised personal observations in <code>data/rea_saved_search_alerts_YYYYMMDD.json</code>; then run <code>python3 property_feed.py</code>. This Mac is not currently authenticated to the Gmail REST API for unattended message download.</p></section>")
 out.append("<section><h2>Offer readiness — still mandatory</h2><p>For each promising property, verify Torrens/strata title; genuine legal 3 bed and 2 bath; current agent availability and advertised guide; council rates, water, any strata/community fee; two actual weekday peak door-to-door trips to Parramatta using car or train/bus; school catchment; crime statistics and immediate street conditions; flood/bushfire/overland-flow and insurance; pest/building/engineering. A marketed guide and no-traffic suburb route cannot pass these checks.</p></section>")
 out.append("</body></html>")
 REPORT.parent.mkdir(exist_ok=True)
 REPORT.write_text("\n".join(out),encoding="utf8")
 print("PROPERTY_FIRST_REPORT",REPORT,len(rows),"property references")
def main():
 rows,meta=build()
 render(rows,meta)
 print("PROPERTY_FIRST_COUNTS",json.dumps(meta["class_counts"],indent=2))
if __name__=="__main__":main()
