#!/usr/bin/env python3
"""Convert an agent-authorised REAXML sales export to the hunter's listing feed.

No network access. Requires an explicit local permission receipt supplied by
the agency or the owner, so this cannot be mistaken for a portal scrape.
REAXML 'current' means the agency's feed labelled current, not that agent
personally reconfirmed the sale today.
"""
import argparse,datetime,json,pathlib,re,xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DROP=ROOT/"data"/"authorized_listing_drops"
PERMISSION="OWNER_AUTHORIZED_FIRST_PARTY_ALERT_OR_AGENT_FEED"
def txt(p,name):
 el=p.find(name)
 return " ".join((el.text or "").split()) if el is not None else ""
def num(x):
 try:return int(float(re.sub(r"[,$\s]","",x)))
 except (ValueError,TypeError):return None
def parse_reaxml(data,source_name):
 if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
  raise ValueError("XML DTD/entities refused; send a plain export without embedded DTD")
 root=ET.fromstring(data)
 if root.tag!="propertyList":raise ValueError("Expected REAXML propertyList")
 out=[]
 for r in root:
  if r.tag not in ("residential","rural"):continue
  status=(r.attrib.get("status") or "").lower()
  if status not in ("current","active"):continue
  if (r.find("underOffer") is not None and r.find("underOffer").get("value","").lower() in ("yes","true","1")):continue
  address=r.find("address")
  if address is None:continue
  state=txt(address,"state").upper()
  postcode=txt(address,"postcode")
  suburb=txt(address,"suburb").title()
  number=txt(address,"streetNumber")
  street=txt(address,"street")
  subnumber=txt(address,"subNumber")
  if state!="NSW" or not re.fullmatch(r"\d{4}",postcode) or not suburb or not number or not street:continue
  full=(subnumber+"/" if subnumber else "")+number+" "+street+", "+suburb+" NSW "+postcode
  features=r.find("features")
  if features is None:continue
  beds=num(txt(features,"bedrooms"));baths=num(txt(features,"bathrooms"))
  if beds is None or baths is None:continue
  category=(r.find("category").attrib.get("name","") if r.find("category") is not None else "").strip()
  label=category or "Unknown"
  if "house" in label.casefold():label="House"
  elif any(z in label.casefold() for z in ("semi","duplex","town","villa")):label="Townhouse"
  elif any(z in label.casefold() for z in ("unit","apartment","flat")):label="Apartment"
  price=num(txt(r,"price"))
  # Never treat reserve price or auction guide as a binding upper sale price.
  authority=txt(r,"authority")
  guidetext=txt(r,"priceView")
  if "auction" in guidetext.casefold():price=None
  observed=datetime.datetime.now(ZoneInfo("Australia/Sydney")).date().isoformat()
  url=txt(r,"externalLink") or txt(r,"link")
  if not url.startswith("https://"):url="https://www.google.com/search?q="+__import__("urllib.parse",fromlist=["quote"]).quote(full+" "+source_name+" sale")
  out.append({"address":full,"beds":beds,"bathrooms":baths,
   "parking":sum(num(txt(features,k)) or 0 for k in ("garages","carports")),
   "type":label,"low":price,"high":price,"price_text":guidetext,
   "status":"AGENCY_FEED_CURRENT_NOT_AGENT_RECONFIRMED",
   "source_name":source_name,"source_url":url,"checked_on":observed,
   "agent_id":txt(r,"agentID"),"feed_unique_id":txt(r,"uniqueID"),
   "notes":"REAXML status current at import; legal title/price/agent confirmation still required."})
 return out
def convert(input_path,authorization_path):
 raw=input_path.read_bytes()
 if len(raw)>18_000_000:raise ValueError("Agency export exceeds 18 MB cap")
 auth=json.loads(authorization_path.read_text())
 if auth.get("permission")!=PERMISSION or auth.get("source_type")!="approved_agency_feed":
  raise PermissionError("Source approval required; no automatic scraping/portal access")
 if not (auth.get("agency") and auth.get("authorization_reference")):
  raise PermissionError("Agency name and written authorization reference required")
 listings=parse_reaxml(raw,auth["agency"])
 now=datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds")
 obj={"permission":PERMISSION,"source_type":"approved_agency_feed",
  "received_on":now,"agency":auth["agency"],
  "authorization_reference":auth["authorization_reference"],"listings":listings}
 DROP.mkdir(parents=True,exist_ok=True)
 filename="agent_"+re.sub(r"[^a-z0-9]+","_",auth["agency"].lower())[:50]+"_"+datetime.datetime.now(ZoneInfo("Australia/Sydney")).strftime("%Y%m%d_%H%M%S")+".json"
 dest=DROP/filename
 dest.write_text(json.dumps(obj,indent=2)+"\n")
 print("AGENCY_REAXML_IMPORTED",len(listings),"CURRENT_STATUS_SALE_RECORDS",dest)
 return dest
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--input",required=True,help="Local agency-supplied REAXML file (never scrape from portal)")
 p.add_argument("--authorization",required=True,help="Agency permission receipt JSON: agency, authorization_reference, permission, source_type")
 a=p.parse_args()
 convert(pathlib.Path(a.input).expanduser().resolve(),pathlib.Path(a.authorization).expanduser().resolve())
if __name__=="__main__":main()
