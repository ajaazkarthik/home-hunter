"""Versioned official tariff scenarios and verified valuation-map evidence.
Never substitute estimates for agent-reported charges. No REA or paid calls.
"""
import datetime,sqlite3,json,re,pathlib,collections,functools,urllib.request,urllib.parse
from contextlib import closing
from listing_facts import address_key
import property_size as ps
ROOT=ps.ROOT;DB=ps.DB
YEAR='2026-27'
WATER_URL='https://www.sydneywater.com.au/residential/accounts-billing/residential-pricing.html'
VAL='https://maps.six.nsw.gov.au/arcgis/rest/services/public/Valuation/MapServer/5/query'
PROP='https://portal.spatial.nsw.gov.au/server/rest/services/NSW_Land_Parcel_Property_Theme_multiCRS/FeatureServer/12/query'
RULES={
 'BLACKTOWN':{'multiplier':0.001581,'minimum':1261.0,'category':'Residential General, non-vacant','source':'https://www.blacktown.nsw.gov.au/files/assets/public/v/1/rates/srv-2026-submission-files/minutes-of-the-extraordinary-meeting-of-blacktown-city-council-held-on-13-july-2026.pdf','base_date':'1 July 2024','basis':'Adopted 13 July 2026, ordinary rates only; scheduled-land category excluded'},
 'LIVERPOOL':{'multiplier':0.000904,'fixed_base':708.0,'environment_multiplier':0.0000307,'example_waste':735.0,'example_stormwater':25.0,'category':'Residential','source':'https://www.liverpool.nsw.gov.au/council/rates','base_date':'1 July 2025','basis':'Published 2026-27 residential example; government rating-date metadata must match. Waste/stormwater are conditional example charges, not verified for this property'},
 'CITY OF PARRAMATTA':{'multiplier':0.00125977,'minimum':879.64,'category':'Residential','source':'https://www.cityofparramatta.nsw.gov.au/residents/rates/rates-frequently-asked-questions','base_date':'1 July 2024','basis':'Published adopted residential rate; 2024 valuation date to be confirmed against rating record'},
}
WATER={'metered':26.65,'unmetered':181.56,'unmetered_drought':200.93,'wastewater':189.88,'storm_house':30.26,'storm_unit':9.67,'usage_kl':3.41,'drought_usage_kl':3.84,'quarter_days':92,'annual_days':365,'source':WATER_URL,'effective_from':'2026-07-01','effective_to':'2027-06-30'}
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_official_fee_sources(source_id TEXT,version TEXT,payload TEXT NOT NULL,PRIMARY KEY(source_id,version));
CREATE TABLE IF NOT EXISTS monitor_land_value_evidence(dwelling_key TEXT,source_version TEXT,address TEXT,property_id INTEGER,status TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(dwelling_key,source_version));
CREATE TABLE IF NOT EXISTS monitor_official_outgoing_estimates(dwelling_key TEXT,version TEXT,field TEXT,status TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(dwelling_key,version,field));
CREATE TABLE IF NOT EXISTS monitor_official_fee_validation(dwelling_key TEXT,version TEXT,field TEXT,payload TEXT NOT NULL,PRIMARY KEY(dwelling_key,version,field));
"""
def connect():
 c=sqlite3.connect(DB,timeout=30);c.execute('PRAGMA busy_timeout=30000');c.executescript(SCHEMA);return c
def now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def save_source(c):
 for k,v in [('SYDNEY_WATER',WATER)]+list(RULES.items()):
  c.execute('INSERT OR REPLACE INTO monitor_official_fee_sources VALUES(?,?,?)',(k,YEAR,json.dumps(dict(v,checked_on='2026-12-13'))))
@functools.lru_cache(maxsize=1)
def boundaries():
 d=json.load(open(ROOT/'data/building_age_lga_boundaries.geojson'))
 out=[]
 for f in d['features']:
  g=f['geometry'];polys=g['coordinates'] if g['type']=='MultiPolygon' else [g['coordinates']]
  for p in polys:
   ring=p[0];xs=[a[0] for a in ring];ys=[a[1] for a in ring]
   out.append((f['properties']['LGANAME'],(min(xs),min(ys),max(xs),max(ys)),p))
 return out
def inside(x,y,ring):
 yes=False
 for a,b in zip(ring,ring[1:]+ring[:1]):
  if (a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]:yes=not yes
 return yes
def lga(d):
 points=[]
 for n in d.get('notes',[]):
  p=n.get('summary')
  if n.get('check')=='parcel' and isinstance(p,dict) and p.get('lat') and p.get('lon') and p.get('verification','').startswith('ADDRESS_POINT_MATCHED'):
   points.append((p['lon'],p['lat']))
 found=set()
 for x,y in points:
  for name,box,p in boundaries():
   if box[0]<=x<=box[2] and box[1]<=y<=box[3] and inside(x,y,p[0]) and not any(inside(x,y,h) for h in p[1:]):found.add(name)
 if len(found)==1:return next(iter(found))
 return None
def attached(d):
 return '/' in d['address'].split(',')[0] or d.get('category')=='townhouse' or bool((d.get('market',{}).get('strata_plan') or {}).get('plan'))
def water_scenarios(d):
 # No service/meter/catchment claim. Model explicitly conditional standard services.
 is_attached=attached(d)
 base=round(WATER['metered']+WATER['wastewater'],2)
 storm=WATER['storm_unit'] if is_attached else WATER['storm_house']
 amounts=[base,round(base+storm,2)]
 return dict(status='TARIFF_SCENARIO',source=WATER_URL,financial_year=YEAR,quarter_days=92,property_type_assumption='unit / low impact' if is_attached else 'house',metered_without_stormwater=amounts[0],metered_with_stormwater=amounts[1],metered_annual_without_stormwater=round(amounts[0]*365/92,2),metered_annual_with_stormwater=round(amounts[1]*365/92,2),unmetered_without_stormwater=round(WATER['unmetered']+WATER['wastewater'],2),unmetered_with_stormwater=round(WATER['unmetered']+WATER['wastewater']+storm,2),unmetered_drought_without_stormwater=round(WATER['unmetered_drought']+WATER['wastewater'],2),unmetered_drought_with_stormwater=round(WATER['unmetered_drought']+WATER['wastewater']+storm,2),usage_per_kl=WATER['usage_kl'],drought_usage_per_kl=WATER['drought_usage_kl'],note='Conditional Sydney Water connected water+wastewater scenario; individual meter, stormwater eligibility, provider, usage and strata billing not verified. Annual amounts prorated by 365/92, rounding may vary. No substitute for bill.')
def compare_water(w,q):
 if q.get('status')!='REPORTED' or q.get('period')!='QUARTER':return None
 a=q['amount_aud'];options=[w['metered_without_stormwater'],w['metered_with_stormwater']]
 # Range residual, not fitted estimate or validation of exact service.
 residual=round(a-max(options),2) if a>max(options) else round(a-min(options),2) if a<min(options) else 0
 return dict(reported_quarter=a,scenario_low=min(options),scenario_high=max(options),outside_range_aud=residual,within_1_aud=abs(residual)<=1,source_date=q.get('captured_at'),reported_source=q.get('url'))
def council_calc(rule,land_value):
 if 'fixed_base' in rule:return round(rule['fixed_base']+rule['multiplier']*land_value,2)
 return round(max(rule['minimum'],rule['multiplier']*land_value),2)
def current_tariff():
 return WATER['effective_from']<=datetime.date.today().isoformat()<=WATER['effective_to']
def estimate(d,fees=None):
 a=d['address'];k=address_key(a);w=water_scenarios(d);council=lga(d);rule=RULES.get(council)
 with closing(connect()) as c,c:
  save_source(c)
  val=c.execute('SELECT status,payload FROM monitor_land_value_evidence WHERE dwelling_key=? AND source_version=?',(k,YEAR)).fetchone()
  x=json.loads(val[1]) if val else None
  co=dict(status='NO_QUALIFIED_COUNCIL_FORMULA' if not rule else 'LAND_VALUE_OR_CATEGORY_NOT_VERIFIED',council=council,financial_year=YEAR,rule=rule,valuation=x)
  if rule and val and val[0]=='INDIVIDUAL_LAND_VALUE' and x.get('base_value_aud') is not None and x.get('rating_base_date')==rule['base_date'] and not attached(d):
   co.update(status='ORDINARY_RATE_SCENARIO',ordinary_annual_aud=council_calc(rule,x['base_value_aud']),note='Assumes published residential general category; excludes waste, council stormwater, other charges and rebates; rating notice required.')
   if 'environment_multiplier' in rule:
    env=round(rule['environment_multiplier']*x['base_value_aud'],2)
    co.update(environment_levy_scenario_aud=env,standard_service_scenario_aud=round(co['ordinary_annual_aud']+env+rule['example_waste']+rule['example_stormwater'],2),standard_service_note='Liverpool published non-strata example assumptions; actual waste, stormwater and exemptions unverified.')
  elif rule and 'minimum' in rule:co.update(ordinary_minimum_scenario_aud=rule['minimum'],note='Published minimum for the stated category only; not this property’s rate or total bill.')
  elif rule:co.update(note='Individual rating valuation/category unavailable; fixed base charge alone is not the total.')
  if not current_tariff():
   w['status']='EXPIRED_TARIFF_REFERENCE'
   co['status']='EXPIRED_RATE_YEAR_REFERENCE'

  st=dict(status='NO_INDEPENDENT_LOT_LEVY',note='NSW strata plan registration is not levy evidence. Unit entitlement, adopted scheme budget or levy notice/section 184 certificate required.',source='https://www.nsw.gov.au/housing-and-construction/strata/buying-a-strata-property')
  out=dict(water=w,council=co,strata=st)
  if fees:
   comp=compare_water(w,fees.get('water_rates',{}))
   if comp:
    out['water_comparison']=comp
    c.execute('INSERT OR REPLACE INTO monitor_official_fee_validation VALUES(?,?,?,?)',(k,YEAR,'water',json.dumps(comp)))
  # Preserve independent comparison outcome even if a reported fee cannot be compared
  # with a component, a conditional tariff, or a whole-scheme valuation.
  if fees:
   for field,short,model in [('council_rates','council',co),('strata','strata',st)]:
    q=fees.get(field,{})
    if q.get('amount_aud') is None:continue
    comp={'reported_amount_aud':q['amount_aud'],'reported_period':q.get('period'),'reported_annual_aud':q.get('annual_aud'),'reported_source':q.get('url'),'source_date':q.get('captured_at'),'independent_status':model['status'],'comparison_status':'NOT_COMPARABLE','reason':'Reported total council rates cannot be equated to the ordinary-rate component; rating notice and service charges required.' if short=='council' else 'No independent individual levy or unit entitlement/budget evidence.'}
    if short=='council':
     for attr in ('ordinary_annual_aud','ordinary_minimum_scenario_aud','standard_service_scenario_aud'):
      if model.get(attr) is not None:comp[attr]=model[attr]
    out[short+'_comparison']=comp
    c.execute('INSERT OR REPLACE INTO monitor_official_fee_validation VALUES(?,?,?,?)',(k,YEAR,short,json.dumps(comp)))
  for f,v in [('water_rates',w),('council_rates',co),('strata',st)]:c.execute('INSERT OR REPLACE INTO monitor_official_outgoing_estimates VALUES(?,?,?,?,?)',(k,YEAR,f,v['status'],json.dumps(v)))
 return out
def arc(url,params):
 q=urllib.parse.urlencode(dict(params,f='json'))
 req=urllib.request.Request(url+'?'+q,headers={'User-Agent':'NSWFirstHomeHunter/1.0 (personal read-only public-data research)'})
 with urllib.request.urlopen(req,timeout=18) as f:d=json.load(f)
 if 'error' in d:raise ValueError(str(d['error'])[:200])
 if d.get('exceededTransferLimit'):raise ValueError('incomplete result')
 return d.get('features',[])
def norm_addr(a):
 return address_key(str(a).strip())
def land_value_record(d,prop,attrs):
 a=d['address'];k=norm_addr(a);pa=prop.get('address','')
 if norm_addr(pa)!=k or int(attrs['propid'])!=int(prop['propid']):return 'IDENTITY_UNVERIFIED',dict(property=prop,valuation=attrs)
 # Even an exact unit property ID can point to the complex land valuation.
 whole=attached(d) or norm_addr(attrs.get('address'))!=k or str(prop.get('superlot')).upper()=='Y' or prop.get('valnetlotcount')!=1 or attrs.get('UnderspFlag') not in (None,0,'0')
 base=attrs.get('lga_pbd') if attrs.get('lga_cbdr')=='1 July 2027' and attrs.get('lga_cbd')=='1 July 2026' else attrs.get('lga_cbd')
 values=[]
 for i in range(1,6):
  date=attrs.get(f'val{i}_bd');raw=attrs.get(f'val{i}_lv')
  if date and raw:
   try:amount=float(re.sub(r'[^0-9.]','',str(raw)))
   except ValueError:continue
   if amount>0:values.append(dict(base_date=date,land_value_aud=amount))
 bv=next((v['land_value_aud'] for v in values if v['base_date']==base),None)
 q=dict(property=prop,valuation=attrs,values=values,rating_base_date=base,base_value_aud=None if whole else bv,source=VAL,checked_at=now(),scope='WHOLE_SITE_OR_UNVERIFIED_UNIT_SHARE' if whole else 'EXACT_INDIVIDUAL_PROPERTY',note='Base date selected from government rating metadata; not rating-category or notice verification.')
 return ('SCHEME_VALUATION_NOT_INDIVIDUAL' if whole else 'INDIVIDUAL_LAND_VALUE' if bv is not None else 'BASE_DATE_VALUE_UNAVAILABLE'),q
def exact_candidates(d):
 a=d['address'];opts={re.sub(r'\s+',' ',a.replace(',',' ')).upper().strip()}
 for n in d.get('notes',[]):
  p=n.get('summary')
  if isinstance(p,dict) and n.get('check')=='parcel' and p.get('official_address') and norm_addr(p['official_address'])==norm_addr(a):opts.add(p['official_address'].upper().strip())
 return opts
def fetch_pilot(ds,limit=35,group_size=10,include_fee_cases=True):
 # Select a bounded pilot: exact disclosed-fee cases, plus houses from both adopted rate schedules.
 eligible=[d for d in ds if lga(d) in RULES and not attached(d)]
 targets=[]
 with closing(connect()) as c:
  save_source(c);c.commit()
  fee_keys={k for k, in c.execute("SELECT dwelling_key FROM monitor_property_fee_summary WHERE annual_aud IS NOT NULL GROUP BY dwelling_key HAVING count(*)=3")}
  known={k for k, in c.execute('SELECT dwelling_key FROM monitor_land_value_evidence WHERE source_version=?',(YEAR,))}
 for d in ds:
  if include_fee_cases and norm_addr(d['address']) in fee_keys:targets.append(d)
 eligible=[d for d in eligible if norm_addr(d['address']) not in known]
 targets+=eligible if limit is None else eligible[:limit]
 targets=list({norm_addr(d['address']):d for d in targets if norm_addr(d['address']) not in known}.values())
 print('VALUATION_TARGETS',len(targets),flush=True)
 for i in range(0,len(targets),group_size):
  group=targets[i:i+group_size];look={norm_addr(d['address']):d for d in group}
  strings=set().union(*(exact_candidates(d) for d in group));where='UPPER(address) IN ('+','.join("'"+x.replace("'","''")+"'" for x in sorted(strings))+')'
  try:
   rows=arc(PROP,dict(where=where,outFields='propid,address,superlot,valnetlotcount,valnetpropertytype',returnGeometry='false',resultRecordCount=100))
   matches=collections.defaultdict(list)
   for f in rows:
    p=f['attributes'];k=norm_addr(p.get('address'))
    if k in look:matches[k].append(p)
   props={k:v[0] for k,v in matches.items() if len(v)==1 and v[0].get('propid')}
   ids=sorted({int(p['propid']) for p in props.values()})
   vals=collections.defaultdict(list)
   if ids:
    for f in arc(VAL,dict(where='propid IN ('+','.join(map(str,ids))+')',outFields='*',returnGeometry='false',resultRecordCount=100)):
     a=f['attributes'];vals[int(a['propid'])].append(a)
   with closing(connect()) as c,c:
    for k,d in look.items():
     p=props.get(k);v=vals.get(int(p['propid']),[]) if p else []
     if p and len(v)==1:status,q=land_value_record(d,p,v[0])
     else:status,q='NO_UNAMBIGUOUS_VALUATION',dict(property=p,match_count=len(matches.get(k,[])),valuation_count=len(v),source=PROP,checked_at=now())
     c.execute('INSERT OR REPLACE INTO monitor_land_value_evidence VALUES(?,?,?,?,?,?)',(k,YEAR,d['address'],p.get('propid') if p else None,status,json.dumps(q)))
   print('BATCH',i//group_size+1,'property matches',len(props),'valuation matches',len(vals),flush=True)
  except Exception as e:
   print('BATCH_STOP',type(e).__name__,str(e)[:200],flush=True)
   with closing(connect()) as c,c:
    for k,d in look.items():c.execute('INSERT OR REPLACE INTO monitor_land_value_evidence VALUES(?,?,?,?,?,?)',(k,YEAR,d['address'],None,'SOURCE_ERROR',json.dumps(dict(error=str(e)[:200],source=VAL,checked_at=now()))))
   break
def backfill():
 ds=list(ps.current_review()['dossiers'].values())
 with closing(connect()) as c:
  fees=collections.defaultdict(dict)
  for k,f,p in c.execute('SELECT dwelling_key,field,payload FROM monitor_property_fee_summary'):fees[k][f]=json.loads(p)
 for d in ds:estimate(d,fees.get(norm_addr(d['address'])))
 with closing(connect()) as c:
  print('ESTIMATES',c.execute('SELECT field,status,count(*) FROM monitor_official_outgoing_estimates GROUP BY field,status').fetchall(),flush=True)
  print('VALUATIONS',c.execute('SELECT status,count(*) FROM monitor_land_value_evidence GROUP BY status').fetchall(),flush=True)
  print('WATER_COMPARISON',[(k,json.loads(p)) for k,p in c.execute("SELECT dwelling_key,payload FROM monitor_official_fee_validation WHERE field='water'")],flush=True)
if __name__=='__main__':
 import sys
 if '--pilot' in sys.argv:fetch_pilot(list(ps.current_review()['dossiers'].values()))
 if '--expand' in sys.argv and current_tariff():fetch_pilot(list(ps.current_review()['dossiers'].values()),limit=None,group_size=25,include_fee_cases=False)
 backfill()
