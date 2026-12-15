"""Evidence-gated site ranking. Mapped indicators are not statutory clearance."""
import math
VERSION='family_overlay_v1'
CORE=('zoning','epi_heritage','state_heritage','floor_space_ratio','height_control','minimum_lot_size','epa_notified_sites','electricity_lines','land_acquisition','acid_sulfate_soils','airport_noise','salinity','riparian_lands','terrestrial_biodiversity','historical_fire','hydro_context','estuary_catchment','mapped_easement','road_context','road_crash_history','bus_service')
OPTIONAL=('terrain','nearby_development_applications','traffic_volume','solar_geometry','rear_orientation','lot_slope','air_quality','school_enrolment_profile','digital_connectivity','historical_peak_road_travel','elvis_shading')
HITS={'epi_heritage':-3,'state_heritage':-4,'land_acquisition':-5,'acid_sulfate_soils':-1,'airport_noise':-2,'salinity':-1,'riparian_lands':-3,'terrestrial_biodiversity':-1,'mapped_easement':-3}
CONTROLS={'floor_space_ratio':'Floor-space control is not existing-home compliance.','height_control':'Height limit alone says nothing about approved existing dwelling.','minimum_lot_size':'Subdivision control is not proof an existing lot is unlawful.','estuary_catchment':'Regional watershed is not parcel drainage or flood evidence.'}
PROX={'epa_notified_sites':('NOTIFIED_SITE_WITHIN_1KM','NO_MAPPED_NOTIFIED_POINT_WITHIN_1KM',200,-1.5,'EPA notified-site proximity; not contamination at subject.'),'electricity_lines':('MAPPED_LINE_WITHIN_1KM','NO_MAPPED_LINE_WITHIN_1KM',100,-1,'Mapped line proximity; visual/title diligence, not EMF exposure.'),'hydro_context':('MAPPED_HYDRO_LINE_WITHIN_500M','NO_MAPPED_HYDRO_LINE_WITHIN_500M',50,-1,'Mapped waterway proximity; not a flood finding.')}
PARTIAL={'nearby_development_applications':('CACHED_COUNCIL_WINDOW','PARTIAL_OR_UNCOVERED_COUNCIL'),'traffic_volume':('NEARBY_MEASURED_STATION','NO_QUALIFYING_STATION_WITHIN_2KM'),'solar_geometry':('ASTRONOMICAL_POTENTIAL_ONLY',),'rear_orientation':('REAR_DIRECTION_PROXY',),'lot_slope':('MAPPED_LOT_SLOPE_PROXY',),'air_quality':('PARTIAL_STATION_CONTEXT',),'school_enrolment_profile':('NSW_SCHOOL_PROFILE_AVAILABLE',)}
def num(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def assess(context):
 rows={}
 for f in CORE+OPTIONAL:
  q=context.get(f) or {};s=q.get('status');p=0;why='Unavailable or unqualified; neutral, not clearance.';state='unavailable_neutral'
  if f in HITS or f in CONTROLS or f in ('zoning','historical_fire'):
   attrs=[m['attributes'] for m in q.get('matches',[]) if isinstance(m,dict) and isinstance(m.get('attributes'),dict) and m.get('attributes')]
   if s=='NO_POINT_INTERSECTION':
    state='mapped_no_hit';why='No mapped point intersection; neutral, not title clearance.'
   elif s in ('POINT_INTERSECTION','MULTIPLE_POINT_INTERSECTIONS') and attrs:
    state='mapped_context'
    if f in HITS:p=HITS[f];state='mapped_caution';why='Mapped intersection; verify actual property implications.'
    elif f in CONTROLS:why=CONTROLS[f]
    elif f=='historical_fire':
     types={str(a.get('fire_type','')).strip().lower() for a in attrs}
     if types & {'bushfire','wildfire'}:p=-2;state='mapped_caution';why='Historical wildfire perimeter, not current fire risk.'
     else:why='Prescribed/other/unknown fire type; no wildfire deduction.'
    elif f=='zoning':
     codes={str(a.get('SYM_CODE') or a.get('LABEL') or '').upper() for a in attrs}-{''}
     if codes and codes<={'C1','C2','E1','E2','E3','E4','E5','IN1','IN2','IN3','IN4','SP1','SP2','SP3'}:p=-2;state='mapped_caution';why='Mapped zoning '+', '.join(sorted(codes))+'; confirm residential use, not legal determination.'
     else:why='Mapped zone '+(', '.join(sorted(codes)) or 'unclassified')+'; no automatic density penalty.'
  elif f in PROX:
   yes,no,limit,penalty,description=PROX[f]
   vals=[z['distance_m'] for z in q.get('nearest',[]) if isinstance(z,dict) and num(z.get('distance_m')) and z['distance_m']>=0]
   if s==no and q.get('count')==0:state='mapped_no_hit';why='No mapped feature in search radius; not clearance.'
   elif s==yes and vals:
    d=min(vals);state='mapped_context';why=f'Nearest mapped feature {d:g} m; outside close-proximity preference band.'
    if d<=limit:p=penalty;state='mapped_caution';why=f'{d:g} m: '+description
  elif f=='road_context' and s=='MAPPED_ROAD_CONTEXT':
   classes={z['hierarchy'] for z in q.get('address_street_matches',[]) if isinstance(z,dict) and z.get('hierarchy')}
   if classes:
    state='mapped_context';why='Matched street: '+', '.join(sorted(classes))+'. Not measured frontage noise.'
    if all(v.startswith(('Arterial','Primary','Distributor')) for v in classes):p=-4;state='mapped_caution';why+=' Major-road preference deduction.'
  elif f=='road_crash_history' and s=='REPORTED_CRASH_CONTEXT' and num(q.get('count_within_100m')) and q['count_within_100m']>=0:
   n=q['count_within_100m'];state='mapped_context';why=f'{n:g} reported crashes within 100 m; not probability.'
   if n>=3:p=-2;state='mapped_caution'
  elif f=='bus_service':
   if s=='NO_SCHEDULED_BOARDING_WITHIN_500M':state='mapped_context';why='No covered timetable boarding; no bonus or deduction.'
   elif s=='SCHEDULED_BOARDING_WITHIN_500M' and num(q.get('departures_7_to_9')) and q['departures_7_to_9']>=0:
    n=q['departures_7_to_9'];state='mapped_context';p=min(2,n*.35);why=f'{n:g} scheduled morning pickups; accessibility bonus.'
  elif f=='terrain' and s=='ELEVATION_AND_LOCAL_GRADIENT' and num(q.get('local_gradient_pct')) and q['local_gradient_pct']>=0:
   n=q['local_gradient_pct'];state='mapped_context';why=f'{n:g}% neighbourhood gradient; not lot survey.'
   if n>=10:p=-2;state='mapped_caution'
  elif f in PARTIAL and s in PARTIAL[f]:state='partial_context';why='Limited-scope evidence for diligence only; neutral.'
  rows[f]=dict(status=s or 'NO_STORED_OUTCOME',evidence=state,points=round(p,2),reason=why,source=q.get('source'),checked_at=q.get('checked_at'),document_digest=q.get('document_digest') or q.get('id_query_digest') or q.get('source_sha256') or q.get('sha256'))
 raw=round(sum(min(0,r['points']) for r in rows.values()),2);bonus=round(sum(max(0,r['points']) for r in rows.values()),2);deduction=max(-12,raw)
 return dict(version=VERSION,fields=rows,core_count=len(CORE),core_usable=sum(rows[f]['evidence']!='unavailable_neutral' for f in CORE),raw_deductions=raw,cap_adjustment=round(deduction-raw,2),deductions=deduction,bus_bonus=bonus,net=round(deduction+bonus,2))
