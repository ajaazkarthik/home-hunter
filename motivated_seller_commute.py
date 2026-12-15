#!/usr/bin/env python3
"""Bounded official Transit NSW individual-building planned journeys for urgent seller candidates."""
import json,datetime,pathlib,os
from zoneinfo import ZoneInfo
from commute_official import load_api_key, call_api, query_parameters, summaries, PARRAMATTA_BENCHMARK
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/'data'
TARGETS=[
 ('27/10 Abraham Street, Rooty Hill NSW 2766','townhouse',60),
 ('6/24 Blenheim Avenue, Rooty Hill NSW 2766','townhouse',60),
 ('43 Cribbin Street, Marsden Park NSW 2765','townhouse',60),
 ("10/28 O'Brien Street, Mount Druitt NSW 2770",'townhouse',60),
 ('6/67 Orwell Street, Blacktown NSW 2148','townhouse',60),
 ('8/175 Reservoir Road, Blacktown NSW 2148','townhouse',60),
 ('1/5 Tenby Street, Blacktown NSW 2148','townhouse',60),
]
source=json.loads((DATA/'nsw_official_parcels_current.json').read_text())
idx={x['address'].lower():x for x in source['properties']}
key=load_api_key()
if not key:raise SystemExit('TfNSW user API key unavailable; do not invent journeys')
travel_date=datetime.date(2026,11,25)
now=datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(timespec='seconds')
output={'checked_on':now,'trip_date':'2026-11-25','reference':'Central Parramatta not actual office','source':'https://api.transport.nsw.gov.au/v1/tp/trip','warning':'Official *planned* point-to-CBD public transport, not actual commute, walking to office or peak driving','rows':[]}
path=DATA/'motivated_seller_commute_20261124.json'
for address,typ,limit in TARGETS:
 p=idx.get(address.lower()) or {}
 loc=(p.get('lat'),p.get('lon'))
 item={'address':address,'type':typ,'target_minutes_each_way':limit,'source_coordinate_status':p.get('verification'),'lat':loc[0],'lon':loc[1],'am':None,'pm':None,'status':'NO_GOVERNMENT_ADDRESS_POINT'}
 if all(isinstance(v,(float,int)) for v in loc):
  item['status']='API_UNAVAILABLE_OR_PARTIAL'
  for mode,o,d,t in [('am',loc,PARRAMATTA_BENCHMARK,'0730'),('pm',PARRAMATTA_BENCHMARK,loc,'1730')]:
   try:
    trip=call_api(query_parameters(o,d,travel_date,t),key)
    options=summaries(trip)
    item[mode]=options[0]['planned_minutes'] if options else None
    item[mode+'_options']=options[:4]
   except Exception as e:item[mode+'_error']=str(e)[:140]
  if all(isinstance(item[k],(int,float)) for k in ('am','pm')):
   item['status']='PLANNED_WITHIN_TARGET__NOT_FULL_OFFICE_COMMUTE' if max(item['am'],item['pm'])<=limit else 'PLANNED_OVER_TARGET'
 output['rows'].append(item)
 tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(output,indent=2)+'\n');os.replace(tmp,path)
 print('TRIP',address,item['status'],item['am'],item['pm'],flush=True)
print('RECEIPT',path,'POINTS',len(output['rows']))
