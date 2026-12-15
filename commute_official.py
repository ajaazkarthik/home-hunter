#!/usr/bin/env python3
"""Official TfNSW transit journey evidence adapter, NOT a peak traffic predictor.

Requires the user's own free TfNSW Open Data developer API key. Without one,
records a clear missing-key blocker. Plans next weekday AM home->Parramatta
and PM Parramatta->home, anchored to Parramatta CBD only until the user's exact
destination is provided. Even two short published transit journeys are not
a certificate of on-time, school-drop-off-adjusted commuting.
"""
import datetime,json,os,pathlib,stat,urllib.error,urllib.parse,urllib.request
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
OUT=DATA/"tfnsw_commute_evidence.json"
API="https://api.transport.nsw.gov.au/v1/tp/trip"
PARRAMATTA_BENCHMARK=(-33.8145,151.0065) # Central Parramatta reference, NOT office door.
TZ=ZoneInfo("Australia/Sydney")
def next_weekday():
 d=datetime.datetime.now(TZ).date()+datetime.timedelta(days=1)
 while d.weekday()>4:d+=datetime.timedelta(days=1)
 return d
def coord(lat,lon):
 if not (-38<float(lat)<-28 and 140<float(lon)<155):raise ValueError("NSW lat/lon outside expected range")
 return f"{float(lon):.6f}:{float(lat):.6f}:EPSG:4326"
def query_parameters(origin,destination,date,hhmm):
 return {"outputFormat":"rapidJSON","coordOutputFormat":"EPSG:4326",
   "depArrMacro":"dep","itdDate":date.strftime("%Y%m%d"),"itdTime":hhmm,
   "type_origin":"coord","name_origin":coord(*origin),"type_destination":"coord",
   "name_destination":coord(*destination),"TfNSWTR":"true"}
def call_api(params,key):
 if not key:raise ValueError("TFNSW_API_KEY not configured")
 req=urllib.request.Request(API+"?"+urllib.parse.urlencode(params),
   headers={"Authorization":"apikey "+key,"Accept":"application/json","User-Agent":"NSWFirstHomeHunter/1.0 personal research"})
 with urllib.request.urlopen(req,timeout=24) as f:payload=json.load(f)
 if not isinstance(payload,dict) or not isinstance(payload.get("journeys"),list):
  raise ValueError("TfNSW response missing journeys; do not invent times")
 # Preserve modest source material for verification, not as a proof of reliability.
 return payload
def _parse_time(iso):
 if not iso:return None
 try:return datetime.datetime.fromisoformat(iso.replace("Z","+00:00"))
 except (TypeError,ValueError):return None
def summaries(payload):
 out=[]
 for journey in payload.get("journeys",[])[:8]:
  legs=journey.get("legs") or []
  if not legs:continue
  first=legs[0];last=legs[-1]
  origin=first.get("origin") or {};destination=last.get("destination") or {}
  a=_parse_time(origin.get("departureTimePlanned"))
  b=_parse_time(destination.get("arrivalTimePlanned"))
  if not (a and b):continue
  duration=(b-a).total_seconds()/60
  if not 1<duration<500:continue
  out.append({"planned_departure":a.isoformat(),"planned_arrival":b.isoformat(),
   "planned_minutes":round(duration,1),"number_of_legs":len(legs),
   "source":"TfNSW official Trip Planner API: itinerary proposal",
   "door_to_door_office_and_school_run_verified":False})
 return sorted(out,key=lambda x:x["planned_minutes"])
KEY_FILE=pathlib.Path.home()/".config/nsw-first-home-hunter/tfnsw_api_key"
def load_api_key(key_file=None):
 # The Mac weekly job does not inherit interactive shell environment variables.
 # Read a user-owned, private token file without ever printing or copying the token into reports.
 env=os.environ.get("TFNSW_API_KEY","").strip()
 if env:return env
 path=KEY_FILE if key_file is None else pathlib.Path(key_file)
 try:
  info=path.lstat()
  if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.getuid() or info.st_mode & 0o077:
   return ""
  value=path.read_text().strip()
  return value if value and not any(c.isspace() for c in value) else ""
 except OSError:return ""
def run():
 key=load_api_key()
 parcel=json.loads((DATA/"nsw_official_parcels_current.json").read_text())
 day=next_weekday()
 entries=[]
 for p in parcel.get("properties",[]):
  address=p["address"]
  if not (isinstance(p.get("lat"),(int,float)) and isinstance(p.get("lon"),(int,float))):
   entries.append({"address":address,"status":"BLOCKED_NO_OFFICIAL_ADDRESS_COORDINATE","am":[],"pm":[]})
   continue
  if not key:
   entries.append({"address":address,"status":"BLOCKED_TFNSW_API_KEY_REQUIRED","am":[],"pm":[]})
   continue
  loc=(p["lat"],p["lon"])
  item={"address":address,"status":"PARTIAL_PLANNED_TRANSIT_JOURNEYS__NOT_OFFICE_COMMUTE_CERTIFIED","am":[],"pm":[]}
  for name,orig,dest,tm in (
   ("am",loc,PARRAMATTA_BENCHMARK,"0730"),
   ("pm",PARRAMATTA_BENCHMARK,loc,"1730")):
   params=query_parameters(orig,dest,day,tm)
   try:
    data=call_api(params,key)
    item[name]=summaries(data)
    if not item[name]:item["status"]="MISSING_OR_UNPARSABLE_TFNSW_JOURNEY"
   except Exception as ex:
    item["status"]="TFNSW_API_REQUEST_FAILED_OR_RATE_LIMITED"
    item[name+"_error"]=str(ex)[:160]
  entries.append(item)
 result={"checked_on":datetime.datetime.now(TZ).isoformat(timespec="seconds"),
   "journey_date":day.isoformat(),"destination":"Central Parramatta reference coordinates only; exact workplace NOT provided",
   "source":API,"authorization":"USER_TFNSW_API_KEY_PRESENT" if key else "NO_API_KEY",
   "travel_times_are_official_planned_itineraries_not_actual_peak_road_traffic":True,
   "results":entries}
 OUT.write_text(json.dumps(result,indent=2)+"\n")
 print("TFNSW",result["authorization"],"addresses",len(entries),
       "itineraries",sum(bool(x.get("am")) and bool(x.get("pm")) for x in entries))
 return result
if __name__=="__main__":run()
