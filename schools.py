#!/usr/bin/env python3
"""Read NSW Department of Education open school master data. No NAPLAN inference."""
import csv,datetime,json,pathlib,urllib.request,io
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
URL="https://data.nsw.gov.au/data/dataset/78c10ea3-8d04-4c9c-b255-bbf8547e37e7/resource/3e6d5f6a-055c-440d-a690-fc0537c31095/download/master_dataset.csv"
NAMES={"Jordan Springs Public School","Rooty Hill Public School","Glenmore Park High School","St Clair High School","St Clair Public School","Glenmore Park Public School","Blackwell Public School","Westmead Public School","Kingswood Public School","Quakers Hill Public School","Doonside Public School","Caddies Creek Public School","Girraween Public School","Seven Hills North Public School","Penrith South Public School","Meadowbank Public School","West Ryde Public School","Ryde Public School","Eastwood Public School","Eastwood Heights Public School","Epping Public School","Epping West Public School","Carlingford West Public School","Carlingford Public School","Wentworth Point Public School","Denistone East Public School","Marsden High School","Northmead Public School","Rydalmere Public School","Rydalmere East Public School","Quakers Hill East Public School","Ermington Public School"}
cfg=json.loads((ROOT/"config.json").read_text())
TARGET_SUBURBS={v.casefold() for v in cfg["suburbs"]}
request=urllib.request.Request(URL,headers={"User-Agent":"NSWFirstHomeHunter/1.0"})
with urllib.request.urlopen(request,timeout=30) as response:
 body=response.read(3_000_000)
reader=csv.DictReader(io.StringIO(body.decode("utf-8-sig")))
rows=[]
for x in reader:
 if not x.get("School_name","").strip() or not x.get("Town_suburb","").strip():continue
 rows.append({"school":x["School_name"].strip(),"suburb":x["Town_suburb"].strip(),"address":x["Street"].strip(),"postcode":x["Postcode"],"enrolment":x["latest_year_enrolment_FTE"],"ICSEA":x["ICSEA_value"],"opportunity_class":x["Opportunity_class"],"latitude":x["Latitude"],"longitude":x["Longitude"],"website":x["Website"],"data_date":x["Date_extracted"]})
result={"fetched_at":datetime.datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds"),"source":URL,"note":"ICSEA describes student educational background, NOT school quality or NAPLAN results; verify exact catchments at NSW School Finder.","schools":rows}
out=ROOT/"data"/"school_master.json"
if len(rows)<1500:raise RuntimeError("Unexpected NSW school inventory size; prior file retained")
tmp=out.with_suffix(".tmp");tmp.write_text(json.dumps(result,indent=2)+"\n");tmp.replace(out)
print("SCHOOLS",len(rows),out)
