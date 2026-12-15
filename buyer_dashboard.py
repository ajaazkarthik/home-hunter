#!/usr/bin/env python3
"""Private buyer dashboard from dated local evidence; missing means unknown."""
import csv,datetime,html,json,math,pathlib,re,sqlite3,statistics,hashlib
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/'data'; REPORTS=ROOT/'reports'; DETAILS=REPORTS/'property_details'
def load(name):
 p=DATA/name
 return json.loads(p.read_text()) if p.exists() else {}
def E(x):return html.escape(str(x if x is not None else 'Unknown'),quote=True)
def key(x):return re.sub('[^a-z0-9]','',re.sub(r'\bnsw\b','',str(x).casefold()))
def num(x):
 try:
  v=float(x);return v if math.isfinite(v) and v>=0 else None
 except (ValueError,TypeError):return None
def money(x):return f'${x:,.0f}' if x is not None else 'Unknown'
def pct(x):return f'{x:+.1f}%' if x is not None else 'Unknown'
def link(u,label):
 return '<a href="'+E(u)+'">'+E(label)+'</a>' if isinstance(u,str) and u.startswith('https://') else E(label)
def street(s):
 t=re.sub(r'[^a-z0-9 ]',' ',str(s).lower())
 for a,b in [('street','st'),('road','rd'),('avenue','ave'),('crescent','cres'),('drive','dr'),('circuit','cct'),('place','pl'),('court','ct'),('close','cl'),('parade','pde'),('terrace','tce'),('lane','ln')]:
  t=re.sub(r'\b'+a+r'\b',b,t)
 return ' '.join(t.split())
def address_parts(a):
 m=re.match(r'^([0-9]+[a-z]?)\s+(.+?),',a,re.I)
 return (m.group(1).casefold(),street(m.group(2))) if m else None
def yoy(conn,suburb,cutoff,strata=False):
 if not conn:return None,0,0,None,None
 start=cutoff.strftime('%m-%d'); years=[cutoff.year-1,cutoff.year]
 samples=[]
 for y in years:
  rows=conn.execute("select price from sales where lower(suburb)=lower(?) and is_ordinary_sale=1 and nature_code='R' and strata_plan_marker=? and parcels_in_sale=1 and settlement_date between ? and ? and price>0",(suburb,int(strata),f'{y}-01-01',f'{y}-{start}')).fetchall()
  samples.append([x[0] for x in rows])
 a,b=samples;n,m=len(a),len(b)
 if min(n,m)<10:return None,n,m,None,None
 x,y=statistics.median(a),statistics.median(b)
 return (y/x-1)*100,n,m,x,y
def sale_history(conn,row,external):
 sub=row['suburb'];parts=address_parts(row['address']);out=[]
 if conn and parts and not re.search(r'\bACT\b',row['address'],re.I):
  rows=conn.execute("select house_number,street,price,settlement_date,property_id,legal,contract_date,nature from sales where lower(suburb)=lower(?) and lower(house_number)=? and is_ordinary_sale=1 and nature_code='R' and strata_plan_marker=0 and parcels_in_sale=1 and price>0 order by settlement_date desc",(sub,parts[0])).fetchall()
  matches=[r for r in rows if street(r[1])==parts[1]]
  if matches and len({r[4] for r in matches})==1:
   for x in matches:
    out.append({'amount':x[2],'date':x[3],'contract_date':x[6],'source':'VG-derived archive, exact address; title not certified','url':'https://www.nswpropertysalesdata.com/data/archive.zip','legal':x[5],'nature':x[7]})
 x=external.get('last_sale') or {}
 if num(x.get('amount')) and x.get('date') and not any(y['amount']==x['amount'] and (y['date']==x['date'] or y.get('contract_date')==x['date']) for y in out):
  out.append({'amount':num(x['amount']),'date':x['date'],'source':'Public profile, date basis not verified','url':x.get('source')})
 return sorted(out,key=lambda x:str(x.get('date') or ''),reverse=True)
def previous(conn,row,external):
 return next(iter(sale_history(conn,row,external)),{})
def hazard_label(item):
 st=item.get('status','UNKNOWN — no exact property query')
 if st.startswith('MAPPED AT'):return 'Mapped: '+', '.join(item.get('features',[]))
 if st.startswith('NO INTERSECTION'):return 'No mapped hit at point (not cleared)'
 return st
def detail_table(headers,rows):
 return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+E(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(cell(v) for v in r)+'</tr>' for r in rows)+'</tbody></table></div>'
def region(sub,state='NSW'):
 s=sub.strip().casefold()
 if state=='ACT':return 'Canberra / ACT'
 # Conservative regional tags; exact geography still provided by suburb/address.
 groups={'Western Sydney / Blacktown':['blacktown','woodcroft','doonside','seven hills','prospect','mount druitt','whalan','blackett','colyton','st marys','rooty hill','bidwill','hebersham','emerton','dharruk','oakhurst','glendenning','plumpton','lethbridge park','marsden park','parklea','quakers hill','toongabbie','tregear','sh alvey','sh alvey'.replace(' ',''),'dean park'],'Penrith / Blue Mountains':['penrith','jordan springs','cranebrook','kingswood','st clair','werrington','cambridge park','glenmore park','emu plains','south penrith','katoomba','springwood','blaxland','claremont meadows','emu heights','faulconbridge','hazelbrook','mulgoa','oxley park','werrington downs','woodford'],'South Western Sydney / Macarthur':['ingleburn','kearns','leumeah','st helens park','campbelltown','bardia','airds','liverpool','fairfield','busby','heckenberg','ashcroft','hinchinbrook','lurnea','bradbury','ambarvale','minto','eagle vale','raby','macquarie fields','glenfield','casula','fairfield heights','fairfield west','camden south','catherine field','edmondson park','elderslie','gledswood hills','gregory hills','mount pritchard','oran park','rosemeadow','sadleir','spring farm','west hoxton'],'Illawarra':['dapto','berkeley','port kembla','wollongong'],'Hawkesbury':['ebenezer','mcgraths hill','richmond','gunderman'],'Cumberland / Parramatta':['guildford','merrylands','westmead','wentworthville','south wentworthville','pendle hill','girraween','northmead','north parramatta','parramatta','rydalmere','ermington'],'Southern Sydney':['hurstville','penshurst'],'Northern Sydney / Ryde':['west ryde','meadowbank','eastwood','ryde','carlingford']}
 return next((g for g,ss in groups.items() if s in ss),{'austral':'South Western Sydney','box hill':'North West Sydney','wilton':'Wollondilly','appin':'Wollondilly','south nowra':'Shoalhaven','gillieston heights':'Hunter','riverstone':'North West Sydney','windradyne':'Bathurst / western corridor','goulburn':'Canberra corridor','tahmoor':'Wollondilly','north rothbury':'Hunter','lochinvar':'Hunter'}.get(s,'Region not classified'))
CSS="""*{box-sizing:border-box}body{margin:0;background:#f4f6fa;color:#172b40;font:14px/1.5 system-ui,sans-serif}main{max-width:1800px;margin:auto;padding:24px}h1{font-size:27px;margin:0 0 5px}h2{font-size:17px}p{margin:8px 0}a{color:#175ca3}section{background:white;border:1px solid #dce4ee;border-radius:10px;padding:16px;margin:14px 0}.stats{display:flex;gap:12px;flex-wrap:wrap}.stat{background:#fff;border:1px solid #dce4ee;border-radius:9px;padding:12px 18px;min-width:130px}.stat b{font-size:25px;display:block}.scroll{overflow:auto;max-height:75vh}table{border-collapse:collapse;width:100%;font-size:12px}th,td{padding:9px 8px;border-bottom:1px solid #e2e8f0;text-align:left;vertical-align:top}th{background:#eaf0f7;position:sticky;top:0;z-index:1}td:first-child{min-width:185px}td{min-width:85px}small{color:#52677a}input,select{padding:9px;border:1px solid #aebed0;border-radius:5px;font:inherit}.bad{color:#b5472c}.good{color:#21744a}dl{display:grid;grid-template-columns:minmax(150px,1fr) 3fr;gap:7px}dt{font-weight:600}dd{margin:0}.note{color:#52677a}"""
def page(title,content):
 return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+E(title)+'</title><style>'+CSS+'</style><main>'+content+'</main></html>'
def cell(x):return '<td>'+E(x)+'</td>'
def run():
 from builder_refresh import merged_rows
 data=load('property_first_candidates.json');rows=data.get('rows',[])+merged_rows()
 clearance={key(x['address']):x for x in load('prepurchase_clearance_current.json').get('records',[])}
 enrich={key(x['address']):x for x in load('candidate_enrichment_current.json').get('rows',[])}
 value_reviews={key(x['address']):x for f in sorted((DATA/'reviewed_value_drops').glob('*.json')) for x in json.loads(f.read_text()).get('rows',[])}
 ext=load('cross_source_evidence_20261117.json')
 ex={key(x['address']):x for x in ext.get('properties',[])}
 schools=load('school_master.json'); performance={x['name'].casefold():x for x in load('school_performance_evidence.json').get('schools',[])};parks=load('parks.json');crime=load('crime.json'); rates=load('crime_percapita_2026.json')
 vg=load('valuer_general_sales_20261117.json'); provenance=vg.get('provenance',{})
 raw_date=provenance.get('updated_by_mirror')
 try:cutoff=datetime.date.fromisoformat(raw_date[:10])
 except (ValueError,TypeError):
  from email.utils import parsedate_to_datetime
  try:cutoff=parsedate_to_datetime(raw_date).date()
  except (ValueError,TypeError):raise ValueError('Missing dated sale archive; cannot compute a trustworthy YTD comparison')
 db=DATA/'valuer_general'/'subject_suburbs_sales.sqlite'
 conn=sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True) if db.exists() else None
 DETAILS.mkdir(parents=True,exist_ok=True)
 out=[];records=[];market_cache={}
 free_vals={key(x['address']):x for x in load('free_valuation_observations.json').get('records',[]) if x.get('status')=='RETRIEVED_INDICATIVE'}
 bower_doc=load('bowerbird_property_evidence.json');bower={key(x['address']):x['metrics'] for x in bower_doc.get('rows',[])}
 lookup={key(x['address']):x for x in load('propertylookup_observations.json').get('rows',[])}
 buildings={key(x['address']):x for x in load('buildingtrace_observations.json').get('rows',[]) if x.get('status')!='CONTROL_RETRIEVED'}
 fabric={key(x['address']):x for x in load('openlandfabric_evidence.json').get('rows',[])}
 strata_records={key(x['address']):x for x in load('nsw_strata_observations.json').get('rows',[])}
 order_records=load('nsw_building_order_observations.json').get('rows',[])
 knest_records={key(x['address']):x for x in load('knest_observations.json').get('rows',[])}
 spatial_doc=load('free_spatial_evidence.json'); spatial={key(x['address']):x for x in spatial_doc.get('rows',[])}
 hr=load('hazard_rail_current.json');haz={key(x['address']):x for x in hr.get('rows',[])}
 cross={key(x['address']):x for x in load('cross_source_assessment_current.json').get('properties',[])}
 comparables={key(x['subject']['address']):x for x in vg.get('subject_comparisons',[])}
 old={key(x['address']):x for x in csv.DictReader((DATA/'watchlist.csv').open())}
 alt={key(x['address']):x for x in load('alternative_listing_discovery_current.json').get('rows',[])}
 obs=list(csv.DictReader((DATA/'guide_observations.csv').open()))
 benchmark={x['suburb'].casefold():x for x in load('suburb_discovery_universe.json').get('rows',[])}
 recognition=load('school_evidence.json')
 tenure={x['suburb'].casefold():x for x in load('housing_tenure_2021.json').get('rows',[])}
 seg=load('family_segment_market_20261115.json').get('rows',[])
 special=load('tyler_independent_valuation_research_20261117.json')
 history_extra={key(x['address']):x for x in load('additional_sale_history_20261117.json').get('rows',[])}
 new_home_evidence=load('new_home_age_research_20261117.json')
 age_records={key(x['address']):x for x in new_home_evidence.get('ages',[])}
 attached={key(x['address']):x for x in load('attached_dwelling_evidence.json').get('rows',[])}
 for k,x in attached.items():
  if x.get('year'):age_records[k]={'year':x['year'],'sources':[x['age_source']],'status':'Reported year built, not council certified'}
 current_year=datetime.datetime.now(ZoneInfo('Australia/Sydney')).year
 for r in rows:
  a=r['address'];sub=r['suburb'];k=key(a);status=r.get('feed_screen','')
  beds,baths,cars=map(num,[r.get('beds'),r.get('bathrooms'),r.get('parking')])
  lo,hi=num(r.get('guide_low')),num(r.get('guide_high'))
  from property_policy import kind as dwelling_kind, POLICY, budget_status
  dwelling=dwelling_kind(r)
  if r.get('new_kind') and r.get('new_kind') in ('House-and-land package','Under construction'):dwelling='House'
  cap=POLICY.get(dwelling,{}).get('preferred')
  primary=status.startswith('HOUSE UNDER') and cars is not None and cars>=1
  hold=status.startswith('HOUSE UNDER') and not primary
  tier='Shortlist' if primary else 'Parking review' if hold else 'Other / hold'
  if status.startswith(('SECOND PREFERENCE','THIRD PREFERENCE')) and cap and hi and hi<=cap and beds and beds>=3 and baths and baths>=1:
   tier=dwelling+' shortlist' if cars is not None and cars>=1 else 'Parking review'
  kind=r.get('new_kind') or 'Existing / age unverified'
  age_record=age_records.get(k,{})
  year=num(age_record.get('year') or r.get('year_built'))
  age=(str(int(year))+' / '+str(datetime.date.today().year-int(year))+' years') if year and 1800<=year<=datetime.date.today().year else ('Not yet verified built' if kind=='House-and-land package' else 'Newly completed (advertised); year unknown' if kind.startswith('New completed') else 'Under construction; no completed age' if kind=='Under construction' else 'Unknown')
  if r.get('new_kind'):tier='New package' if kind=='House-and-land package' else 'Under construction — review' if kind=='Under construction' else 'New completed — review'
  if r.get('new_kind'):
   refresh=r.get('source_refresh_status','DATED_RESEARCH_ONLY')
   try:age_days=(datetime.datetime.now(ZoneInfo('Australia/Sydney')).date()-datetime.date.fromisoformat(str(r.get('research_date',''))[:10])).days
   except ValueError:age_days=9999
   status+=' · '+refresh
   if age_days>14 or age_days<0 or refresh=='FAILED_RETAINED_PRIOR':
    tier='Other / hold';status+=' · STALE / SOURCE CHECK REQUIRED'
   if not hi or not cap or hi>cap or not beds or beds<3 or not baths or baths<1 or not cars or cars<1:
    tier='Other / hold';status+=' · PRICE / LAYOUT NOT VERIFIED TO MATCH'
  p=clearance.get(k,{});t=p.get('planned_transit_screen',{}); parcel=p.get('official_spatial',{})
  ep=enrich.get(k,{});vr=value_reviews.get(k,{})
  prior=old.get(k,{}); ce=cross.get(k,{}); extp=ex.get(k,{}); h=ep.get('hazard_rail') or haz.get(k,{}); rr=h.get('rail',{})
  land=num(r.get('land_m2')) or (num(parcel.get('area_m2')) if dwelling=='House' else None) or num(extp.get('land_m2')) or num(alt.get(k,{}).get('land_m2'))
  if dwelling=='Apartment':land=None # no building parcel or internal floor space attributed to unit
  flood=hazard_label(h.get('flood',{})); bush=hazard_label(h.get('bushfire',{}))
  warning=prior.get('flood_risk_status') or prior.get('property_flood_status') or ''
  if warning and warning.lower()!='unknown':
   if 'flood' in warning.lower() or 'overlay' in warning.lower():flood+='; prior profile: '+warning
   if 'bushfire' in warning.lower() or 'fire' in warning.lower():bush+='; prior profile: '+warning
  building_only=parcel.get('location_scope')=='Building address point only' or 'BUILDING_POINT_ONLY' in ep.get('address_scope','')
  if building_only:flood+=' (building point only)';bush+=' (building point only)'
  station=rr.get('station','Unknown')
  walk=(f"{rr['walk_minutes']:g} min / {rr['route_km']:g} km (walk)" if rr.get('walk_minutes') is not None else 'Route unknown')
  if rr.get('straight_km') is not None:walk+='; '+str(rr['straight_km'])+' km straight-line'
  if building_only:walk+=' (building point)'
  extra={**history_extra.get(k,{}),**attached.get(k,{})}
  history=[] if r.get('new_kind') else sale_history(conn,r,extp)
  for x in extra.get('sales',[])+vr.get('sales',[]):
   if not any(y['amount']==x['amount'] and str(y.get('date'))[:7]==str(x.get('date'))[:7] for y in history):history.append(x)
  lp_attempt=lookup.get(k,{})
  lp=lp_attempt if lp_attempt.get('status')=='RETRIEVED' else {}
  if lp and not r.get('new_kind'):
   for x in lp.get('sales',[]):
    if num(x.get('amount')) and x.get('date') and not any(y.get('amount')==x['amount'] and str(y.get('date',''))[:7]==x['date'][:7] for y in history):
     history.append(x)
  history.sort(key=lambda x:str(x.get('date') or ''),reverse=True)
  prev=history[0] if history else {}
  v=num(prev.get('amount')) if not prev.get('not_market_comparable') else None
  if land is None and extra.get('land_alternatives'):
   land=num(extra['land_alternatives'][0]['m2'])
  if extra.get('guide_conflict'):
   status='HOLD — conflicting indexed asking guide; written agent confirmation needed'
   tier='Other / hold'

  title=(parcel.get('lot_dp') or r.get('title_ref') or prior.get('title_ref') or 'Unknown')+'; registered title not verified'
  fees={label:num(r.get(field) or prior.get(field)) for label,field in [('Strata/q','strata_levy_quarterly'),('Council/q','council_rates_quarterly'),('Water/q','water_rates_quarterly'),('Insurance/yr','insurance_annual'),('Maintenance/yr','maintenance_annual')]}
  fees_text='; '.join(label+' '+money(value) for label,value in fees.items() if value is not None) or 'Unknown'
  vals_est=list(ce.get('estimates') or extp.get('estimates') or [])
  if k in free_vals:vals_est.append(free_vals[k])
  vals_est.extend(vr.get('estimates',[]))
  avm='; '.join(str(x.get('provider'))+' '+money(num(x.get('mid'))) for x in vals_est if num(x.get('mid'))) or 'Unknown'
  comps=comparables.get(k,{}).get('recent_similar_parcel_sales',[])
  public_comps=ce.get('sold_comps') or extp.get('comps') or []
  receipts=[x for x in obs if key(x.get('property',''))==key(a.split(',')[0])]
  tenancy=prior.get('tenancy_status') or 'Unknown'
  if not prior.get('tenancy_status') and k==key('28 Bandicoot Drive, Woodcroft NSW 2767'):tenancy='Leased Dec 2025; vacant possession unverified'
  if not prior.get('tenancy_status') and any('leased' in str(x).lower() or 'tenant' in str(x).lower() for x in extp.get('warnings',[])):tenancy='Prior lease/tenant reported; vacant possession unverified'

  diff=(lo-v,hi-v) if v and lo and hi else None
  change=((lo/v-1)*100,(hi/v-1)*100) if diff else None
  strata=dwelling in ('Townhouse','Apartment')
  mc=(sub,strata)
  if mc not in market_cache:market_cache[mc]=yoy(conn,sub,cutoff,strata)
  y,n,m,med0,med1=market_cache[mc]; market=(pct(y)+f' (n={n}/{m}; '+('strata residence proxy' if strata else 'non-strata residence proxy')+')') if y is not None else f'Unknown (n={n}/{m})'
  nearby=[x for x in schools.get('schools',[]) if str(x.get('suburb','')).casefold()==sub.casefold()]
  nearby.sort(key=lambda x:x.get('school','')); stext='; '.join(x['school']+' (ICSEA '+str(x.get('ICSEA') or 'unknown')+')' for x in nearby[:2]) or 'Unknown'
  assessed=[performance[x['school'].casefold()] for x in nearby if x['school'].casefold() in performance and performance[x['school'].casefold()].get('year5_reading_strong_and_exceeding_pct') is not None]
  if assessed:
   st=assessed[0];stext+='; Year 5 reading '+str(st['year5_reading_strong_and_exceeding_pct'])+'%, numeracy '+str(st.get('year5_numeracy_strong_and_exceeding_pct','unknown'))+'% ('+str(st['year'])+', '+st['name']+')'
  else:stext+='; performance unknown'
  pk=[x for x in parks.get('parks',[]) if sub.casefold() in str(x.get('suburb','')).casefold().split('/')]
  parktext='; '.join(x['park']+' ('+', '.join(x.get('features',[])[:3])+')' for x in pk[:2]) or 'Unknown'
  c=next((x for x in crime.get('rows',[]) if x['suburb'].casefold()==sub.casefold() and str(x['year'])=='2025'),{})
  rate=next((x for x in rates.get('rows',[]) if x['suburb'].casefold()==sub.casefold()),{})
  theft=f"Break-ins {c['Home break-in']}; vehicle theft {c['Motor vehicle theft']}" if 'Home break-in' in c and 'Motor vehicle theft' in c else 'Unknown'
  cr=f"Assault {c['Non-domestic assault']}; damage {c['Property damage']}" if 'Non-domestic assault' in c and 'Property damage' in c else 'Unknown'
  if rate.get('rate_per_100k') is not None:cr+='; '+str(rate['rate_per_100k'])+'/100k (separate period)'
  sp=ep or spatial.get(k,{});sc=sp.get('school_catchments',{});hot=sp.get('crime_hotspots',{});po=sp.get('poi',{})
  primary_zone='; '.join(dict.fromkeys(x['school'] for x in sc.get('primary',[])))
  secondary_zone='; '.join(dict.fromkeys(x['school'] for x in sc.get('secondary',[])))
  catchment=(primary_zone+' / '+secondary_zone+' (mapped; confirm enrolment)') if primary_zone and secondary_zone else 'Unknown'
  if hot:
   ht='; '.join(re.sub(r'_20[0-9]{2}_Q[1-4]$','',n)+': '+', '.join(v['mapped_density']) for n,v in hot.items() if v['mapped_density'])
   hotspot=ht or 'No mapped contour at point — not zero crime'
  else:hotspot='Unknown'
  amenities='Unknown'
  if po.get('status')=='FETCHED':
   nearby_pois=po.get('within_1500m',[])
   park_pois=[x for x in nearby_pois if x['type'].lower()!='parking area' and any(w in x['type'].lower() for w in ('park','sports field','playground','recreation'))]
   amenities='; '.join(x['name']+' ('+x['type']+', '+str(x['straight_line_m'])+' m)' for x in nearby_pois[:4]) or 'No listed POI within 1.5 km'
   if park_pois:parktext+='; nearby mapped: '+'; '.join(x['name']+' '+str(x['straight_line_m'])+'m' for x in park_pois[:3])
  if 'BUILDING_POINT_ONLY' in sp.get('address_scope',''):
   catchment+=' (building point)';hotspot+=' (building point)';amenities+=' (building point)'
  if ep.get('transport'):
   from property_clearance import planned_transit_screen
   t=planned_transit_screen(ep['transport'])
  commute=f"{t['am_minutes']:g}/{t['pm_minutes']:g} min" if t.get('am_minutes') is not None and t.get('pm_minutes') is not None else 'Unknown'
  if building_only:commute+=' (building point)'
  price=money(lo)+(('–'+money(hi)) if hi!=lo else '') if lo is not None and hi is not None else money(lo)+' (guide only — upper unknown)' if lo is not None else 'Unknown'
  delta=(money(diff[0])+' to '+money(diff[1])+' ('+pct(change[0])+' to '+pct(change[1])+')') if diff else 'Unknown'
  last=money(num(prev.get('amount')))+' · '+str(prev.get('date') or 'date unknown')+(' (unverified transfer/undated; no gain calculation)' if prev.get('not_market_comparable') else '') if prev else 'Unknown'
  reg=r.get('region_override') or region(sub,'ACT' if re.search(r'\bACT\b',a) else 'NSW')
  ident=hashlib.sha256(a.encode()).hexdigest()[:16]+'.html'
  area=lambda x:f'{x:g} m²' if x is not None and x>0 else 'Unknown'
  layout='/'.join(str(int(x)) if x is not None else '?' for x in (beds,baths,cars))
  size='Not applicable / unit land not attributed' if dwelling=='Apartment' else area(land)
  bm=bower.get(k,{});bt=buildings.get(k,{})
  def bval(field,fmt=''):
   return str(bm[field])+fmt if bm.get(field) not in (None,'') else 'Unknown'
  bmedian=money(num(bm.get('price_median'))) if bm.get('price_median') else 'Unknown'
  bgrowth=bval('growth_5y','%');byield=bval('yield','%');bcrime=bval('crime_total','/1,000');bptal=bval('ptal','/6')
  conflicts=[]
  if lp:
   for label,observed,listed in [('beds',lp.get('beds'),beds),('baths',lp.get('bathrooms'),baths),('car spaces',lp.get('parking'),cars)]:
    if observed is not None and listed is not None and observed!=listed:conflicts.append(f'{label}: listing {listed:g} / profile {observed:g}')
  profile_status=('Retrieved — '+('; '.join(conflicts) if conflicts else 'no layout conflict found')) if lp else ('Lookup failed — no facts imported' if lp_attempt.get('status')=='FAILED' else 'Unknown')
  building_status={'BUILDING_RETRIEVED':'Record found; verify title and current orders','NO_MATCH':'No provider match — not cleared','AMBIGUOUS_MATCH':'Ambiguous — review','FAILED':'Lookup failed'}.get(bt.get('status'),'Not checked' if dwelling in ('Townhouse','Apartment') else 'Not applicable')
  gf=fabric.get(k,{});sr=strata_records.get(k,{});kr=knest_records.get(k,{})
  orders=[x for x in order_records if key(x['address'])==k]
  fabric_status=(gf.get('status','').replace('_',' ').title()+' · '+str(gf.get('legal_parcel_id') or 'parcel unknown')) if gf.get('status') in ('EXACT_ADDRESS_POINT','BUILDING_POINT_ONLY') else 'Unknown'
  strata_status=(sr['scheme']+' · registered '+sr['registration_date']+' · '+str(sr['residential_lots'])+' residential lots') if sr else 'Unknown'
  order_status=('Keyword results require review' if any(x['result']=='RESULTS_REQUIRE_MANUAL_REVIEW' for x in orders) else 'No results for tested keywords — not cleared') if orders else 'Unknown'
  knest_status=('Preview: '+str(kr.get('backyard_aspect') or 'Unknown')+' aspect; '+str(kr.get('noise') or 'Unknown')) if kr else 'Unknown'
  vals=[dwelling,reg,kind,age,price,layout,size,last,delta,market,bmedian,bgrowth,byield,bcrime,bptal,profile_status,building_status,fabric_status,strata_status,order_status,knest_status,flood,bush,station,walk,commute,stext,catchment,parktext,amenities,theft,cr,hotspot,fees_text,title,tenancy,avm,str(r.get('research_date',''))[:10],tier,status]
  out.append('<tr data-dwelling="'+E(dwelling)+'" data-tier="'+E(tier)+'"><td><a href="property_details/'+ident+'">'+E(a)+'</a><br><small>'+E(r.get('type'))+'</small></td>'+''.join(cell(x) for x in vals)+'</tr>')
  fields={'Dwelling type':dwelling,'Budget cap (AUD)':money(cap),'Region':reg,'Construction category':kind,'Year built / age':age,'Builder / source':r.get('provider'),'Current advertised price':price,'Beds / baths / parking':layout,'Land (advertised or single-parcel data)':size,'Flood planning overlay':flood,'Bushfire prone land overlay':bush,'Nearest railway station (straight-line)':station,'Estimated walking route':walk,'Title reference':title,'Known ownership charges (incomplete)':fees_text,'Tenancy / vacant possession':tenancy,'Independent model estimates (not valuation)':avm,'Last recorded sale':last,'Advertised guide vs previous sale (not realised return)':delta,'Suburb year-to-date comparable settlement median trend':market,'2025 / 2026 same period medians':money(med0)+' / '+money(med1),'Morning / evening planned transport':commute,'Legal land reference (not title)':parcel.get('lot_dp') or 'Unknown','Listing evidence date':r.get('research_date'),'Screening':status,'Review note':r.get('risk_notes')}
  body='<p><a href="../buyer_dashboard.html">← Summary</a></p><h1>'+E(a)+'</h1><section><h2>Property and price</h2><dl>'+''.join('<dt>'+E(label)+'</dt><dd>'+E(val)+'</dd>' for label,val in fields.items())+'</dl><p>'+link(r.get('listing_url'),'Original sale advertisement')+' · '+link(prev.get('url'),prev.get('source','Previous sale source unknown'))+'</p></section>'
  body+='<section><h2>Schools: local schools, not verified catchments or quality rankings</h2>'+(''.join('<p>'+link(s.get('website'),s['school'])+' · ICSEA '+E(s.get('ICSEA'))+' (background index, not performance)</p>' for s in nearby) or '<p>No school match in current dataset.</p>')+''.join('<p>'+link(s.get('source'),s['name'])+' Year 5 reading '+E(s.get('year5_reading_strong_and_exceeding_pct'))+'%; numeracy '+E(s.get('year5_numeracy_strong_and_exceeding_pct'))+'% ('+E(s.get('year'))+'); independently sourced, catchment unverified.</p>' for s in assessed)+'<p>'+link('https://schoolfinder.education.nsw.gov.au/','Verify catchment')+' · '+link('https://www.myschool.edu.au/','Check academic outcomes')+'</p></section>'
  body+='<section><h2>Parks and recreation: documented amenities, not a quality score</h2>'+(''.join('<p>'+link(z.get('source'),z['park'])+' — '+E(', '.join(z.get('features',[])))+'</p>' for z in pk) or '<p>Park evidence missing; not a claim that no parks exist.</p>')+'</section>'
  body+='<section><h2>Recorded crime</h2><p>2025 calendar-year BOCSAR counts: '+E(theft)+'; '+E(cr)+'. Counts are not population-adjusted. '+link(crime.get('source'),'BOCSAR data')+'</p><p>Separate derived rate (all incidents per 100,000): '+E(rate.get('rate_per_100k'))+'; '+E(rate.get('period'))+'; '+link(rate.get('source'),'rate source')+'</p></section>'
  body+='<section><h2>Bowerbird — additional suburb-level indicators</h2>'
  if bm:
   body+=detail_table(['Measure','Reported value'],[['2025 all-dwelling median',bmedian],['2020–2025 median growth',bgrowth],['Derived gross yield',byield],['2025 recorded crime per 1,000 residents',bcrime],['Change in crime rate since 2016',bval('crime_change','%')],['2025 estimated population',bval('population')],['2025 AM public transport accessibility',bptal],['SAL code',bm.get('sal_code')],['Council',bm.get('council')]])
   body+='<p>Downloaded '+E(bower_doc.get('retrieved_at'))+' · '+link(bower_doc.get('source'),'Bowerbird Analyst export')+' · '+link('https://bowerbirdau.com/about#data','Original publishers and licences')+'. Suburb indicators only; yield uses postcode rent and suburb median, not this dwelling. '+E(bower_doc.get('limitations'))+'</p>'
  else:body+='<p>No unambiguous suburb/postcode match.</p>'
  body+='</section><section><h2>PropertyLookup — separate property profile</h2>'
  if lp:
   body+=detail_table(['Reported attribute','Value'],[['Dwelling',lp.get('dwelling_type')],['Beds',lp.get('beds')],['Baths',lp.get('bathrooms')],['Car spaces',lp.get('parking')],['Reported area m² (not verified unit land)',lp.get('reported_area_m2')],['Lookup date',lp.get('checked_on')]])
   body+='<p>'+E(profile_status)+' · '+link(lp.get('source'),'PropertyLookup exact-address report')+' · '+E(lp.get('note'))+'</p>'
  else:body+='<p>'+E(profile_status)+'. No verified exact-address profile imported.</p>'
  body+='</section>'
  if dwelling in ('Townhouse','Apartment'):
   body+='<section><h2>BuildingTrace — building-level records</h2><p>'+E(building_status)+' · '+link(bt.get('source') or 'https://buildingtrace.com/','BuildingTrace')+'. '+E(bt.get('note','Building record has not been verified.'))+'</p>'
   if bt.get('status')=='BUILDING_RETRIEVED':body+=detail_table(['Field','Reported value'],[[f,bt.get(field)] for f,field in [('Strata plan','strata_plan'),('Builder','builder'),('First OC','first_oc'),('Orders in force','orders'),('Records as of','records_as_of')]])
   body+='<p>Confirm scheme identity, defects, special levies and current official order register; no match does not establish that the building is safe.</p></section>'
  if ep:
   body+='<section><h2>Current shortlist enrichment — coordinate provenance</h2><p>Address point source: '+E(ep.get('coordinate_source'))+'; scope: '+E(ep.get('address_scope'))+'. School archive '+E(ep.get('school_source_date'))+'; crime archive '+E(ep.get('crime_source_date'))+'. Planned central Parramatta journeys: '+E(commute)+'. A G-NAF point is not a registered title; a building-point query does not identify an individual apartment or clear risks.</p></section>'
  if vr.get('comparables'):
   body+='<section><h2>Additional reviewed comparable sales</h2>'+detail_table(['Address','Reported sale','Date','Beds/baths/car'],[[x['address'],money(x['amount']),x['date'],x['layout']] for x in vr['comparables']])+''.join('<p>'+link(x['source'],x['address']+' sale source')+'</p>' for x in vr['comparables'])+'<p>Reported comparable sales, not a valuation.</p></section>'
  body+='<section><h2>Open Land Fabric — separate cadastral lead</h2><p>'+E(fabric_status)+'</p>'
  if gf.get('status') in ('EXACT_ADDRESS_POINT','BUILDING_POINT_ONLY'):
   body+=detail_table(['Field','Reported value'],[['G-NAF identifier',gf.get('address_id')],['Latitude',gf.get('lat')],['Longitude',gf.get('lon')],['Candidate lot/plan',gf.get('legal_parcel_id')],['Match status',gf.get('status')],['Retrieved',gf.get('checked_on')]])
   body+='<p>'+link(gf.get('source'),'Open Land Fabric geocoding response')+' · '+link(gf.get('parcel_source'),'Parcel source')+' · '+E(gf.get('attribution'))+' · '+E(gf.get('use_restriction'))+'. Independent geocoding only; not registered title or individual unit location.</p>'
  else:body+='<p>No unambiguous match retrieved.</p>'
  body+='</section><section><h2>NSW government strata and current building orders</h2>'
  if sr:
   body+=detail_table(['Field','Government register result'],[['Scheme',sr['scheme']],['Registered address',sr['registered_address']],['Registered on (not build year)',sr['registration_date']],['Status',sr['scheme_status']],['Residential lots',sr['residential_lots']],['Last annual reporting',sr['annual_reporting']],['Checked',sr['checked_on']]])
   body+='<p>'+link(sr['source'],'NSW Strata Search')+' · '+E(sr['note'])+'</p>'
  else:body+='<p>No corroborated scheme record.</p>'
  if orders:
   body+=detail_table(['Search keyword','Returned result','Count','Checked'],[[x['query'],x['result'],x['result_count'],x['checked_on']] for x in orders])
   body+=''.join('<p>'+link(x['source'],'Register search: '+x['query'])+'</p>' for x in orders)
  else:body+='<p>Not checked.</p>'
  body+='<p>Current in-force register is not a historical defect report. Keyword search may match unrelated results or miss aliases. Obtain strata records and professional advice.</p></section>'
  if kr:
   body+='<section><h2>Knest — public preview</h2>'+detail_table(['Reported item','Value'],[[f,kr.get(v)] for f,v in [('Layout','layout'),('Land m²','land_m2'),('Land value (provider display, not market value)','land_value_display'),('Backyard aspect','backyard_aspect'),('Street type','street_type'),('Noise screening','noise'),('Bus','nearest_bus'),('Supermarket','nearest_supermarket'),('Parks','nearest_park'),('Risk note','risk_note')]])+'<p>'+link(kr['source'],'Knest property preview')+' · '+E(kr.get('note') or 'Dated provider evidence only')+'</p></section>'
  body+='<section><h2>Government neighbourhood overlays at matched address points</h2><p>Match scope: '+E(sp.get('address_scope','No exact point'))+' · '+E(spatial_doc.get('generated','Unknown'))+'. School zones change; confirm grades and address in '+link('https://schoolfinder.education.nsw.gov.au/','School Finder')+'.</p>'
  if sc:
   body+=detail_table(['Layer','School','Catchment type','Grades / commencement year'],[[n,a['school'],a['type'],str(a['grades'])] for n in ('primary','secondary','future') for a in sc.get(n,[])])
  else:body+='<p>Catchment evidence unavailable.</p>'
  body+='<p>'+link('https://data.nsw.gov.au/data/dataset/nsw-education-school-intake-zones-catchment-areas-for-nsw-government-schools','NSW Education catchment dataset')+'</p>'
  body+=detail_table(['BOCSAR offence layer','Mapped density'],[[n,', '.join(v['mapped_density']) or 'No contour at point — not zero crime'] for n,v in hot.items()]) if hot else '<p>Hotspot evidence unavailable.</p>'
  body+='<p>'+link('https://bocsar.nsw.gov.au/statistics-dashboards/open-datasets/hotspot-maps---data.html','BOCSAR hotspot source')+' · Contours are area-level density, not property offences or probability.</p>'
  if po.get('status')=='FETCHED':body+=detail_table(['Nearby facility','Type','Straight-line metres'],[[x['name'],x['type'],x['straight_line_m']] for x in po.get('within_1500m',[])])
  else:body+='<p>Nearby facility evidence unverified.</p>'
  body+='<p>'+link('https://maps.six.nsw.gov.au/arcgis/rest/services/public/NSW_POI/MapServer','NSW Spatial Services POI')+' · mapped point distances, not entrances, walking routes or quality.</p></section>'
  body+='<section><h2>Construction year and age</h2><p>'+E(age)+'; '+E(age_record.get('status','Construction status as advertised; completion and exact year unverified.' if r.get('new_kind') else 'No reliable exact-address construction year retrieved. Prior sale date does not prove construction year.'))+'</p>'+''.join('<p>'+link(u,'Construction year source')+'</p>' for u in age_record.get('sources',[]))+'</section>'
  body+='<section><h2>Previous completed sales — same property, not comparable houses</h2>'+ (detail_table(['Recorded date','Price','Contract date','Land reference','Source'],[[x.get('date'),money(x['amount']),x.get('contract_date'),x.get('legal'),x.get('source')] for x in history]) if history else '<p>No unambiguous same-address residence sale in current archive or researched profiles. Do not substitute a neighbour sale.</p>') + ''.join('<p>'+link(x.get('url'),'Sale source '+str(x['date']))+'</p>' for x in history)+'</section>'
  body+='<section><h2>Price guide history and cross-provider conflicts</h2>'+ (detail_table(['Observed','Provider','Low','High','Status','Notes'],[[x.get('observed_at'),x.get('source'),x.get('low'),x.get('high'),x.get('status'),x.get('notes')] for x in receipts]) if receipts else '<p>No dated guide observations in the earlier guide log.</p>')+''.join('<p>'+link(x.get('url'),str(x.get('source'))+' listing evidence')+'</p>' for x in receipts)+'</section>'
  body+='<section><h2>Flood, bushfire and rail access</h2><p>'+E(hr.get('method','No hazard and rail query data yet'))+'</p><p>Flood: '+E(flood)+' · '+link(h.get('flood',{}).get('source'),'NSW flood planning layer')+'</p><p>Bushfire: '+E(bush)+' · '+link(h.get('bushfire',{}).get('source'),'NSW bushfire prone land layer')+'</p><p>Nearest train station: '+E(station)+' · '+E(walk)+'</p><p>'+link('https://opendata.transport.nsw.gov.au/developers/documentation','TfNSW station data')+' · '+link('https://routing.openstreetmap.de/about.html','Walking route methodology')+' · '+link('https://flooddata.ses.nsw.gov.au/','Council flood studies / overland flow still required')+'</p></section>'
  body+='<section><h2>Independent valuation and comparable completed sales</h2>'+ (detail_table(['Provider','Low','Mid','High','Date'],[[x.get('provider'),money(num(x.get('low'))),money(num(x.get('mid'))),money(num(x.get('high'))),x.get('as_of')] for x in vals_est]) if vals_est else '<p>No model estimate evidence.</p>')+''.join('<p>'+link(x.get('source'),str(x.get('provider'))+' estimate source')+'</p>' for x in vals_est)
  if k in free_vals:body+='<p><b>Proplo cross-check:</b> '+E(free_vals[k].get('notes') or 'No notes available')+' Reported confidence: '+E(free_vals[k].get('confidence') or 'Unknown')+'. Do not average conflicting estimates.</p>'
  body+=(detail_table(['Comparable address','Sale price','Settlement','Land m²'],[[x.get('property_address'),money(num(x.get('price'))),x.get('settlement_date'),x.get('area_m2')] for x in comps]) if comps else '<p>No dedicated Valuer General comparable analysis for this address.</p>')
  body+=(detail_table(['Comparable address','Reported sold amount','Date','Land m²'],[[x.get('address'),money(num(x.get('amount') or x.get('price'))),x.get('sold') or x.get('date'),x.get('land_m2')] for x in public_comps]) if public_comps else '')
  body+='<p>Comparable properties are not the subject’s previous sales; differences in layout, land size and title matter. <a href="../valuer_general_comparables.html">Completed sale research</a> · <a href="../cross_source_assessment.html">Cross-provider research</a></p>'
  if k==key(special.get('address','')):
   body+='<p>'+E(special.get('research_conclusion'))+'</p><p>'+E(special.get('negotiation_framework'))+'</p><p><a href="../tyler_independent_valuation_research.html">Full Tyler Street valuation and next-door comparison</a></p>'
  body+='</section><section><h2>Additional property due diligence and family context</h2><p>'+E(fees_text)+'; incomplete amounts are not total ownership costs.</p><p>Tenancy: '+E(tenancy)+'; flood, insurance, construction and title must be confirmed.</p>'
  extra_notes=extra.get('notes',[])
  if isinstance(extra_notes,str):extra_notes=[extra_notes]
  body+=''.join('<p>'+E(x)+'</p>' for x in extp.get('warnings',[])+extra_notes)
  body+=''.join('<p>Alternative land area '+E(z.get('m2'))+' m²; '+E(z.get('note'))+' · '+link(z.get('source'),'source')+'</p>' for z in extra.get('land_alternatives',[]))
  body+=''.join('<p>'+E(x.get('school'))+': '+E(x.get('evidence'))+'</p>' for x in recognition.get('recognised_2025',[])+recognition.get('other_evidence',[]) if str(x.get('suburb','')).casefold()==sub.casefold())
  bench=benchmark.get(sub.casefold(),{})
  if bench:body+='<p>Area 12-month median (separate dataset): '+E(money(num(bench.get('house_median_aud'))))+'; '+E(bench.get('house_median_quality'))+'; '+link(bench.get('market_source'),'source')+'</p><p>Suburb-level road proxy, no traffic: '+E(str(bench.get('outbound') or 'Unknown'))+'; not peak commute.</p>'
  for z in seg:
   if z.get('suburb','').casefold()==sub.casefold():body+='<p>'+E(z.get('property'))+' segment: '+E(money(num(z.get('median_aud'))))+'; '+E(pct(z.get('annual_change_pct')))+'; '+link(z.get('source'),'source')+'</p>'
  ten=tenure.get(sub.casefold(),{})
  if ten:body+='<p>2021 Census-derived rental tenure: public '+E(ten.get('public_housing_authority_rentals'))+', community '+E(ten.get('community_housing_rentals'))+' households (not present-day address data or crime indicator). '+link(ten.get('source'),'source')+'</p>'
  body+='<p><a href="../baseline_comparison.html">West Ryde and Meadowbank family-home benchmark</a> · <a href="../latest.html">All earlier property research</a></p></section>'
  if r.get('new_kind'):
   body+='<section><h2>New-home purchase checks</h2><p>Confirm exact land title and registration, dwelling type, signed fixed-price inclusions and exclusions, site and soil costs, earthworks, fencing, landscaping, driveway, utilities, occupation certificate or completion date, builder licence and insurance. A land-only sale is not the completed home’s previous sale. Address-level hazard and 90-minute commute remain unverified unless independently evidenced.</p></section>'
  if dwelling in ('Townhouse','Apartment'):
   body+='<section><h2>Strata and attached dwelling checks</h2><p>Confirm registered lot and title, strata levies, capital works fund, special levies, building insurance, waterproofing, defects, cladding, parking on title, by-laws and s184 if applicable. The building parcel is not the individual unit’s land size; do not substitute a neighbouring unit’s sale history.</p></section>'
  body+='<section><h2>Prepurchase checks</h2><p>Exact workplace and school commute, title, flood, insurability, building/pest and real availability remain unverified.</p><ul>'+''.join('<li>'+E(x.replace('_',' '))+': '+E(v)+'</li>' for x,v in p.get('required',{}).items())+'</ul></section>'
  (DETAILS/ident).write_text(page(a,body),encoding='utf8')
  records.append(dict(address=a,dwelling_type=dwelling,region=reg,construction_category=kind,year_built_age=age,price=price,beds_baths_parking=layout,land=size,year_built=int(year) if year and 1800<=year<=current_year else '',last_sale=last,guide_change=delta,suburb_ytd=market,bowerbird_median_2025=bmedian,bowerbird_growth_5y=bgrowth,bowerbird_yield=byield,bowerbird_crime_rate=bcrime,bowerbird_ptal=bptal,propertylookup_status=profile_status,buildingtrace_status=building_status,openlandfabric_status=fabric_status,strata_scheme=strata_status,building_orders_status=order_status,knest_preview=knest_status,flood=flood,bushfire=bush,rail_station=station,rail_walk=walk,commute=commute,schools=stext,school_catchment=catchment,parks=parktext,nearby_amenities=amenities,theft=theft,crime=cr,crime_hotspots=hotspot,ownership_fees=fees_text,title=title,tenancy=tenancy,avm=avm,evidence_date=str(r.get('research_date',''))[:10],tier=tier,status=status))
 if conn:conn.close()
 n=sum(x['tier']=='Shortlist' for x in records);h=sum(x['tier']=='Parking review' for x in records);nt=sum(x['tier']=='Townhouse shortlist' for x in records);na=sum(x['tier']=='Apartment shortlist' for x in records)
 today=datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(timespec='minutes')
 body=f'<h1>NSW / ACT Home Hunter — summary</h1><p><a href="housing_review_current.html"><strong>Open the current property and condition review</strong></a> for later contract findings, inspection issues and submitted listings. This screen uses historical data.</p><p>Generated {E(today)} · Listing references, not a complete live feed. Hard purchase cap: $1m for houses, townhouses and apartments. House first; planned public transport to Parramatta within 90 minutes each way. Minimum 3 bed / 2 bath / 1 car for all categories.</p><div class="stats"><div class="stat"><b>{n}</b>3/2/1 priced house leads</div><div class="stat"><b>{nt}</b>Townhouse leads ≤ $1m</div><div class="stat"><b>{na}</b>Apartment/unit leads ≤ $1m</div><div class="stat"><b>{h}</b>Parking unknown / insufficient</div><div class="stat"><b>{len(records)}</b>All references incl. new-build designs</div><div class="stat"><b>0</b>Purchase cleared</div></div>'
 body+='<section><h2>Primary REA master screening — 24 Nov 2026</h2><p><b>Archived inventory, superseded by the current review:</b> 1,315 house listings (cap $950k / 90-minute planned commute), 182 townhouses (cap $850k / 60 minutes), and 1,470 apartments (cap $800k / 30 minutes). Source-based filters only; no property purchase-cleared. This legacy compatibility dashboard below retains historical $1m/90min rules and must not be mistaken for the current REA master conclusions.</p><p><a href="REA_MASTER_SCREENING_CONSOLE_20261124.html"><b>Open master 2,967-property search console</b></a> · <a href="REA_MASTER_DETAILED_REPORT_20261124.html">New detailed due diligence</a> · <a href="REA_MASTER_DETAILED_REPORT_20261124.pdf">Download 16-page report PDF</a> · <a href="REA_MASTER_DUE_DILIGENCE_MAP_20261124.html">Exact source-backed commute map</a></p></section>'
 body+='<section><p><b>How to read:</b> click the address for the individual report. Guide versus previous recorded sale is not a sale-price return or listing-price reduction. Suburb change compares ordinary non-strata residences for houses and strata residence medians (proxy, not exact dwelling-type segmentation) for apartments/townhouses Jan 1–'+E(cutoff.strftime('%d %b'))+' in '+E(str(cutoff.year-1)+'/'+str(cutoff.year))+' (minimum 10 sales each, mixed dwelling sizes; mirror update '+E(cutoff)+'). School catchments are official polygon matches, not enrolment guarantees. BOCSAR hotspot contours are density categories, not address crime counts. Amenity distances are straight-line to mapped points. School and park quality are not scored without comparable evidence. Unknown values are not zero. Reported construction year is not a building certificate; age is approximate at the current calendar year. New-home section is dated researched evidence, not an automated live builder feed. New build listings are dated snapshots, not verified stock; alternate designs can share a lot. Package price is not necessarily total move-in cost. Verify registration, fixed-price scope, site costs, occupancy certificate and settlement timing. Never infer construction year from sale date. NSW flood and bushfire results are address-point map checks, never clearance certificates; a no-hit does not rule out flood, overland flow or risks elsewhere on the lot. Rail station is nearest by straight-line, with estimated walking route (not live travel). Wider-region listing acquisition remains pending. ACT sale, crime, and school data are not covered by NSW datasets.</p><p><a href="search_setup.html">REA saved-search setup</a> · <a href="buyer_summary.csv">Download summary CSV</a> · <a href="new_home_summary.csv">New-home CSV</a> · <a href="property_first_shortlist.html">Existing detailed listing queue</a> · <a href="research_index.html">All prior research reports and evidence map</a> · <a href="pipeline_health.html">Source freshness &amp; pipeline health</a> · <a href="eight_house_full_due_diligence_20261122.pdf">Full eight-house PDF (20 pages)</a> · <a href="eight_house_full_due_diligence_20261122.html">Eight-house full due diligence: crime, schools, sales, flood and bushfire (22 Nov 2026)</a> · <a href="value_rank_current.html">Evidence-gated recommendations</a> · <a href="free_source_review.html">Free source review and outstanding access</a></p></section>'
 body+='<section><label>Show <select id="tier"><option value="eligible">All 3/1/1 shortlist leads</option><option value="Shortlist">House shortlist</option><option value="Townhouse shortlist">Townhouse shortlist</option><option value="Apartment shortlist">Apartment / unit shortlist</option><option value="Parking review">Parking review</option><option value="New package">New house-and-land packages</option><option value="New completed — review">New completed homes (review)</option><option value="Under construction — review">Under construction (review)</option><option value="all">All property references</option></select></label> <label>Dwelling <select id="dwelling"><option value="all">All types</option><option>House</option><option>Townhouse</option><option>Apartment</option><option>Unknown</option></select></label> <input id="q" placeholder="Search address, region or suburb"><div class="scroll"><table><thead><tr>'+''.join('<th>'+E(x)+'</th>' for x in ['Property address','Dwelling type','Region','Construction category','Year built / age','Guide (AUD)','Beds/baths/car','Land','Previous sale','Guide vs last sale','Suburb YTD change','Bowerbird median 2025 (all dwellings)','5-year suburb growth','Derived gross yield','Suburb crime /1,000','PTAL (0–6)','PropertyLookup crosscheck','BuildingTrace status','Open Land Fabric match','NSW strata scheme','Building Commission search','Knest preview','Flood zone','Bushfire zone','Nearest rail station','Walk to station','AM/PM transit','Schools','Mapped school catchments','Parks','Amenities (straight-line)','Theft (2025)','Crime (2025)','BOCSAR local hotspot contours','Known ownership costs','Title / Lot','Tenancy','AVM estimates','Evidence date','Group','Status'])+'</tr></thead><tbody>'+''.join(out)+'</tbody></table></div></section><script>const q=document.getElementById("q"),t=document.getElementById("tier");const d=document.getElementById("dwelling");function f(){for(const r of document.querySelectorAll("tbody tr"))r.hidden=!(t.value==="all"||r.dataset.tier===t.value||(t.value==="eligible"&&["Shortlist","Townhouse shortlist","Apartment shortlist"].includes(r.dataset.tier)))||!(d.value==="all"||d.value===r.dataset.dwelling)||!r.textContent.toLowerCase().includes(q.value.toLowerCase())}q.oninput=t.onchange=d.onchange=f;f()</script>'
 (REPORTS/'buyer_dashboard.html').write_text(page('Buyer summary',body),encoding='utf8')
 if records:
  with (REPORTS/'buyer_summary.csv').open('w',newline='',encoding='utf8') as f:
   w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)
  with (REPORTS/'new_home_summary.csv').open('w',newline='',encoding='utf8') as f:
   w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(x for x in records if x['tier'] in ('New package','New completed — review','Under construction — review'))
 print('DASHBOARD',len(records),'headline leads',n,'parking review',h,'detail pages',len(out),'last sale known',sum(r['last_sale']!='Unknown' for r in records),'suburb trend known',sum(not r['suburb_ytd'].startswith('Unknown') for r in records))
if __name__=='__main__':run()
