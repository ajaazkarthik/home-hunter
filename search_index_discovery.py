#!/usr/bin/env python3
"""Licensed search-index leads from Tavily.

Only runs with user's own API key. Request budget <=65 basic queries/run, <=260
credits in typical four-run month (within free 1000 credits/month). Never fetches
publisher pages, bulk mirrors copyrighted listings or claims live availability.
Store URLs, headline and a short index excerpt only; no price/beds claims from
unverified web snippets.
"""
import argparse,csv,datetime,html,json,os,pathlib,re,time,urllib.parse,urllib.request,urllib.error
from zoneinfo import ZoneInfo
from property_policy import OWNER_SEARCH_POLICY
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
DEST=DATA/"search_index_discovery_current.json"
REPORT=ROOT/"reports"/"search_index_discovery.html"
ENDPOINT="https://api.tavily.com/search"
LIMIT=60
def now():return datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds")
def areas():
 entries={}
 with (DATA/"suburb_discovery_shortlist.csv").open(newline="") as fp:
  for row in csv.DictReader(fp):
   name=row.get("suburb","").strip();pc=row.get("postcode","").strip()
   if name and pc and pc.isdecimal() and name.lower() not in entries:entries[name.lower()]=(name,pc)
 leads=json.loads((DATA/"property_first_candidates.json").read_text()) if (DATA/"property_first_candidates.json").exists() else {"rows":[]}
 for r in leads.get("rows",[]):
  suburb=r.get("suburb","")
  m=re.search(r"\bNSW\s+(\d{4})\b",r["address"],re.I)
  if suburb and m and suburb.lower() not in entries:
   entries[suburb.lower()]=(suburb,m.group(1))
 # Supply missing near-Parramatta high-priority suburbs from the NSW locality
 # reference, preserving their published postcodes (not invented postcodes).
 universe=DATA/"suburb_discovery_universe.json"
 if universe.exists():
  for x in json.loads(universe.read_text()).get("rows",[]):
   place=str(x.get("suburb") or "").strip();pc=str(x.get("postcode") or "").strip()
   if place and pc.isdecimal() and place.casefold() not in entries:entries[place.casefold()]=(place,pc)
 # Owner-preferred areas first without limiting discovery to a fixed whitelist.
 priority=[
   "westmead","wentworthville","south wentworthville","northmead","parramatta",
   "north parramatta","rydalmere","ermington","mays hill","harris park","pendle hill",
   "girraween","toongabbie","seven hills","merrylands","granville","blacktown",
   "carlingford","meadowbank","west ryde","ryde","north rocks","auburn",
   "woodcroft","marayong","doonside","quakers hill","schofields","parklea",
   "prospect","jordan springs","rooty hill","st marys","kingswood"]
 # Dated listing-discovery search must prioritize exact owner-loved locations,
 # not accidentally exhaust 60 free API queries in remote localities.
 return sorted(entries.values(),key=lambda x:(priority.index(x[0].casefold()) if x[0].casefold() in priority else len(priority),x[0].casefold()))[:LIMIT]
def query(suburb,postcode):
 return f'NSW house townhouse villa apartment for sale 3 bedrooms 2 bathrooms parking under $1,000,000 "{suburb}" {postcode}'
def call(key,term):
 body={"query":term,"search_depth":"basic","max_results":10,"topic":"general",
       "include_answer":False,"include_raw_content":False,"include_images":False,
       "include_usage":True,"country":"australia","language":"en"}
 req=urllib.request.Request(ENDPOINT,data=json.dumps(body).encode(),method="POST",
       headers={"Authorization":"Bearer "+key,"Content-Type":"application/json",
                "Accept":"application/json","User-Agent":"NSWFirstHomeHunter personal source discovery"})
 with urllib.request.urlopen(req,timeout=24) as r:response=json.load(r)
 if not isinstance(response.get("results"),list):raise RuntimeError("Provider returned no results[]")
 return response
def run(dry_run=False):
 zones=areas()
 key=os.environ.get("TAVILY_API_KEY","").strip()
 if dry_run:
  print(json.dumps({"dry_run":True,"queries":len(zones),"estimated_basic_search_credits":len(zones),
       "source":"Tavily Search official API", "sample":[query(*p) for p in zones[:8]]},indent=2));return
 result={"checked_on":now(),"source":"Tavily Search official API","source_url":"https://docs.tavily.com/documentation/api-reference/endpoint/search",
  "scope":"Search-index links only; NOT an agent-approved live property inventory",
  "provider_configured":bool(key),"query_count_planned":len(zones),
  "query_count_completed":0,"credits_reported":0,"lookups":[],"status":"NOT_CONNECTED_NO_TAVILY_API_KEY"}
 if key:
  for suburb,pc in zones:
   if result["query_count_completed"]>=LIMIT:break
   term=query(suburb,pc)
   try:
    reply=call(key,term)
   except (urllib.error.HTTPError,urllib.error.URLError,ValueError,RuntimeError) as exc:
    result["status"]="PARTIAL_PROVIDER_OR_RATE_LIMIT_ERROR"
    result["last_error"]=str(exc)[:160]
    break
   selected=[]
   for item in reply.get("results",[]):
    url=item.get("url") or ""
    u=urllib.parse.urlparse(url)
    if u.scheme not in ("http","https") or not u.hostname:continue
    selected.append({"url":url,"title":str(item.get("title") or "")[:150],
     "short_search_excerpt":str(item.get("content") or "")[:160],
     "is_confirmed_live_sale":False,"beds_baths_price_verified":False})
   result["lookups"].append({"area":suburb,"postcode":pc,"query":term,"results":selected})
   result["query_count_completed"]+=1
   result["credits_reported"]+=int(reply.get("usage",{}).get("credits",1))
   result["status"]="SEARCH_INDEX_RESULTS__NOT_VERIFIED_ACTIVE_LISTINGS"
   time.sleep(0.6)
 DEST.write_text(json.dumps(result,indent=2)+"\n")
 print("TAVILY_INDEX",result["status"],"queried",result["query_count_completed"],
  "links",sum(len(q["results"]) for q in result["lookups"]),"credits",result["credits_reported"])
 return result
def html_report(d):
 def e(x):return html.escape(str(x),quote=True)
 css="body{font:14px/1.5 system-ui,sans-serif;max-width:1250px;margin:20px auto;background:#f5f7fa;padding:16px;color:#253044}section{background:#fff;border:1px solid #e4e8ee;border-radius:11px;padding:16px;margin-bottom:16px}a{color:#2257ad}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #e8ebef;padding:8px;text-align:left;vertical-align:top}.alert{background:#fff6e7;border-left:3px solid #bb8130;padding:9px}"
 out=["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Wider web-search discovery</title><style>"+css+"</style></head><body>"]
 out.append("<section><h1>Search-index property discovery</h1><p>Status: <strong>"+e(d["status"])+"</strong>. This is an official general web-search API adapter, not a crawler for Domain/REA/Homely/View. It can uncover indexed property URLs across up to "+str(d["query_count_planned"])+" sourced NSW areas each refresh, then needs a human/agent confirmation of any price, availability, title and bedrooms/bathrooms.</p><p class='alert'>Configured API key: "+e(d["provider_configured"])+". "+e(d["query_count_completed"])+" searches actually run and "+e(d["credits_reported"])+" credits reported. Tavily free Researcher API advertises 1000 monthly credits with no card; a basic search costs one. No API account/key provided today, so no search API call or fee was made.</p><p>Official <a href='https://www.tavily.com/pricing'>Tavily pricing</a> · <a href='https://docs.tavily.com/documentation/api-reference/endpoint/search'>search API reference</a></p></section>")
 for z in d["lookups"]:
  out.append("<section><h2>"+e(z["area"])+" NSW "+e(z["postcode"])+"</h2><table><tr><th>Search index link</th><th>Excerpt — unverified</th></tr>")
  for x in z["results"]:
   out.append("<tr><td><a rel='noopener noreferrer' target='_blank' href='"+e(x["url"])+"'>"+e(x["title"])+"</a></td><td>"+e(x["short_search_excerpt"])+"</td></tr>")
  out.append("</table></section>")
 out.append("<p>Even when live API is connected, this is a discovery supplement, not complete NSW currently listed home inventory. Registered title/flood/peak commute still need original evidence.</p></body></html>")
 REPORT.write_text("\n".join(out))
if __name__=="__main__":
 parser=argparse.ArgumentParser()
 parser.add_argument("--dry-run",action="store_true")
 args=parser.parse_args()
 r=run(args.dry_run)
 if r:html_report(r)
