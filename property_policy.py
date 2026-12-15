#!/usr/bin/env python3
"""Hard dwelling-specific gates for NSW family home research."""
from decimal import Decimal, InvalidOperation
import re

from pathlib import Path
import json
OWNER_POLICY_FILE=Path(__file__).resolve().parent/"data"/"owner_search_policy_current.json"
with OWNER_POLICY_FILE.open(encoding="utf8") as _policy_file:
 OWNER_SEARCH_POLICY=json.load(_policy_file)
if not (OWNER_SEARCH_POLICY.get("max_purchase_price_aud")==1000000 and OWNER_SEARCH_POLICY.get("max_commute_minutes_each_way")==90):
 raise RuntimeError("Unexpected owner search policy; require explicit updated review")
CURRENT_POLICY=json.loads((OWNER_POLICY_FILE.parent/"rea_master_owner_policy_current.json").read_text())
POLICY={typ.title():{"preferred":int(v["cap"]),"stretch":int(v["cap"]),"priority":v["preference_rank"]}
        for typ,v in CURRENT_POLICY["type_policies"].items()}
ACTIVE_TYPES={typ.title() for typ in CURRENT_POLICY["active_dwelling_types"]}
TITLE_LABELS={"torrens","strata","community","company","unknown"}
FEE_FIELDS=("strata_levy_quarterly","council_rates_quarterly","water_rates_quarterly",
            "insurance_annual","maintenance_annual")
def amount(value):
 if value is None or str(value).strip()=="":return None
 try:
  n=Decimal(str(value).replace(",","").replace("$","").strip())
  return n if n>=0 and n.is_finite() else None
 except (ValueError,InvalidOperation):return None

def kind(record):
 """Marketed house + SP lot, freestanding villa, duplex etc are NOT counted as clear detached freehold."""
 text=str(record.get("type") or record.get("property_type") or "").strip().lower()
 legal=str(record.get("title_type") or "").strip().lower()
 lot=str(record.get("title_ref") or "").upper()
 if re.search(r"house\s*(?:and|&)\s*land|house.land package",text):return "Unknown" # package is not a completed dwelling
 if any(v in text for v in ("unit","apartment","flat")):return "Apartment"
 if any(v in text for v in ("town","villa","duplex","semi")):return "Townhouse"
 if legal in ("strata","community","company") or re.search(r"\bSP\s*\d+",lot):return "Townhouse"
 if "house" in text or "detached" in text:return "House"
 return "Unknown"

def budget_status(record):
 typ=kind(record)
 if typ=="Unknown":return "REVIEW: dwelling/title type unconfirmed"
 if typ not in ACTIVE_TYPES:return "REJECT: dwelling type excluded from current search"
 try:
  if int(record.get("beds") or record.get("bedrooms") or 0)<3 or int(record.get("bathrooms") or 0)<1:
   return "REJECT: below 3 bed / 1 bath"
 except (TypeError,ValueError):return "REJECT: bedrooms/bathrooms not verified"
 parking=record.get("parking",record.get("car_spaces"))
 if parking not in (None,""):
  try:
   if int(parking)<1:return "REJECT: below 1 parking space"
  except (TypeError,ValueError):return "PENDING: parking not verified"
 low=amount(record.get("guide_low"))
 high=amount(record.get("guide_high"))
 if high is None:return "PENDING: price unknown"
 if high<=0 or (low is not None and (low<=0 or low>high)):return "REJECT: invalid price guide"
 lim=POLICY[typ]
 if high>lim["stretch"]:return "REJECT: "+typ+" above price cap "+str(lim["stretch"])
 if high>lim["preferred"]:return "EXCEPTION: only if detached house merits stretch"
 if low is None:return "PENDING: exact guide low unknown"
 return "BUDGET PASS: "+typ+" / further checks needed"

def strata_alert(record):
 typ=kind(record)
 title=str(record.get("title_type") or "").strip().lower()
 legal=(title=="torrens")
 if legal and str(record.get("title_verified","")).lower() in ("verified","yes","pass"):
  return "No strata indicated by verified Torrens title; check insurance and rates"
 if typ=="House":return "TITLE NOT VERIFIED: cannot assume zero strata"
 fee=amount(record.get("strata_levy_quarterly"))
 if fee is None:return "STRATA UNKNOWN: obtain current levy notice and s184"
 if fee==0 and title!="torrens":return "ZERO CLAIM NEEDS TITLE/STRATA PROOF"
 threshold=Decimal(900 if typ=="Townhouse" else 1000)
 red=Decimal(1200 if typ=="Townhouse" else 1400)
 if fee>red:return "HIGH LEVY: require strong value case and capital works review"
 if fee>threshold:return "LEVY CAUTION: compare to low-strata alternatives"
 return "LEVY WITHIN TARGET: confirm funds/special levies"

def family_fit_status(record):
 """Screening only; never claims that a house is safe, approved or good value."""
 gate=budget_status(record)
 if gate.startswith("REJECT"):return "DO NOT SHORTLIST: "+gate
 if gate.startswith("PENDING") or gate.startswith("REVIEW"):return "ON HOLD: "+gate
 status=str(record.get("status","")).upper()
 if any(term in status for term in ("WITHDRAWN","OFFMARKET","OFF_MARKET","SOLD","UNDER_OFFER","UNDER OFFER","UNDER_CONTRACT","UNDER CONTRACT")):
  return "NOT AN ACTIVE LEAD: confirm status with agent"
 if str(record.get("suburb","")).casefold()=="jordan springs":
  if str(record.get("jordan_springs_precinct","")).startswith("UNVERIFIED"):
   return "ON HOLD: determine Jordan Springs East precinct, s10.7 and engineering risk"
 typ=kind(record)
 levy=strata_alert(record)
 if levy.startswith("HIGH LEVY"):return "DEPRIORITIZE: HIGH STRATA (owner prefers low carrying costs)"
 if levy.startswith("LEVY CAUTION"):return "DEPRIORITIZE: above preferred strata-cost target"
 if typ in ("Townhouse","Apartment") and levy.startswith(("STRATA UNKNOWN","ZERO CLAIM")):
  return "ON HOLD: strata/lot fees not verified"
 if gate.startswith("EXCEPTION"):return "HOUSE-ONLY STRETCH; title, full costs and negotiation required"
 if typ=="House" and levy.startswith("TITLE NOT VERIFIED"):
  return "PROMISING BUT TITLE AND COUNCIL CHARGES UNVERIFIED"
 return "POSSIBLE LEAD: still verify school, safety, flood, inspections and all fees"

def annual_outgoings(record):
 """Return reported amounts separately; never label a partial sum as a true total."""
 out={}
 for key in FEE_FIELDS:
  val=amount(record.get(key))
  out[key]=float(val*Decimal(4)) if (val is not None and key.endswith("_quarterly")) else (float(val) if val is not None else None)
 known=sum(v for v in out.values() if v is not None)
 missing=[k for k,v in out.items() if v is None]
 return {"annual_known_sum":round(known,2),"annual_confirmed_total":round(known,2) if not missing else None,
         "missing":missing,"itemized":out}

def purchase_priority(record):
 """Only classify, never confer offer-ready status."""
 result=budget_status(record)
 if result.startswith("REJECT"):return (9,9,9)
 typ=kind(record)
 budget={"BUDGET PASS":0,"EXCEPTION":1,"PENDING":2,"REVIEW":3}
 rank=next((v for k,v in budget.items() if result.startswith(k)),4)
 return (POLICY.get(typ,{"priority":8})["priority"],rank,
         float(amount(record.get("guide_high")) or Decimal(999999999)))
