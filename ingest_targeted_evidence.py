#!/usr/bin/env python3
"""Merge same-day officially checked targeted near-Parramatta transit/map point evidence.

Do not promote unverified legal strata lots, mapped point checks, or planned
public transport into purchase clearance. Source evidence must be same day and
from NSW government address match; existing enrichments are preserved.
"""
import datetime,json,pathlib,re
from zoneinfo import ZoneInfo
R=pathlib.Path(__file__).resolve().parent;D=R/'data'
now=datetime.datetime.now(ZoneInfo('Australia/Sydney'))
today=now.date().isoformat()
def normal(s):return re.sub(r'[^a-z0-9]','',re.sub(r'\bnsw\b','',str(s).lower()))
def load(name):return json.loads((D/name).read_text())
def save(name,obj):
 p=D/name;tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(obj,indent=2)+'\n');tmp.replace(p)
def matching(x):return str(x.get('checked_on') or '')[:10]==today
comm=load('westmead_gap_commutes_20261122.json')
haz=load('westmead_gap_hazard_20261122.json')
if not matching(comm) or not matching(haz):print('TARGETED_EVIDENCE_STALE: no point/commute merge');raise SystemExit(0)
official={normal(x['address']):x for x in load('nsw_official_parcels_current.json')['properties']}
h={normal(x['address']):x for x in haz['rows']}
doc=load('candidate_enrichment_current.json')
records={normal(x['address']):x for x in doc.get('rows',[])}
count=0
for trip in comm['rows']:
 k=normal(trip['address'])
 loc=official.get(k);mapcheck=h.get(k)
 if not loc or not mapcheck or not str(loc.get('verification','')).startswith('ADDRESS_POINT_MATCHED') or not isinstance(loc.get('lat'),(int,float)) or not matching({'checked_on':mapcheck['flood'].get('checked_on','')}):continue
 am=trip.get('to_parramatta_minutes');pm=trip.get('from_parramatta_minutes')
 if trip.get('status')!='PLANNED_ROUTE_FOUND_ONLY' or not (isinstance(am,(int,float)) and isinstance(pm,(int,float)) and 0<am<500 and 0<pm<500):continue
 current=records.get(k,{})
 r={**current,'address':trip['address'],'lat':loc['lat'],'lon':loc['lon'],'coordinate_source':'NSW Spatial Services',
    'address_scope':loc['verification'],
    'evidence_claim':'BUILDING POINT, not registered individual lot; planned TfNSW weekday central Parramatta journey, not actual workplace or road commute',
    'transport':{'address':trip['address'],'checked_on':comm['checked_on'],'journey_date':comm['trip_date'],
      'am':[{'planned_minutes':am,'source':'Direct officially planned TfNSW weekday summary retained as scalar in owner eyewitness gap research; full leg itinerary not stored','door_to_door_office_and_school_run_verified':False}],
      'pm':[{'planned_minutes':pm,'source':'Direct officially planned TfNSW weekday summary retained as scalar in owner eyewitness gap research; full leg itinerary not stored','door_to_door_office_and_school_run_verified':False}],
      'status':'PLANNED_ONLY__DOOR_TO_DOOR_NOT_VERIFIED',
      'coordinate_source':'NSW Spatial Services building point'},
    'hazard_rail':{**(current.get('hazard_rail') or {}),
       'address':trip['address'],'lat':loc['lat'],'lon':loc['lon'],
       'flood':mapcheck['flood'],'bushfire':mapcheck['bushfire'],
       'rail':(current.get('hazard_rail') or {}).get('rail',{})},
    'school_catchments':current.get('school_catchments',{}),
    'crime_hotspots':current.get('crime_hotspots',{}),
    'poi':current.get('poi',{})}
 records[k]=r;count+=1
doc['rows']=list(records.values());doc['generated']=now.isoformat()
doc['targeted_gap_import']='Official NSW building points + TfNSW planned commute scalar and NSW planning point overlays, no registered title/purchase clearance'
save('candidate_enrichment_current.json',doc)

# The same owner-guided 90-minute research also checked mapped flood and bushfire
# point intersections for specific NSW official address coordinates; preserve
# conservative red flags (not an insurance, council or registered title clearance).
try:
 house_doc=load('houses_90min_hazard_20261122.json')
 house_routes=load('new_jordan_springs_90min_commutes_20261122.json')
except FileNotFoundError:
 house_doc={'checked_on':'','rows':[]};house_routes={'checked_on':'','rows':[]}
if matching(house_doc):
 coords=official
 trip_by={normal(x['address']):x for x in house_routes.get('rows',[])} if matching(house_routes) else {}
 for info in house_doc.get('rows',[]):
  k=normal(info['address']);o=coords.get(k)
  if not o or not str(o.get('verification','')).startswith('ADDRESS_POINT_MATCHED') or not isinstance(o.get('lat'),(int,float)) or not isinstance(o.get('lon'),(int,float)):continue
  if not matching(info.get('flood',{})) or not matching(info.get('bushfire',{})):continue
  old=records.get(k,{})
  v={**old,'address':info['address'],'lat':o['lat'],'lon':o['lon'],'coordinate_source':'NSW Spatial Services',
     'address_scope':o['verification'],'house_90min_hazard_note':'Mapped NSW government address point only. Bushfire mapped = compulsory review. No full legal/council/flood insurance clearance.',
     'hazard_rail':{**(old.get('hazard_rail') or {}),'address':info['address'],'lat':o['lat'],'lon':o['lon'],
       'flood':info['flood'],'bushfire':info['bushfire'],'rail':(old.get('hazard_rail') or {}).get('rail',{})},
     'school_catchments':old.get('school_catchments',{}),'crime_hotspots':old.get('crime_hotspots',{}),'poi':old.get('poi',{})}
  t=trip_by.get(k)
  if t and t.get('am') and t.get('pm'):
   v['transport']={'address':info['address'],'checked_on':house_routes['checked_on'],'journey_date':t['date'],
     'am':t['am'],'pm':t['pm'],'source':'TfNSW official scheduled planned itinerary (not driving/office door)',
     'coordinate_source':'NSW government address point','status':'PLANNED_ONLY__DOOR_TO_DOOR_NOT_VERIFIED'}
  records[k]=v
  count+=1
 doc['rows']=list(records.values());doc['generated']=now.isoformat()
 doc['house_90min_government_point_import']='Includes no-hit and mapped bushfire buffer review, NOT site clearance'
 save('candidate_enrichment_current.json',doc)
print('TARGETED_EVIDENCE_IMPORTED',count,'government point checks (incl Jordan Springs bushfire), not legal clearance')
