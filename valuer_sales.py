#!/usr/bin/env python3
"""NSW Valuer General-derived actual sale comparables, private noncommercial use.

Primary: official NSW PSI registration data; current official download Cloudflare
challenge. Fallback: independent mirror cleaned using public documented code.
CRITICAL: source is MIRROR REPUBLISH, not independently downloaded government file.
Do NOT infer 3-bed/2-bath/detached from VG "Residence" field. SP excluded for
NON-STRATA indicative comps but DP may still be villa/duplex/community.
"""
import csv,datetime,hashlib,io,json,math,pathlib,sqlite3,statistics,zipfile,urllib.request,os,time,email.utils
from zoneinfo import ZoneInfo

ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
DIR=DATA/"valuer_general"
DIR.mkdir(parents=True,exist_ok=True)
ZIP=DIR/"psi_6yr_thirdparty_20261116.zip"
DB=DIR/"subject_suburbs_sales.sqlite"
META=DATA/"valuer_general_sales_20261117.json"
MARKET="https://www.nswpropertysalesdata.com/data/archive.zip"
SOURCE_SITE="https://www.nsw.gov.au/housing-and-construction/land-values-nsw/how-to-find-property-sales-information"
ZIP_STATE=DIR/"mirror_source_state.json"
SUBURBS={"JORDAN SPRINGS","ST CLAIR","BLACKTOWN","BARDIA","WHALAN","DOONSIDE","CRANEBROOK",
 "GLENMORE PARK","ST MARYS","QUAKERS HILL","ST HELENS PARK","SHALVEY","LETHBRIDGE PARK",
 "WILLMOT","TREGEAR","ROOTY HILL","EMU PLAINS","KINGSWOOD","WEST RYDE","MEADOWBANK"}
MONITORED_STREETS={"TYLER STREET","NAVY ROAD","MASON WAY"}
def today():return datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds")
def valid_date(s):
 try:return datetime.date.fromisoformat(s[:10])
 except (ValueError,TypeError):return None
def int1(s):
 try:return int(float(s))
 except (TypeError,ValueError):return None
def float1(s):
 try:return float(s) if s else None
 except (TypeError,ValueError):return None
def clean(s):return " ".join((s or "").split()).strip()
def boolbad(s):
 return str(s).casefold() in ("true","1","yes")
def parse_sale(row):
 sub=clean(row.get("Property locality")).upper()
 if sub not in SUBURBS:return None
 contract=valid_date(row.get("Contract date",""))
 settlement=valid_date(row.get("Settlement date",""))
 # Settlement is the time at which registration is reflected. Keep both dates.
 if not settlement or not (datetime.date(2020,1,1)<=settlement<=datetime.datetime.now(ZoneInfo("Australia/Sydney")).date()):
  return None
 price=int1(row.get("Purchase price"))
 if price is None or not 100000<=price<=10000000:return None
 legal=clean(row.get("Property legal description")).upper()
 area=float1(row.get("Area (m2)"))
 is_sp=("/SP" in legal or legal.startswith("SP") or bool(clean(row.get("Strata lot number"))))
 error_fields={
  "part_interest":boolbad(row.get("Part interest flag")),
  "nonmarket":boolbad(row.get("Non-market price flag")),
  "date_error":boolbad(row.get("Date error flag"))}
 parcels=int1(row.get("Parcels in sale"))
 house=clean(row.get("Property house number"))
 street=clean(row.get("Property street name"))
 # No duplicate elimination without legal/dealing keys.
 key="|".join([clean(row.get("Property ID")),clean(row.get("Dealing number")),legal])
 return {
 "sale_key":key,"suburb":sub.title(),"postcode":clean(row.get("Property post code")),
 "house_number":house,"street":street,"property_address":f"{house} {street}, {sub.title()} NSW {clean(row.get('Property post code'))}".strip(),
 "settlement_date":settlement.isoformat(),"contract_date":contract.isoformat() if contract else None,
 "price":price,"area_m2":area,"legal":legal,"dealing":clean(row.get("Dealing number")),
 "property_id":clean(row.get("Property ID")),"nature_code":clean(row.get("Nature of property")),
 "nature":clean(row.get("Nature of property (description)")),
 "purpose":clean(row.get("Primary purpose (normalised)")),
 "parcels_in_sale":parcels,"strata_plan_marker":is_sp,
 **error_fields,
 "is_ordinary_sale":not any(error_fields.values()) and parcels==1 and bool(house) and bool(street) and bool(legal) and bool(clean(row.get("Dealing number"))),
 }
def refresh_zip_if_newer(check_remote=False):
 """HEAD freshness check, only download if changed; never bypass official site blocks."""
 if not ZIP.exists():raise RuntimeError("Missing previously cached owner-authorized mirror archive")
 old=json.loads(ZIP_STATE.read_text()) if ZIP_STATE.exists() else {}
 old_modified=old.get("last_modified","")
 if check_remote:
  try:
   req=urllib.request.Request(MARKET,headers={"User-Agent":"NSWFirstHomeHunter/1.0 (non-commercial private research)"},method="HEAD")
   with urllib.request.urlopen(req,timeout=18) as resp:
    newmodified=resp.headers.get("Last-Modified","")
    length=int(resp.headers.get("Content-Length") or 0)
   if length<=1000000 or length>130000000:raise RuntimeError("unexpected mirror download size")
   if newmodified and old_modified and newmodified!=old_modified:
    tmp=ZIP.with_suffix(".part")
    req=urllib.request.Request(MARKET,headers={"User-Agent":"NSWFirstHomeHunter/1.0 (non-commercial private research)"})
    with urllib.request.urlopen(req,timeout=40) as resp, tmp.open("wb") as f:
     received=0
     while True:
      part=resp.read(1024*1024)
      if not part:break
      f.write(part);received+=len(part)
      if received>130000000:raise RuntimeError("mirror unexpected expansion")
    if received!=length:raise RuntimeError("Mirror download incomplete")
    with zipfile.ZipFile(tmp) as z:
     if z.testzip() is not None:raise RuntimeError("Mirror ZIP CRC invalid")
     if len([n for n in z.namelist() if n.endswith(".csv")])!=1:raise RuntimeError("mirror schema changed")
    os.replace(tmp,ZIP)
    print("UPDATED_NEW_PSI_MIRROR_ARCHIVE",newmodified,received)
   elif newmodified:
    print("MIRROR_HEAD_UNCHANGED_OR_UNINITIALISED",newmodified)
   if newmodified:
    ZIP_STATE.write_text(json.dumps({"last_modified":newmodified,"last_check":today(),"url":MARKET},indent=2)+"\n")
  except Exception as exc:
   if not ZIP.exists():raise
   print("MIRROR_REFRESH_UNAVAILABLE_USING_CACHED_ARCHIVE",str(exc)[:220])
 src_size=ZIP.stat().st_size
 if not (1000000<src_size<150000000):raise RuntimeError("Bad source size")
 return {"archive":str(ZIP),"bytes":src_size,"sha256":hashlib.sha256(ZIP.read_bytes()).hexdigest(),
   "mirror_http_last_modified":json.loads(ZIP_STATE.read_text()).get("last_modified") if ZIP_STATE.exists() else "",
   "last_refresh_attempt":today()}

def build_database():
 source=refresh_zip_if_newer()
 tmp=DB.with_suffix(".sqlite.tmp")
 if tmp.exists():tmp.unlink()
 con=sqlite3.connect(tmp)
 con.executescript("""CREATE TABLE sales(
 sale_key TEXT PRIMARY KEY,suburb TEXT,postcode TEXT,house_number TEXT,street TEXT,
 property_address TEXT,settlement_date TEXT,contract_date TEXT,price INTEGER,area_m2 REAL,
 legal TEXT,dealing TEXT,property_id TEXT,nature_code TEXT,nature TEXT,purpose TEXT,
 parcels_in_sale INTEGER,strata_plan_marker INTEGER,part_interest INTEGER,nonmarket INTEGER,
 date_error INTEGER,is_ordinary_sale INTEGER);
 CREATE INDEX ix_sales_sub_date ON sales(suburb,settlement_date);
 CREATE INDEX ix_sales_subject ON sales(suburb,street,house_number);""")
 row_total=0;included=0;duplicates=0;invalid=0
 with zipfile.ZipFile(ZIP) as archive:
  members=[n for n in archive.namelist() if n.lower().endswith(".csv")]
  if len(members)!=1:raise RuntimeError("Unexpected archive layout")
  with archive.open(members[0]) as raw:
   reader=csv.DictReader(io.TextIOWrapper(raw,encoding="utf-8-sig",newline=""))
   fields=[x[1] for x in con.execute("PRAGMA table_info(sales)")]
   qs=",".join(["?"]*len(fields))
   batch=[]
   for row in reader:
    row_total+=1
    v=parse_sale(row)
    if not v:continue
    if not v["is_ordinary_sale"]:invalid+=1
    # Skip exact current 2026 future dates, already screened by settlement.
    batch.append(tuple(int(v[x]) if isinstance(v[x],bool) else v[x] for x in fields))
    if len(batch)>=800:
     con.executemany(f"INSERT OR REPLACE INTO sales VALUES ({qs})",batch)
     included+=len(batch);batch=[]
   if batch:
    con.executemany(f"INSERT OR REPLACE INTO sales VALUES ({qs})",batch);included+=len(batch)
 con.commit()
 final=con.execute("SELECT COUNT(*) FROM sales").fetchone()[0]
 con.close()
 os.replace(tmp,DB)
 source.update({"total_source_rows":row_total,"subset_rows_read":included,"subset_rows_distinct":final,
 "source_claim":"NSW Valuer General PSI-derived, independently republished and cleaned daily by nswpropertysalesdata.com; NOT downloaded from NSW government server",
 "source_licence":"Use private noncommercially, see NSW Valuer General public PSI CC BY-NC-ND terms and mirror packaged licence, verify redistribution rights",
 "source_url":MARKET,"official_description":SOURCE_SITE,"updated_by_mirror":(json.loads(ZIP_STATE.read_text()).get("last_modified") if ZIP_STATE.exists() else "2026-11-16"),
 "used_on":today(),"suburb_count":len(SUBURBS),
 "limitations":["Not every registered sale is an arms-length market sale","The dataset does NOT contain bed/bath counts","Residence type does not prove detached Torrens housing","Contracts signed earlier but settled in 2026 may appear latest",
 "Property descriptions from earlier sources can mismatch VG addresses; check legal DP/lot","A price for a sale with multiple parcels must not be assigned to one block","No raw data redistribution, private buyer research only"]})
 return source

def fetch(suburb,since="2025-01-01"):
 con=sqlite3.connect(DB)
 con.row_factory=sqlite3.Row
 rows=[dict(v) for v in con.execute("SELECT * FROM sales WHERE suburb=? AND settlement_date>=? ORDER BY settlement_date DESC",(suburb,since))]
 con.close()
 return rows
def is_market_house(r):
 return (r["is_ordinary_sale"] and not r["strata_plan_marker"] and r["nature_code"]=="R" and
         r["purpose"].casefold() in ("residence","residential") and
         r["area_m2"] is not None and r["area_m2"]>=80 and
         r["price"]>=500000 and r["price"]<=3000000)
def normalize_street(s):
 return "".join(c for c in str(s).casefold() if c.isalnum())
def actual_comps(subject,limit=10):
 # Very conservative: legal non-SP residence, independent sale interest, multiple parcels excluded.
 # AVM and property layout require independent checks.
 records=fetch(subject["suburb"],"2025-01-01")
 matches=[]
 target=subject["area_m2"];subject_street=normalize_street(subject["street"])
 for r in records:
  if not is_market_house(r):continue
  if normalize_street(r["street"])==subject_street and clean(r["house_number"])==clean(subject["house_number"]):continue
  delta=abs(r["area_m2"]-target)
  age=(datetime.datetime.now(ZoneInfo("Australia/Sydney")).date()-datetime.date.fromisoformat(r["settlement_date"])).days
  # Large land area difference is penalty. Distance not yet verified spatially.
  score=delta/max(target,1)*5+min(age,730)/730*1.2
  if normalize_street(r["street"])==subject_street:score-=0.45
  if not (0.5*target<=r["area_m2"]<=2.2*target):continue
  # No assumption about beds or structure: recommend for manual verification.
  matches.append({**r,"parcel_area_delta_m2":round(delta,2),"raw_land_area_ratio":round(r["area_m2"]/target,2),
   "comparison_score_lesser_is_closer":round(score,3),
   "bedrooms_bathrooms_verified":False,"truly_detached_verified":False})
 return sorted(matches,key=lambda q:(q["comparison_score_lesser_is_closer"],-int(q["settlement_date"].replace("-",""))))[:limit]
def main():
 import argparse
 parser=argparse.ArgumentParser()
 parser.add_argument("--rebuild",action="store_true")
 parser.add_argument("--refresh",action="store_true",help="HEAD-check public PSI mirror, download only if updated; read-only private cache")
 args=parser.parse_args()
 # Keep original monitored suburbs and include every currently observed NSW candidate locality.
 prior=json.loads(META.read_text()).get("provenance",{}) if META.exists() else {}
 candidates=DATA/"property_first_candidates.json"
 if candidates.exists():
  for row in json.loads(candidates.read_text()).get("rows",[]):
   sub=clean(row.get("suburb"))
   if sub and not __import__("re").search(r"\bACT\b",row.get("address",""),__import__("re").I):SUBURBS.add(sub.upper())
 from builder_refresh import merged_rows
 for row in merged_rows():
  sub=clean(row.get("suburb"))
  if sub and not __import__("re").search(r"\bACT\b",row.get("address",""),__import__("re").I):SUBURBS.add(sub.upper())
 old_sha=prior.get("sha256")
 source_meta=refresh_zip_if_newer(check_remote=args.refresh)
 if args.rebuild or not DB.exists() or not META.exists() or prior.get("scope_suburbs")!=sorted(SUBURBS) or prior.get("settlement_start")!="2020-01-01" or (old_sha and source_meta["sha256"]!=old_sha):
  source=build_database()
 else:
  source=json.loads(META.read_text())["provenance"]
  source.update(source_meta)
 source["scope_suburbs"]=sorted(SUBURBS)
 source["settlement_start"]="2020-01-01"
 subjects=[
 {"address":"16 Tyler Street, Jordan Springs NSW 2747","suburb":"Jordan Springs","street":"Tyler St","house_number":"16","area_m2":129.587,"guide_low":879950,"guide_high":929950},
 {"address":"1 Chad Place, St Clair NSW 2759","suburb":"St Clair","street":"Chad Pl","house_number":"1","area_m2":311,"guide_low":869950,"guide_high":909950},
 {"address":"109 Samarai Road, Whalan NSW 2770","suburb":"Whalan","street":"Samarai Rd","house_number":"109","area_m2":891,"guide_low":879990,"guide_high":879990},
 {"address":"3 Monroe Street, Blacktown NSW 2148","suburb":"Blacktown","street":"Monroe St","house_number":"3","area_m2":332,"guide_low":890000,"guide_high":950000},
 {"address":"6 Brallos Street, Bardia NSW 2565","suburb":"Bardia","street":"Brallos St","house_number":"6","area_m2":217.839,"guide_low":899000,"guide_high":929000},
 {"address":"58 Karuah Street, Doonside NSW 2767","suburb":"Doonside","street":"Karuah St","house_number":"58","area_m2":379,"guide_low":900000,"guide_high":950000},
 {"address":"73 Greygums Road, Cranebrook NSW 2749","suburb":"Cranebrook","street":"Greygums Rd","house_number":"73","area_m2":630,"guide_low":799000,"guide_high":878900}]
 results=[]
 for q in subjects:
  comps=actual_comps(q,limit=14)
  sales=[r["price"] for r in fetch(q["suburb"],"2025-01-01") if is_market_house(r)]
  median=round(statistics.median(sales)) if len(sales)>=10 else None
  results.append({"subject":q,"valid_2025_to_2026_nonSP_residence_sales_count":len(sales),
   "all_nonSP_residence_sale_median_since_2025":median,
   "locality_median_not_3bed_specific":True,
   "recent_similar_parcel_sales":comps,
   "confidence_warning":"Area-similarity only, not bedroom/bathroom, quality, geographic distance or detached-title comparability."})
  print("COMPS",q["address"],"recent_area_matches",len(comps),"local_market_records",len(sales),"suburb_med",median)
  for x in comps[:8]:print(" ",x["settlement_date"],x["property_address"],x["price"],x["area_m2"],x["legal"],x["comparison_score_lesser_is_closer"])
 doc={"generated":today(),"provenance":source,"subject_comparisons":results,"no_cotality_full_report_received":True}
 META.write_text(json.dumps(doc,indent=2)+"\n")
 print("SAVED",META)
if __name__=="__main__":main()
