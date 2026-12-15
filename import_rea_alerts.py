#!/usr/bin/env python3
"""Import owner-provided authorised Gmail connector message excerpts.

Input JSON: {"emails":[{"id":"...","from":"...",
"subject":"New to market: Alert for your ...","email_ts":"ISO date",
"body":"full legitimate first-party alert markdown"}]}
Reads only the supplied local JSON; no Gmail or portal credentials are used.
Stores extracted property attributes only, not the full email or tracking redirect URLs.
"""
import argparse,csv,datetime,html,json,pathlib,re,shutil
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
NAME=re.compile(r"\[([^\]\n]+,\s*[^,\]\n]+\s+\d{4})\]\((https?://[^\n)]+)\)")
PRICE=re.compile(r"\$([\d,]+(?:\.\d+)?)([kKmM]?)")
from listing_facts import address_key as norm, price_parse
def parse_price(text):
 p=price_parse(text)
 return p['lower_aud'], p['upper_aud'] if p['upper_limit_known_from_ad'] else None
TYPES=("house","townhouse","villa","duplex","semi-detached","apartment","unit","flat")
LINK=re.compile(r"\(\s*https?://[^\s)]*\s*\)")
PRICE_HINT=re.compile(r"\$|\bcontact\b|\bauction\b|\bprice\b|\boffers?\b|\bguide\b|\bsale\b",re.I)
PLAIN_ADDR=re.compile(r"^(?P<body>.+?)\s*,?\s*(?:NSW\s*)?(?P<pc>2\d{3})$",re.I)
def parse_plain(raw,subject,e):
 """Plain-text REA alert bodies, added 12 Dec 2026 (Claude Duet).
 Address block = 'street,(newline) suburb,(newline) [NSW] 2xxx (URL)'; price block just before it;
 Bedrooms/Bathrooms/Car Spaces or Parking spaces after it, value on the same or next line."""
 text=html.unescape(raw).replace("\r","")
 text=LINK.sub(" [[L]]",text)
 blocks=[b for b in re.split(r"\n[ \t]*\n",text)]
 addr_idx=[]
 for i,b in enumerate(blocks):
  flat=" ".join(b.split())
  if not flat.endswith("[[L]]"):continue
  core=flat[:-5].strip()
  m=PLAIN_ADDR.match(core)
  if not m or "," not in m["body"]:continue
  parts=[p.strip() for p in m["body"].split(",") if p.strip()]
  if len(parts)<2 or len(parts[0])>80:continue
  addr_idx.append((i,parts,m["pc"]))
 results=[]
 for n,(i,parts,pc) in enumerate(addr_idx):
  street=parts[0];suburb=parts[-1]
  if street.casefold().startswith("address available"):continue
  label=""
  for j in range(i-1,max(-1,i-4),-1):
   flat=" ".join(blocks[j].split())
   if not flat or flat.endswith("[[L]]"):continue
   if PRICE_HINT.search(flat) or re.match(r"S\d",flat):label=flat
   break
  label=re.sub(r"(?<![A-Za-z])S(?=\d)","$",label)
  end=addr_idx[n+1][0] if n+1<len(addr_idx) else min(len(blocks),i+40)
  after=" ".join(" ".join(blocks[i+1:end]).split())
  def num(pat):
   mm=re.search(pat,after,re.I);return int(mm[1]) if mm else None
  typem=re.search(r"[•·]\s*([A-Za-z][A-Za-z -]{1,20}?)(?:\s{2,}|\s*\[\[L\]\]|\s+View|\s*$)",after)
  reported=typem[1].strip() if typem else "Unknown"
  if reported.casefold() not in TYPES:reported="Unknown"
  lo,hi=parse_price(label)
  results.append({"address":f"{street}, {suburb} NSW {pc}",
   "reported_type":reported,"beds":num(r"Bedrooms\s*(\d{1,2})\b"),"bathrooms":num(r"Bathrooms\s*(\d{1,2})\b"),
   "parking":num(r"(?:Car\s+Spaces|Parking\s+spaces)\s*(\d{1,2})\b"),
   "guide_low":lo,"guide_high":hi,"price_text":label[:150],
   "source_saved_search":subject[:150],
   "source_email_id":str(e.get("id") or e.get("message_id") or "")[:100],
   "source_email_ts":str(e.get("email_ts") or e.get("date") or "")[:40],
   "source":"Owner's REA first-party saved-search email",
   "status":"EMAIL_ALERT_NOT_AGENT_VERIFIED","title_type":"UNKNOWN"})
 return results
def is_alert(e):
 sender=str(e.get("from") or e.get("from_") or "").casefold()
 subject=str(e.get("subject","")).casefold()
 return any(k in sender for k in ("@campaign.realestate.com.au","@email.realestate.com.au")) and ("new to market" in subject or subject.startswith("check out "))
def parse_email(e):
 subject=str(e.get("subject",""))
 if not is_alert(e):return []
 raw=str(e.get("body") or "")
 # Gmail connector plain-text bodies (no markdown links) use a different layout.
 if not NAME.search(raw):return parse_plain(raw,subject,e)
 results=[]
 previous_end = 0
 for hit in NAME.finditer(raw):
  aft=raw[hit.end():hit.end()+130]
  match=re.match(r"(?:\s*(\d{1,2})\b)?(?:\s+(\d{1,2})\b)?(?:\s+(\d{1,2})\b)?",aft)
  lines=[line.strip() for line in raw[max(previous_end,hit.start()-250):hit.start()].splitlines() if line.strip()]
  priced=[line for line in lines[-4:] if "$" in line]
  previous_end = hit.end()
  label=priced[-1] if priced else next((v for v in reversed(lines[-4:]) if "contact" in v.lower() or "auction" in v.lower()), "")
  lo,hi=parse_price(label)
  name=" ".join(hit.group(1).split())
  # Canonical NSW address when the alert omits state (existing alerts are NSW).
  name=re.sub(r",\s*([^,]+),\s*NSW\s+(\d{4})$",r", \1 NSW \2",name,flags=re.I)
  typem=re.match(r"\s*[•·]\s*([^\n]+)",aft[match.end():])
  reported=typem.group(1).strip() if typem else "Unknown"
  # Saved-search name is not proof of the individual dwelling category.
  if reported.casefold() not in ("house","townhouse","villa","duplex","semi-detached","apartment","unit","flat"):reported="Unknown"
  results.append({"address":name,
   "reported_type":reported,"beds":int(match[1]) if match[1] else None,"bathrooms":int(match[2]) if match[2] else None,"parking":int(match[3]) if match[3] else None,
   "guide_low":lo,"guide_high":hi,
   "price_text":label[:150],
   "source_saved_search":subject[:150],
   "source_email_id":str(e.get("id") or e.get("message_id") or "")[:100],
   "source_email_ts":str(e.get("email_ts") or e.get("date") or "")[:40],
   "source":"Owner's REA first-party saved-search email",
   "status":"EMAIL_ALERT_NOT_AGENT_VERIFIED",
   "title_type":"UNKNOWN"})
 return results
def merge(messages):
 file=DATA/"rea_saved_search_alerts_latest.json"
 previous=json.loads(file.read_text()) if file.exists() else {"candidates":[]}
 latest={}
 for x in previous.get("candidates",[]):latest[norm(x["address"])]=x
 fresh_count=0
 known_ids=set(previous.get("imported_email_ids",[]))
 newly_read=0;unparsed=[]
 for email in messages:
  eid=str(email.get("id") or "")
  if not eid or eid in known_ids:continue
  # Mark an alert as read only after it gave at least one home. Otherwise the next run tries it again.
  try:found=parse_email(email)
  except Exception as error:found=[];print("ALERT_PARSE_ERROR",eid,type(error).__name__)
  if is_alert(email) and not found:unparsed.append(eid);continue
  known_ids.add(eid);newly_read+=1
  for x in found:
   key=norm(x["address"]);old=latest.get(key)
   # Prefer newest dated email, do not make stale results appear current.
   if not old or str(x["source_email_ts"])>str(old.get("source_email_ts") or "") or (str(x["source_email_ts"])==str(old.get("source_email_ts") or "") and x["reported_type"]!="Unknown" and old.get("reported_type","Unknown")=="Unknown"):
    latest[key]=x;fresh_count+=1
 if fresh_count:
  stamp=datetime.datetime.now(ZoneInfo("Australia/Sydney")).strftime("%Y%m%d_%H%M%S")
  if file.exists():
   shutil.copy2(file,DATA/("rea_saved_search_alerts_backup_"+stamp+".json"))
 result={"as_of":datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(),
  "source_scope":"Private owner-authorised REA alert emails; not a live full portal listing feed",
  "email_messages_read":previous.get("email_messages_read",0)+newly_read,
  "imported_email_ids":sorted(known_ids),
  "unparsed_alert_ids":sorted(unparsed),
  "unique_addresses":len(latest),
  "fresh_or_updated_address_observations":fresh_count,
  "candidates":sorted(latest.values(),key=lambda x:str(x.get("source_email_ts") or ""),reverse=True)}
 tmp=file.with_suffix(".tmp");tmp.write_text(json.dumps(result,indent=2)+"\n");tmp.replace(file)
 print("IMPORTED",len(messages),"emails, updated",fresh_count,"addresses, all",len(latest),file)
 if unparsed:print("WARNING",len(unparsed),"alert emails gave no homes and will be tried again")
def main():
 p=argparse.ArgumentParser()
 p.add_argument("--input",required=True,help="Owner-authorised Gmail message JSON file on local Mac")
 args=p.parse_args()
 path=pathlib.Path(args.input).expanduser().resolve()
 if not path.is_file() or path.stat().st_size>18000000:raise SystemExit("Missing or oversized input JSON")
 data=json.loads(path.read_text())
 emails=data.get("emails") if isinstance(data,dict) else data
 if not isinstance(emails,list):raise SystemExit("Expected emails array")
 merge(emails)
if __name__=="__main__":main()
