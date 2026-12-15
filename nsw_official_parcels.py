#!/usr/bin/env python3
"""Retrieve NSW official address point and polygon land-parcel details, read-only.

Uses NSW Spatial Services public ArcGIS FeatureServer (CC BY). A registered
title search through LRS is still essential. No account or payment involved.
Never infer a vacant title, permitted second bathroom, lack of easements,
or zero strata/community charges from a DP parcel or a missing SP hit.
"""
import argparse,datetime,json,pathlib,re,time,urllib.parse,urllib.request
from zoneinfo import ZoneInfo

ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
SOURCE="https://portal.spatial.nsw.gov.au/server/rest/services/"
ADDRESS=SOURCE+"NSW_Geocoded_Addressing_Theme_multiCRS/FeatureServer/1/query"
LOT=SOURCE+"NSW_Land_Parcel_Property_Theme_multiCRS/FeatureServer/8/query"
SOURCE_TERMS="https://www.spatial.nsw.gov.au/products_and_services/web_services"
OUTPUT=DATA/"nsw_official_parcels_current.json"
HEADERS={"User-Agent":"NSWFirstHomeHunter/1.0 (personal noncommercial research, read-only; rate-limited)"}
def nsw_now():return datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds")
def arc(url,params):
 qry=urllib.parse.urlencode(dict(params,f="json"))
 req=urllib.request.Request(url+"?"+qry,headers=HEADERS)
 with urllib.request.urlopen(req,timeout=22) as f:
  result=json.load(f)
 if "error" in result:raise RuntimeError("Official ArcGIS request failed: "+str(result["error"])[:200])
 return result
def parse_address(address):
 m=re.fullmatch(r"([0-9]+[A-Za-z]?)\s+([^,]+),\s*([A-Za-z][A-Za-z .'-]*?)(?:\s+NSW)?(?:\s+\d{4})?",address.strip(),re.I)
 if not m:raise ValueError("Unparseable NSW street address, no guessing: "+address)
 return m.group(1).upper(),re.sub(r"\s+"," ",m.group(2).upper()).strip(),re.sub(r"\s+"," ",m.group(3).upper()).strip()
def query(address):
 number,street,suburb=parse_address(address)
 # Use street and house number for index selectivity, then STRICTLY compare full address:
 street_escaped=street.replace("'","''")
 number_escaped=number.replace("'","''")
 a=arc(ADDRESS,{"where":f"housenumber = '{number_escaped}' AND UPPER(address) LIKE '%{street_escaped}%'",
  "outFields":"OBJECTID,address,housenumber,gurasid,lastupdate",
  "returnGeometry":"true","outSR":"4326","resultRecordCount":"100"})
 expected=f"{number} {street} {suburb}"
 matches=[f for f in a.get("features",[]) if re.sub(r"\s+"," ",str(f.get("attributes",{}).get("address") or "").upper()).strip()==expected]
 if len(matches)!=1:
  return {"address":address,"verification":"ADDRESS_MISSING_OR_AMBIGUOUS",
          "expected_official_string":expected,"exact_matches":len(matches),
          "claim_level":"NO_OFFICIAL_PARCEL_CONFIRMED"}
 item=matches[0]
 loc=item.get("geometry",{})
 lat,lon=loc.get("y"),loc.get("x")
 if not isinstance(lat,(float,int)) or not isinstance(lon,(float,int)):
  raise RuntimeError("Official address lacks point coordinates")
 time.sleep(0.35)
 b=arc(LOT,{"where":"1=1","geometry":f"{lon:.9f},{lat:.9f}",
  "geometryType":"esriGeometryPoint","inSR":"4326","spatialRel":"esriSpatialRelIntersects",
  "outFields":"OBJECTID,lotnumber,planlabel,lotidstring,planlotarea,planlotareaunits,itstitlestatus",
  "returnGeometry":"false","resultRecordCount":"30"})
 lots=[]
 for feature in b.get("features",[]):
  atr=feature.get("attributes",{})
  lots.append({"lotnumber":atr.get("lotnumber"),"planlabel":atr.get("planlabel"),
   "lotidstring":atr.get("lotidstring"),"planlotarea":atr.get("planlotarea"),
   "planlotareaunits":atr.get("planlotareaunits"),
   "title_status_code_UNINTERPRETED":atr.get("itstitlestatus"),
   "cadastre_object_id":atr.get("OBJECTID")})
 return {"address":address,"verification":"ADDRESS_POINT_MATCHED__CADASTRE_PARCELS_FOUND" if len(lots)==1 else "ADDRESS_POINT_MATCHED__CADASTRE_AMBIGUOUS_OR_EMPTY",
   "official_address":item["attributes"].get("address"),"address_gurasid":item["attributes"].get("gurasid"),
   "lat":round(lat,9),"lon":round(lon,9),"cadastre_parcels":lots,
   "source_address_layer":ADDRESS.rsplit("/",1)[0],"source_lot_layer":LOT.rsplit("/",1)[0],
   "claim_level":"INDEPENDENT PARCEL IDENTIFIER ONLY — NOT REGISTERED TITLE / OWNERSHIP / STRATA CHECK"}
def query_dwelling(address):
 # For an attached unit, resolve only its exact advertised base building address.
 # Never assign the building parcel, title, or land size to an individual unit.
 m=re.fullmatch(r"[0-9]+[A-Za-z]?/([0-9]+[A-Za-z]? .+)",address.strip())
 if not m:return query(address)
 base=m.group(1)
 r=query(base)
 if r.get("verification","").startswith("ADDRESS_POINT_MATCHED"):
  return {**r,"address":address,"verification":"ADDRESS_POINT_MATCHED_BUILDING_ONLY","building_reference_address":base,"cadastre_parcels":[],"claim_level":"BUILDING ADDRESS POINT ONLY — INDIVIDUAL DWELLING LOT AND TITLE NOT VERIFIED"}
 return {"address":address,"verification":"ADDRESS_MISSING_OR_AMBIGUOUS","building_reference_address":base,"claim_level":"NO BUILDING ADDRESS MATCH"}
def keep_good(old,new):
 """A failed re-check never replaces a matched record. It is noted beside it instead."""
 matched=lambda x:str((x or {}).get("verification","")).startswith("ADDRESS_POINT_MATCHED")
 if matched(old) and not matched(new):
  return {**old,"last_failed_recheck":{k:new.get(k) for k in ("verification","error","queried_on") if new.get(k)}}
 return new
def run(addresses,rate=0.65):
 # Preserve previous individually retrieved evidence; never discard seven previously
 # checked lots when only four additional candidates are requested.
 old=json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {"properties":[]}
 existing={x["address"].casefold():x for x in old.get("properties",[])}
 for address in addresses:
  try:r=query_dwelling(address)
  except Exception as e:r={"address":address,"verification":"ERROR_NO_CADASTRE_CLAIM","error":str(e)[:260],"claim_level":"NO_OFFICIAL_PARCEL_CONFIRMED"}
  r["queried_on"]=nsw_now()
  existing[address.casefold()]=keep_good(existing.get(address.casefold()),r)
  print("PARCEL",r["verification"],address,r.get("cadastre_parcels",[{}])[0].get("lotidstring","") if r.get("cadastre_parcels") else "")
  time.sleep(rate)
 package={"checked_on":nsw_now(),"source_owner":"NSW Government Spatial Services",
 "attribution":"© NSW Government (Spatial Services), CC BY 4.0; parcel data accessed via public ArcGIS services",
 "source_terms":SOURCE_TERMS,
 "rules":"These are independently retrieved government parcel spatial records, not registered title searches; missing SP shape does NOT prove no strata or community charges. No legal easements/servitudes or building approvals.",
 "properties":list(existing.values())}
 OUTPUT.write_text(json.dumps(package,indent=2)+"\n",encoding="utf8")
 return package
def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--address",action="append",help="Limit research to exact fully specified NSW addresses")
 parser.add_argument("--new-prospects",action="store_true",help="Official cadastre enrichment only for newly discovered advertised house prospects not already queried")
 args=parser.parse_args()
 if args.new_prospects:
  if args.address:raise SystemExit("--new-prospects cannot be combined with --address")
  record=json.loads((DATA/"property_first_candidates.json").read_text())
  already=json.loads(OUTPUT.read_text()).get("properties",[]) if OUTPUT.exists() else []
  known={x["address"].casefold() for x in already}
  from builder_refresh import merged_rows
  pool=[x["address"] for x in record["rows"] if x.get("feed_screen","").startswith(("HOUSE UNDER $950K","SECOND PREFERENCE","THIRD PREFERENCE"))]
  # Only simple exact unit/building addresses; ranges remain pending, not guessed.
  pool=[a for a in pool if "/" not in a or re.fullmatch(r"[0-9]+[A-Za-z]?/[0-9]+[A-Za-z]? .+, .+ NSW [0-9]{4}",a)]
  for x in merged_rows():
   if not x.get("new_kind","").startswith("New completed") or not isinstance(x.get("guide_high"),(int,float)) or x["guide_high"]>950000:continue
   try:parse_address(x["address"])
   except ValueError:continue
   pool.append(x["address"])
  addresses=[a for a in dict.fromkeys(pool) if a.casefold() not in known][:15]
 elif args.address:addresses=args.address
 else:
  raw=json.loads((DATA/"cross_source_evidence_20261117.json").read_text())
  addresses=[p["address"] for p in raw["properties"]]
 if len(addresses)>15:raise SystemExit("Use at most 15 addresses per run to limit public service use.")
 if not addresses:
  print("PARCEL_NEW_PROSPECTS_UP_TO_DATE: no currently unseen advertised-price house leads")
  return
 run(addresses)
if __name__=="__main__":main()
