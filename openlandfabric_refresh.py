"""Documented anonymous G-NAF geocoding; conservative exact address matching.
Does not certify title, ownership or strata lot identity; never uses candidates for mail.
"""
import csv,datetime,json,pathlib,re,time,urllib.parse,urllib.request
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
OUT=ROOT/'data/openlandfabric_evidence.json'
BASE='https://openlandfabric.org/geocode'
def norm(s):return re.sub(r'[^a-z0-9/]','',s.casefold())
def query(address):
 url=BASE+'?'+urllib.parse.urlencode({'q':address})
 req=urllib.request.Request(url,headers={'User-Agent':'NSWFirstHomeHunter/1.0 (private buyer research)'})
 with urllib.request.urlopen(req,timeout=15) as f:
  d=json.loads(f.read(1_000_000))
 candidates=[x for x in d.get('results',[]) if norm(x.get('address',''))==norm(address)]
 out={'address':address,'source':url,'checked_on':datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(),'attribution':d.get('attribution'),'licence':d.get('licence'),'use_restriction':d.get('use_restriction'),'status':'NO_UNAMBIGUOUS_MATCH'}
 if len(candidates)!=1 or not d.get('number_matched'):return out
 c=candidates[0]
 if not isinstance(c.get('lat'),(int,float)) or not isinstance(c.get('lon'),(int,float)):return out
 if d.get('number_match') not in ('exact','building'):return out
 out.update(status='BUILDING_POINT_ONLY' if '/' in address.split(',')[0] or d.get('number_match')=='building' else 'EXACT_ADDRESS_POINT',**{k:c.get(k) for k in ('address_id','lat','lon','legal_parcel_id','parcel_id','gnaf_confidence')},parcel_source=c.get('parcel',{}).get('href'),note=d.get('note','G-NAF match; legal parcel identifier is a lead only, not registered title.'))
 return out
def main():
 old=json.loads(OUT.read_text()) if OUT.exists() else {'rows':[],'attempts':[]}
 rows={x['address']:x for x in old['rows']}
 targets=[r['address'] for r in csv.DictReader((ROOT/'reports/buyer_summary.csv').open()) if 'shortlist' in r['tier'].lower()]
 failures=0
 for a in targets:
  prev=rows.get(a)
  if prev:
   try:
    if (datetime.datetime.now(ZoneInfo('Australia/Sydney'))-datetime.datetime.fromisoformat(prev['checked_on'])).days<14:continue
   except (ValueError,TypeError):pass
  try:r=query(a)
  except Exception as e:
   failures+=1;r={'address':a,'status':'FAILED','error':str(e)[:180],'checked_on':datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat()}
   if '429' in str(e) or '403' in str(e):
    old['attempts'].append(r);break
  old['attempts'].append(r)
  if r['status']!='FAILED' or a not in rows:rows[a]=r
  print(a,r['status'],r.get('legal_parcel_id'),flush=True);time.sleep(0.7)
 old.update(generated=datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(),evidence_date=max((r.get('checked_on','') for r in rows.values() if r.get('status') in ('EXACT_ADDRESS_POINT','BUILDING_POINT_ONLY')),default=None),rows=list(rows.values()),scope='Shortlisted exact addresses only; separate from official cadastral confirmation and no lot area attributed to units.')
 tmp=OUT.with_suffix('.tmp');tmp.write_text(json.dumps(old,indent=2));tmp.replace(OUT)
 print('FABRIC',sum(r['status'] in ('EXACT_ADDRESS_POINT','BUILDING_POINT_ONLY') for r in rows.values()),'usable of',len(rows))
 if failures:raise SystemExit(1)
if __name__=='__main__':main()
