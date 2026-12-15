"""Home review agent. Read canonical snapshots, resolve evidence once and persist decisions."""
import home_evidence as ev
import hazard_reconciliation as hz
import home_overlay_ranking as overlay
import home_priority_recovery as recovery
import address_scope_recovery as addr_scope
import home_value_cost_context as vc
import neighbourhood_tenure as nt
from pathlib import Path
import sqlite3,json,gzip,re,collections,statistics,html,sys,datetime,os,hashlib,math
from html import escape as E
ROOT=Path(__file__).resolve().parent
def read(path):return json.loads(path.read_text())
def extract():
 import price_movement, buyer_rules as rules, official_site_context as site, school_metrics as sm, building_age as ba

 db=sqlite3.connect('file:'+str(ROOT/'data/search_twice_weekly/listing_history.sqlite')+'?mode=ro',uri=True)
 db.row_factory=sqlite3.Row

 state=dict(db.execute('select name,value from monitor_state'))
 run=state['current_search_run']; rid=state['inventory_review_id']
 if '--after-search' in sys.argv:
  capture=read(ROOT/'data/search_twice_weekly/search_latest.json')
  if capture.get('status')!='OK' or capture.get('run_at')!=run:raise RuntimeError('Latest successful search and review must match')
 p=read(ROOT/'reports/phone_page_data_current.json')
 assert p['review']==rid and run==p['inventory_run']
 doc=json.loads(gzip.decompress(db.execute('select json_gzip from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(rid,)).fetchone()[0]))
 D=doc['dossiers']; audit,family=ev.enrich(D,doc,run,rid)
 db.execute('BEGIN'); r,M,O=ev.rebuild(db,run,D)
 assert r==run and set(M)==set(D) and doc['inventory_run']==run
 P={v['a']:v for v in (dict(zip(p['cols'],x)) for x in p['rows'])}
 cards={z[0]:json.loads(z[1]) for z in db.execute('select listing_id,payload from monitor_search_cards where run_at=?',(run,))}
 gate=list(db.execute('select * from monitor_intake_gate where run_at=?',(run,)))
 assert len(gate)==len(cards)
 skipped=[]
 for z in gate:
  i=z['listing_id']; c=cards[i]
  if not z['eligible'] or z['dwelling_key'] not in D:
   skipped.append([i,c['address'],c['price_text'],z['reason'] if not z['eligible'] else 'UNRESOLVED',c['property_type'],c['beds'],c['baths'],c['cars'],c.get('banner'),c.get('url'),c.get('price_high'),c.get('auction')])
 texts={str(i):v or '' for i,v in db.execute('select listing_id,description from monitor_listing_detail_captures order by captured_at')}
 rows=[]
 recovered=recovery.load(db)
 scoped=addr_scope.load(db)
 hazard_cache=hz.current(db)
 age_db=sqlite3.connect('file:'+str(ba.DB)+'?mode=ro',uri=True) if ba.DB.exists() else None
 for k,x in D.items():
  a=x['address']; y=P[a]; h=M[k][2]; o=O.get(k,{}).get('summary') or {}
  m=x['market']; q=x['opportunity']; g=x['guide']; f=x['fields']; l=x['campaigns']
  ids=[str(v['listing_id']) for v in l]; c=cards[ids[0]]; t=texts.get(ids[0]) or m.get('fallback_description','')
  assert M[k][0]==a and (M[k][1]=='UNDER_OFFER_OR_CONTRACT')==y['inactive']
  v=(m.get('independent_market') or {}).get('valuation') or {}
  rent=(m.get('independent_market') or {}).get('rent') or {}
  land=(m.get('property_size') or {}).get('land') or {}
  lot=re.search(r'\d+//DP\d+',land.get('reference') or '')
  fees=m.get('outgoing_evidence') or {}; extra=m.get('official_extra_context') or {}
  bus=extra.get('bus_service') or {}; st=m.get('station') or {}
  nearby=x.get('nearby_crime_hotspots') or {}; sub=m.get('suburb_sales') or {}
  repair=recovery.attach(x,k,recovered)
  if repair:
   if not st.get('station'):st=repair['station']
   if nearby.get('status')!='CHECKED':nearby=repair['crime']['near']
   if q['street_crime']=='UNKNOWN':q=dict(q,street_crime=repair['crime']['status'],high_at_point=repair['crime']['high'])
   if not f.get('commute',{}).get('value') and repair['commute'].get('value'):
    f=dict(f,commute=dict(value=repair['commute']['value'],source=repair['commute']['source'],date=repair['checked_at'][:10]))
  def findval(key,source='official_extra_rows'):
   return next(((';'.join(i['value'].split(';')[:2]) if key=='Official elevation' else i['value'].split(';')[0])[:90] for i in m.get(source,[]) if i['label'].startswith(key) and not re.search('unavailable|no completed|blocked',i['value'],re.I)),None)
  def hit(pat):
   return list(dict.fromkeys(z.group(0).lower() for z in re.finditer(pat,t,re.I)))[:4]
  flags=hit(r'\b(?:dual occupancy|duplex|semi[- ]detached|community (?:scheme|title|levy|fees)|villa|townhouse|shared driveway|attached dwelling|over 55s?|retirement village|leasehold)\b')
  works=list(dict.fromkeys(q['works']+rules.signals(t)+hit(r'\b(?:rebuild|rebuilding|rebuild or redevelop|renovate.{0,12}rebuild|renovator.s delight|complete renovation required|fire damage|major repairs|unregistered land|proposed dwelling|land registration|construction commencement|construction to commence|indicative images only|not yet constructed|build contract|to be constructed)\b')))
  notes=hit(r'\b(?:tenanted|currently leased|lease expires|existing tenant|leased until|external bathroom|second bathroom outside|unapproved|subject to tenancy|as is condition|original condition|needs work|renovation project|easement|asbestos|uninhabitable)\b')
  status=hit(r'\b(?:under offer|under contract|deposit taken|deposit received|sold by|investors only|over[ -]55s?|retirement village)\b')
  if re.search(r'\bthree[ -]bedrooms?\b',t,re.I) and f['layout']['value'][0]>=4: notes.append('verify bedroom count')
  if re.search(r'\b(?:tenancy|tenant in place|leased at|lease ends|rented at|lease until)\b',t,re.I):notes.append('check possession')
  method=q['auction'] or c.get('auction') or ('Check auction wording' if re.search(r'\b(?:auction on site|auction onsite|auction guide|auction this|will be auctioned|auction date|unless sold prior|bidding starts)\b',t,re.I) else '')
  sales=[[z['address'],z['contract'],z['price_aud'],z['land_m2']] for z in v.get('comparables',[])]
  works+=hit(r'\b(?:land value(?: only)?|value (?:is )?in (?:the )?land|land bank(?:ing)?|block value|demolition site|site value|knock[- ]?down|development site|unfit for habitation|not habitable|not liveable|structural damage|major renovation|renovation project|extensive renovations|derelict|uninhabitable|as is where is|detonate|builder.s delight|redevelop(?:ment)? opportunity|build your dream|fixer[- ]upper|house & land|fire[- ]damaged)\b')
  flags+=hit(r'\b(?:community facilities|community scheme|common wall|terrace home|terraced house|row house)\b')
  condition=hit(r'\b(?:ensuite|en-suite|modern kitchen|family bathroom|fitted kitchen|well[- ]maintained|living (?:areas?|rooms?|spaces?)|ducted air|split[- ]system|kitchen|main bathroom|separate shower|laundry)\b')
  year=q.get('year');age=q['age_status']
  provenance=[v['name'] for v in x.get('building_age',{}).get('checklist',[]) if v.get('status')=='EVIDENCE' and v.get('observation',{}).get('year')==year and year]
  source=', '.join(provenance) or ('Prior reported year' if year else 'No reliable build year')
  years={int(z[1]) for z in re.finditer(r'\b(?:built|constructed|completed|year built)\s*(?:in|:|circa|around)?\s*((?:19|20)\d\d)\b',t,re.I) if not re.search(r'\b(granny flat|extension|kitchen|pergola|garage|addition|studio|pool|renovation|carport|shed|bathroom|deck)\b',t[max(0,z.start()-70):z.start()].split('.')[-1],re.I) and int(z[1])<=int(run[:4])}
  if years and age!='CONFLICT':
   if len(years)>1 or (year and int(year) not in years):age='CONFLICT';year=None;source='Conflicting years'
   elif not year:age='REPORTED';year=next(iter(years));source='Archived ad, explicit year'
  if age_db is not None:
   cached=ba.assess(ba.records(age_db,a),x.get('category') or '',a)
   if cached['status']=='CONFLICT' or (year and cached['year'] and year!=cached['year']):
    age='CONFLICT';year=None;source='Conflicting reported construction years'
   elif cached['year'] and not year and age!='CONFLICT':
    year=cached['year'];age=cached['status'];source='Cached '+', '.join(sorted({z['source'] for z in cached['observations'] if z.get('year')==year and z.get('level') in ('reported','confirmed')}))+' (reported unless confirmed)'
  if age=='CONFLICT':year=None
  layers=[[z['label'],z['value'],z.get('date')] for z in m.get('official_site_rows',[]) + m.get('official_extra_rows',[])] if not y['inactive'] else []
  if year:x['review_flags']=[r for r in x['review_flags'] if not r.startswith('Construction year unknown')]
  sitepoint=site.point(x)
  location=scoped.get(k,{})
  if location.get('address')!=a:location={}
  if location and location.get('station') and not st.get('station'):st=location['station']
  if location and not f.get('commute',{}).get('value') and location.get('commute',{}).get('value'):
   loc_commute=location['commute']
   try:valid=abs((datetime.date.today()-datetime.date.fromisoformat(loc_commute['journey_date'])).days)<=7
   except (KeyError,ValueError,TypeError):valid=False
   if valid:f=dict(f,commute=dict(value=loc_commute['value'],source=loc_commute['source'],date=loc_commute['journey_date']))

  tenure_context=nt.attach(db,k,sitepoint["xy"]) if sitepoint else None
  address_resolved=bool(sitepoint or sm.repaired_catchments().get(k,{}).get("point"))
  hazard=hz.resolve(x,k,hazard_cache)
  rows.append(dict(address_location=location,hazard_evidence=hazard,contract_blockers=x['blockers'],neighbourhood_tenure=tenure_context,priority_recovery=repair,value_condition=vc.condition(t),cost_sources=m.get('official_outgoing_estimates') or {},overlay_context={**m.get("official_site_context",{}),**m.get("official_extra_context",{})} if not y["inactive"] else {},address_resolved=address_resolved,a=a,k=k,ids=ids,url=c['url'],ty=x.get('category') or (f.get('type') or {}).get('value') or 'unresolved',b=f['layout']['value'],lo=g.get('lower_aud'),hi=g.get('upper_aud'),raw=g.get('raw'),strict=x['strict']['result'],missing=x['strict']['missing'],failed=x['strict']['failed'],inactive=y['inactive'],hold=bool(x['blockers']),lane=q['lane'],flags=x['review_flags'],works=works,attached=flags,notes=notes,status=status,auction=method,stale=x.get('guide_stale'),bounded=g.get('upper_limit_known_from_ad'),text=bool(t) and not q['partial_text'],year=year,age=age,age_source=source,scores=family.get(k,[]),condition=condition,layers=layers,routekm=st.get('route_km'),busday=bus.get('departures_7_to_19'),busdate=bus.get('service_date'),busstatus=bus.get('status'),routes=bus.get('routes'),sitehits=[f for f,z in m.get('official_site_context',{}).items() if 'heritage' in f and z.get('status')=='POINT_INTERSECTION'],tr=f.get('commute',{}).get('value') or y['tr'],station=[st.get('station'),st.get('straight_km'),st.get('walk_minutes')],schoolscore=[(z.get('standard_score') or {}).get('score') for level in ['primary','secondary'] for z in (m.get('school_performance') or {}).get(level,[])[:1]],schools=[z.get('school') for level in ['primary','secondary'] for z in (m.get('schools') or {}).get(level,[])][:4],bus=[bus.get('nearest_stop'),bus.get('distance_m'),bus.get('departures_7_to_9')],risk=[hazard[f]['code'] for f in ('flood','bushfire')],crime=q['street_crime'],high=q['high_at_point'],near=nearby.get('categories') if nearby.get('status')=='CHECKED' else None,dist=nearby.get('distances_m'),subcrime=y['cp'],sp=y['spr'],sqm=land.get('m2'),lot=lot[0] if lot else None,adland=c.get('land_m2'),fee=[(fees.get(z) or {}).get('annual_aud') for z in ['strata','council_rates','water_rates']],council=((m.get('official_outgoing_estimates') or {}).get('council') or {}).get('ordinary_annual_aud'),val=[v.get('comparison_count'),v.get('median_aud'),v.get('p25_aud'),v.get('p75_aud')],sales=sales,sub=[sub.get('count'),sub.get('median'),sub.get('months')],rent=[rent.get('median_weekly_aud'),rent.get('sample_count')],past=[[z.get('contract'),z.get('price')] for z in (m.get('own_sales') or [])[-2:]],dom=(m.get('days_on_market') or {}).get('days'),local=h['campaigns'],provider=o.get('price_history') or [],pc=h['provider_timeline_counts']['cut_count'],pre=h['pre_cutoff_provider']['cut_count'],card=[o.get('earlier_observed_price'),o.get('provider_current_price')] if o and not o.get('price_history') else None,road=findval('Road hierarchy'),crash=findval('Reported road'),water=findval('Mapped hydro'),terrain=findval('Official elevation','official_site_rows'),over=[name for name,z in extra.items() if z.get('status')=='POINT_INTERSECTION' and name!='estuary_catchment'],inspection=c.get('inspection'),badprice=bool((c['price_low'],c['price_high'])!=(g.get('lower_aud'),g.get('upper_aud'))),evidence=q['cautions'][:5]))
 if age_db is not None:age_db.close()
 db.close()
 return dict(audit=audit,run=run,rid=rid,rows=rows,gate=dict(collections.Counter(z['reason'] for z in gate)),skip=skipped,counts=doc['counts'],policy=rules.POLICY)


def money(v):return '$'+format(v,',.0f') if isinstance(v,(int,float)) else 'unknown'
def span(lo,hi):return money(lo)+('–'+money(hi) if lo!=hi else '')
def calc(x,policy):
 history=ev.timeline(x);x['history']=history
 x['overlay_ranking']=overlay.assess(x.get('overlay_context',{}))
 signal=history['counts']['drop'];reset=bool(history['counts']['withdrawn'] or history['counts']['relisted'])
 lc=sum(z['cut_count'] for z in x['local'].values())
 goal=policy['preferred_budget_aud']; cap=policy['max_purchase_price_aud']; lo=x['lo']; hi=x['hi']
 ty=x['ty']; rule=policy['type_policies'].get(ty,{})
 b=x['b']; tr=x['tr']; sp=isinstance(x['sp'],list)
 strata=sp or bool(x['attached']) or '/' in x['a'].split()[0] or ty!='house'
 trip=max(tr) if tr and len(tr)==2 and None not in tr else None
 reasons=[]
 if x['inactive']: group='Under offer'
 elif any(('specific conflict' in z or 'known flood' in z or 'conflicting price/auction' in z) for z in x['flags']):group='Hold'
 elif x['hold'] or x['risk']!=['N','N'] and 'H' in x['risk'] or x['badprice']: group='Hold'
 elif x['status']:group='Status or occupancy'
 elif x['works']:group='Works or land'
 elif x['year'] and int(x['year'])<policy['type_policies']['house']['construction_year_min']:group='Older dwelling'
 elif ty not in ('house','townhouse') or not lo or lo>cap or not all((z or 0)>=n for z,n in zip(b,rule['min_layout'])) or len(b)<3:group='Outside or type check'
 elif trip and trip>rule['journey_minutes_each_way']:group='Commute over limit'
 elif hi and hi>cap:group='Range over $1m'
 elif x['auction'] or not x['bounded']:group='Auction or open guide'
 elif any('Detached house type not clear' in z or 'community scheme' in z or 'duplex title check' in z or 'legal uncertainty' in z for z in x['flags']) or 'verify bedroom count' in x['notes'] or (x['sqm'] and x['adland'] and abs(x['adland']/x['sqm']-1)>.15): group='Verify first'
 elif not x['address_resolved']:group='Verify first'
 elif x['strict']!='WITHIN SCREEN' or not trip or not x['text'] or x['stale'] or x['risk']!=['N','N'] or x['crime']=='UNKNOWN' or x['near']==None or x['lane'] in ('WATCH','OUTSIDE','HOLD','VERIFY'):group='Verify first'
 elif len(x['condition'])<2 or x['sitehits'] or set(x['over'])&{'land_acquisition','historical_fire','mapped_easement','riparian_lands'}:group='Verify first'
 elif ty=='townhouse':group='Townhouse' 
 elif strata or any('bathroom' in v or 'title' in v or 'tenancy' in v for v in x['flags']):group='Title or attached'
 else:group='House'
 n,median,p25,p75=x['val']
 badarea=bool(x['sqm'] and x['adland'] and abs(x['adland']/x['sqm']-1)>.15)
 valid=bool(n and n>=5 and median and not strata and not badarea)
 gap=100*(1-hi/median) if valid and hi and x['bounded'] and not x['auction'] else None
 wide=bool(valid and p25 and (p75-p25)/median>.35)
 # Each factor limited, unknown history earns neither reward nor penalty.
 budget=max(0,20-max(0,(hi or cap)-goal)/10000)+min(4,max(0,(goal-(hi or cap))/30000))
 if lo and lo<=goal< (hi or cap):budget+=3
 # Lot-matched benchmarks lack condition adjustments and earn zero points.
 travel=max(0,(90-(trip or 90))*.29)+(2 if (x['station'][2] or 999)<=15 else 0)
 family=4*(b[0]>=4)+4*(b[1]>=2 and 'external bathroom' not in x['notes'] and not any('bathroom' in f for f in x['flags']))+2*(b[2]>=2)
 street=0
 if x['crime']!='UNKNOWN' and x['near'] is not None:
  street=10 if x['near']==[] and not x['high'] else (4 if not x['high'] else -min(12,len(x['high'])*4))
  street-=min(6,len(x['near'] or [])*1.5)
 # No generic penalty for evidence gaps or ambiguous wording; actual known risks only.
 risk=-3*bool(x['year'] and int(x['year'])<1996)
 if strata and vc.finite(x['fee'][0]) and x['fee'][0]>=0:risk-=min(5,x['fee'][0]/1000)
 hist=min(7,2*history['current']+min(3,max(0,history['net_pct'] or 0)*.4)) if history['current'] else 0
 if history['last'] in ('rise','mixed','withheld'):hist=0
 if any('Inconsistent' in v or 'Conflicting' in v or 'Guide changed' in v for v in history['checks']):hist*=.5
 values=stage_ratings(x)
 x['school_fallback']=icsea_fallback(x)
 academic=sum(max(-5,min(5,(v-100)*.55)) if v is not None else 0 for v in values)
 risk-=3*bool(set(x['notes'])&{'currently leased','tenanted'})
 parts=dict(budget=budget,travel=travel,family=family,schools=academic,street=street,overlays=x['overlay_ranking']['net'],checks=risk,history=hist)
 reasons=list(x['works']+x['status']+x['notes']+x['failed']+x['missing'])
 if not x['address_resolved']:reasons.insert(0,'Exact dwelling address not verified; '+('development/street-number location recovered; unit, title and whole-site checks outstanding' if x.get('address_location',{}).get('point') else 'location requires verification')+'; retained for conditional research, not purchase clearance')
 if x['year'] and x['year']<1996:reasons.append('Built before 1996')
 if not x['year']:reasons.append('Construction year unverified (neutral; confirm before purchase)')
 if not x['text']:reasons.append('Full description missing')
 # School coverage is advisory, never a gate or a property warning. See school_coverage().
 if strata or group=='Title or attached':reasons.append('Check title, levies and scheme records')
 if x['high']:reasons.append('High density at mapped point')
 elif x['near']:reasons.append('Nearby high-density contour')
 if x['sitehits'] or x['over']:reasons+=x['sitehits']+x['over']
 if x['risk']!=['N','N']:reasons.append('Resolve flood or bushfire mapping')
 if x.get('contract_blockers'):reasons.extend('Property-specific hold: '+str(z) for z in x['contract_blockers'])
 if len(x['condition'])<2:reasons.append('Limited interior evidence')
 x['reasons']=list(dict.fromkeys(reasons))
 parts={k:round(v,1) for k,v in parts.items()}
 score=round(sum(parts.values()),1)
 x.update(group=group,parts=parts,score=score,base=round(score-parts['history'],1),lc=lc,signal=signal,reset=reset,full=history["current"],gap=gap,wide=wide,badarea=badarea,trip=trip,goal=bool(hi and hi<=goal and x['bounded'] and not x['auction']),strata=strata)
 x['value_cost_context']=vc.assess(x) if x['address_resolved'] and not x['inactive'] else {}
 return x
def process(j,prev):
 old={z[0]:z for z in prev}
 D=j['rows']
 for x in D:
  calc(x,j['policy'])
  x['old']=next((old[i] for i in x['ids'] if i in old),None)
 groups=['House','Townhouse','Title or attached','Year to verify','Older dwelling','Verify first','Auction or open guide','Range over $1m','Works or land','Status or occupancy','Hold','Commute over limit','Outside or type check','Address unresolved','Under offer']
 for g in groups:
  pool=[x for x in D if x['group']==g]
  for by in ['base','score']:
   for i,x in enumerate(sorted(pool,key=lambda x:(-x[by],x['hi'] or 1e9,x['a'])),1):x[by+'rank']=i
 D.sort(key=lambda x:(groups.index(x['group']),x['scorerank']))
 return D


def esc(v):return E(str(v if v is not None else 'unknown'))
def trips(x):
 return ' / '.join(f'{v:g}' for v in x['tr'])+' min' if x['trip'] else 'Trip unverified'
def link(x):return '<a href="'+esc(x['url'])+'" target="_blank" rel="noopener">'+esc(x['a'])+'</a>'
def fact(x):
 return span(x['lo'],x['hi'])+' · '+' / '.join(map(str,x['b']))+' · '+trips(x)
def stage_ratings(x):
 values=[]
 for stage in ('primary','secondary'):
  schools=[v for v in x['scores'] if v['stage']==stage and v['exact'] and v['status']!='NOT_APPLICABLE_SENIOR_CAMPUS']
  usable=[v['score'] for v in schools if isinstance(v['score'],(int,float)) and not isinstance(v['score'],bool) and math.isfinite(v['score']) and v['score']>0]
  values.append(round(statistics.mean(usable),1) if usable else None)
 return values
def icsea_fallback(x):
 # Only when neither mapped academic stage is available. Do not convert background into achievement.
 if x.get('inactive') or not x.get('address_resolved') or any(v is not None for v in stage_ratings(x)):return None
 result={}
 for stage in ('primary','secondary'):
  result[stage]=[dict(name=z.get('name'),code=z.get('code'),value=z['icsea'],data_date=z.get('icsea_data_date')) for z in x['scores'] if z['stage']==stage and z['exact'] and z['status']!='NOT_APPLICABLE_SENIOR_CAMPUS' and isinstance(z.get('icsea'),(int,float)) and not isinstance(z['icsea'],bool) and math.isfinite(z['icsea']) and z['icsea']>0]
 return dict(metric='ICSEA',benchmark=1000,primary=result['primary'],secondary=result['secondary'],academic_points=0) if any(result.values()) else None
def school_coverage(x):
 values=stage_ratings(x);fallback=icsea_fallback(x)
 def label(stage,v):
  if v is not None:return str(v)+' academic'
  if fallback and fallback[stage]:return 'ICSEA '+', '.join(f"{z['value']:g}" for z in fallback[stage])+' (background; academic neutral)'
  return 'unavailable (neutral)'
 return ' · '.join(stage.title()+': '+label(stage,v) for stage,v in zip(('primary','secondary'),values))
def school_line(x):
 names=' · '.join((v['name'].replace('Public School','PS').replace('High School','HS')+' '+(str(v['score'])+' ('+str(v['year'])+')' if v['score'] else 'unrated')) for v in x['scores'] if v['exact'])
 return school_coverage(x)+(' · '+names if names else '')
def changes(x):
 h=x['history']; c=h['counts']
 lines=[f"{c['drop']} cuts, {c['rise']} rises, {c['withdrawn']} withdrawals, {c['relisted']} relistings, {c['mixed']} mixed changes, {c['withheld']} withheld. Current campaign cuts {h['current']}."]
 if h['initial'] and h['net_pct']!=None:lines.append(f"First observed current campaign low {money(h['initial'])} → {money(x['lo'])} ({-h['net_pct']:+.2f}%).")
 lines.append(' → '.join(f"{day} {typ} {span(low,high) if low else ''} ({src if src=='archive' else 'REA '+src})" for day,typ,low,high,src in h['events']) or 'No dated prices')
 if h['omitted']:lines.append(str(len(h['omitted']))+' overlapping archived records excluded. REA takes precedence.')
 if x['card']:lines.append('Undated evidence outside totals '+money(x['card'][0])+' → '+money(x['card'][1]))
 if not x['provider']:lines.append('Earlier movements unknown.')
 return lines+h['checks']
def details(x):
 lines=[]
 def add(k,v):lines.append([k,str(v)])
 def words(v):return ', '.join(map(str,v))
 add('Listing',str(x['raw'])+' · '+x['ty']+' · '+str(x['auction'] or 'No auction flag')+' · '+str(x['inspection'] or 'No inspection time saved'))
 add('Current decision',x['group']+' · '+words(x['reasons']))
 if x.get('address_location'):
  z=x['address_location'];pt=z.get('point') or {};add('Address recovery',z.get('status','').replace('_',' ').title()+' · '+str(pt.get('official_address') or 'No reliable official point')+' · '+str(z.get('scope'))+' · '+str(z.get('checked_at')))
  if z.get('station'):add('Location-level transport scope',z['station']['scope']+' · '+str(z.get('commute',{}).get('scope','Two-way commute not verified')))
  if z.get('site_hazards'):
   for field,hs in z['site_hazards'].items():
    counts=collections.Counter(v['code'] for v in hs['points']);add(field.title()+' development-site screening',str(dict(counts))+' · '+hs['scope'])
  if z.get('street_evidence'):
   st=z['street_evidence'];add('Street-only transport context',str(st.get('nearest_station_samples'))+' · sampled direct-distance range '+str(st.get('sampled_straight_km_range'))+' km; not property distance')
 add('Prior framework',x['lane'].title()+' · '+x['strict']+' · '+words(x['failed']+x['missing'])+(' · incomplete ad' if not x['text'] else '')+(' · contradictory pricing' if x['badprice'] else ''))
 add('Checks',words(x['status']+x['works']+x['attached']+x['notes']+(['24 Nov flag traced to external bathroom approval and age. Confirm both.'] if x['ids']==['152550884'] else x['flags'])) or 'Confirm legal layout, condition and possession.')
 for v in changes(x):add('Asking history',v)
 add('Budget',('Upper guide '+money(x['hi']-800000)+' above $800k' if x['hi'] and x['hi']>800000 else money(800000-x['hi'] if x['hi'] else None)+' below $800k at the upper guide')+(' · indicative only' if not x['bounded'] else '')+' · '+str(x['dom'] if x['dom']!=None else 'unknown')+' days observed locally')
 add('Title & area',(x['sp'][0] if isinstance(x['sp'],list) else x['lot'] or 'Plan unverified')+f" · ad {x['adland'] or 'unknown'} m² · recorded {x['sqm'] or 'unknown'} m² · "+('check conflicting areas · ' if x['badarea'] else '')+'build year '+str(x['year'] or 'unknown')+' ('+str(x['age']).lower()+')')
 if x['gap']!=None:
  n,med,low,up=x['val'];add('Sales',f'{n} land-matched sales · middle half {span(low,up)} · median {money(med)} · upper guide {abs(x["gap"]):.1f}% '+('below' if x['gap']>=0 else 'above')+' median'+(' · wide spread' if x['wide'] else ''))
  add('Contracts','  |  '.join(f'{a} · {d} · {m:g} m² · {money(pr)}' for a,d,pr,m in x['sales'][:5] if m))
 else:add('Sales','No comparable building valuation. '+(f"Broader suburb sample {x['sub'][0]} sales, {money(x['sub'][1])} median over {x['sub'][2]} months. Layout and land mix vary." if x['sub'][1] else 'Obtain similar settled sales.'))
 if x['past']:add('Past sale records',' · '.join(str(d)+' '+money(v) for d,v in x['past'])+' · verify address, interest and title')
 st,km,walk=x['station'];stop,dist,n=x['bus']
 add('Transport',trips(x)+' · '+(f'{st}, {km} km direct, {walk or "unknown"} min estimated walk' if st else 'Station unknown')+' · '+(f'{stop}, {dist} m direct, {n} scheduled pickups 7–9 am' if stop else 'Bus service unconfirmed'))
 add('School coverage',school_coverage(x)+' · one mapped score is sufficient; missing academic stages contribute zero points and never block ranking.')
 if x['school_fallback']:
  for t in ('primary','secondary'):
   for z in x['school_fallback'][t]:add('ICSEA '+t,z['name']+' · '+f"{z['value']:g} (national benchmark 1000; background, not academic performance) · school master extract "+str(z['data_date']))
 for z in x['scores']:
  add(z['stage'].title(),z['name']+' · '+z['basis']+' · '+(f"Year {z['grade']} index {z['score']} in {z['year']} · reading {z['reading']} / numeracy {z['numeracy']}" if z['score'] else z['status'].replace('_',' ').lower())+' · '+', '.join(z['urls']))
 add('Condition',', '.join(x['condition']) or 'Unverified')
 add('Age source',x['age_source'])
 add('Travel details',f"Station walking route {x['routekm'] or 'unknown'} km · bus timetable {x['busdate'] or 'unavailable'} · 7am–7pm pickups {x['busday'] if x['busday']!=None else 'unknown'} · routes {x['routes'] or 'unverified'}")
 def risk(v):return {'H':'hit','N':'no point hit','R':'review'}.get(v,'unknown')
 add('Map screening','Flood '+risk(x['risk'][0])+' · bushfire '+risk(x['risk'][1])+' · official mapped address only; not whole-parcel or council clearance')
 for f,z in x.get('hazard_evidence',{}).items():
  n=z.get('archived_map') or {}; fresh=z.get('fresh') or {}
  add(f.title()+' official map evidence','Archived '+risk(z['archived_map_code'])+' ('+str(n.get('date') or 'unavailable')+') · recheck '+risk(fresh.get('code'))+' ('+str(fresh.get('checked_at') or 'not checked')+') · '+str(z.get('point_scope') or 'no official point')+' · '+str(fresh.get('source') or n.get('source') or 'source unavailable')+(' · DISAGREEMENT — review retained' if z['conflict'] else ''))
  for note in z['other_evidence']:add(f.title()+' separate document / other evidence',str(note['summary'])+' · '+str(note['source'])+' · '+str(note['date']))
 for blocker in x.get('contract_blockers',[]):add('Property-specific hold',str(blocker))
 if x['over']:add('Other mapped layers',words(x['over']).replace('_',' '))
 high=words(x['high']) or ('none' if x['crime']=='NO_HIGH_AT_POINT' else 'unknown')
 near=words([z+' '+str(d)+' m' for z,d in (x['dist'] or {}).items()]) or (words(x['near']) if x['near'] else 'none' if x['near']==[] else 'unknown')
 add('High-density contours','At point '+high+' · within 200 m '+near+' · suburb vs NSW '+(f"{x['subcrime']:+.1f}%" if x['subcrime'] is not None else 'unknown'))
 add('Site',' · '.join(z for z in [x['road'],('Reported crashes 2021–25, '+x['crash']) if x['crash'] else '',x['terrain'],x['water']] if z) or 'Site evidence missing')
 fmt=lambda z:'$'+format(z,',.2f') if z is not None else 'unverified'
 add('Annual charges',' · '.join(k+' '+fmt(v) for k,v in zip(['Strata','Council','Water'],x['fee']))+(' · separate ordinary council estimate '+fmt(x['council'])+' excluding extras' if x['council'] else ''))
 ctx=x.get('value_cost_context') or {}
 if ctx:
  v=ctx['valuation'];co=ctx['costs'];trends=ctx['suburb_trends'];housing=ctx['housing']
  gp=ctx.get('government_planning') or {}
  add('Government planning history',str(gp.get('status','NOT_RESEARCHED'))+' · '+str(len(gp.get('records',[])))+' address-matched records · not proof of completion or current dwelling layout')
  for r in gp.get('records',[]):
   add('Planning '+r['endpoint'],r['id']+' · '+str(r['status'])+' · '+str(r['determined'] or r['lodged'])+' · '+', '.join(r['types'])+' · '+r['source'])
  add('Matched dwelling valuation',v['status']+' · '+str(v.get('count',0))+' comparable sales · '+(money(v.get('median_aud'))+' median; research only' if v.get('median_aud') else 'no qualified estimate')+' · '+v['method'])
  for z in v['comparables']:add('Matched sale',z['address']+' · '+z['contract']+' · '+money(z['price_aud'])+' · '+str(z['beds'])+'/'+str(z['baths'])+'/'+str(z['cars'])+' · '+z['condition']+' · '+str(z['listing_url']))
  add('Recurring ownership costs','Reported/assumed subtotal '+money(co['known_subtotal_annual'])+'/yr · missing '+', '.join(co['missing'])+' · '+co['scope'])
  for n,z in co['scenario'].items():add('Cost scenario '+n,(money(z['amount']) if 'amount' in z else span(z.get('low'),z.get('high')))+' per year · '+z['basis'])
  if co['conditional_total_range_annual']:add('Conditional annual running cost',span(*co['conditional_total_range_annual'])+' · not quote')
  budget=co.get('purchase_budget_scenarios') or {}
  if budget.get('rows'):
   add('Purchase and mortgage scenarios','30 years principal and interest · 90% or 95% LVR · illustrative 6.60% or 6.70% · first-home duty conditional on eligibility and dutiable value; no lender quote.')
   for r in budget['rows']:
    add('Budget scenario',money(r['price_aud'])+' price · '+str(round(r['lvr']*100))+'% LVR at '+str(r['rate_pct'])+'% · '+money(r['monthly_pi_aud'])+'/month mortgage · '+money(r['stamp_duty']['conditional_first_home_aud'])+' conditional duty · '+money(r['deposit_plus_conditional_duty_aud'])+' deposit + duty (partial upfront cost)'+(' · '+span(*r['partial_monthly_budget_range_aud'])+' partial monthly cost incl illustrative maintenance' if r['partial_monthly_budget_range_aud'] else ' · combined monthly cost unavailable'))
   add('Budget exclusions','Special levies, legal and inspection fees, LMI, utilities and other unresolved outgoings excluded; not actual total. Strata/common-property cost overlap not assumed away.')

  for n,z in trends.get('periods',{}).items():add(('Townhouse-labelled cohort ' if trends.get('version')=='TOWNHOUSE_TRENDS_V1' else 'Suburb ')+n+' month median trend',str(z['change_pct'])+'% · '+str(z['current']['count'])+' current / '+str(z['previous']['count'])+' previous sales · through '+z['current']['end_exclusive']+' · mix-sensitive; no price prediction' if z['change_pct'] is not None else 'Insufficient observations')
  if trends.get('version')=='TOWNHOUSE_TRENDS_V1':
   for n,z in trends.get('proxy_periods',{}).items():
    for label in ('strata_150_600_proxy','strata_180_600_proxy'):
     q=z[label];add('Townhouse proxy '+n+'m '+label.replace('strata_','').replace('_proxy','').replace('_','–')+' m²', (str(q['change_pct'])+'% · ' if q['change_pct'] is not None else 'Thin sample · ')+str(q['current']['count'])+' current / '+str(q['previous']['count'])+' prior; mixed-type proxy, NOT townhouse-only')
    add('Townhouse direction sensitivity '+n+'m','Same direction across filters' if z['direction_robust_across_area_filters'] else 'Insufficient or divergent proxy evidence')
   add('Townhouse trend method',trends['scope'])
  area=housing.get('sa1_context') or {}
  if area.get('status')=='SA1_AREA_CONTEXT':
   add('ABS neighbourhood housing tenure (2021)',f"SA1 {area['sa1_code']} · {area['occupied_households']} occupied dwellings · public {area['public_share_pct']}% · community {area['community_share_pct']}% · combined {area['combined_share_pct']}% · statistical area {area.get('area_sqkm')} km² · aggregate, not individual dwelling proximity")
  else:add('ABS neighbourhood housing tenure (2021)',area.get('status','UNAVAILABLE')+' · neutral')
  add('Social housing context',housing['exact_proximity_status']+' · '+housing['scope'])
  if x.get('priority_recovery'):add('Recovered transport and crime evidence',x['priority_recovery']['checked_at']+' · coordinate-bound NSW official sources · walking route not inferred')
 if x['rent'][0]:add('Rental context',money(x['rent'][0])+f" weekly median · {x['rent'][1]} postcode/type/bedroom bonds · Sep–Nov 2026")
 old=x['old']
 add('Earlier report',f"#{old[1]} · {old[2][0]} · {html.unescape(old[4])}" if old else 'Listing ID absent')
 if x['group'] in ('House','Townhouse','Title or attached','Year to verify'):
  add('Points',' · '.join(f'{k} {v:+g}' for k,v in x['parts'].items())+f" · total {x['score']} · group rank without → with history #{x['baserank']} → #{x['scorerank']}")
 ov=x['overlay_ranking']
 add('Overlay ranking',f"{ov['core_usable']}/21 core checks with usable evidence; net {ov['net']:+g} points (deductions {ov['deductions']:+g}, bus bonus {ov['bus_bonus']:+g}, cap adjustment {ov['cap_adjustment']:+g}). Missing data neutral, not clearance.")
 for field,z in ov['fields'].items():add('Overlay score · '+field.replace('_',' '),f"{z['evidence'].replace('_',' ')} · {z['points']:+g} raw points · {z['reason']} · {z['status']} · {z['checked_at'] or 'date unavailable'}")
 for title,value,date in x['layers']:add(title,value+' · '+str(date or 'date unavailable'))
 return lines
def pack(x):
 ranked=x['group'] in ('House','Townhouse','Title or attached','Year to verify')
 return dict(a=x['a'],url=x['url'],id='/'.join(x['ids']),g=x['group'],t=x['ty'],lo=x['lo'],hi=x['hi'],b=x['b'],trip=x['trip'],tr=trips(x),facts=fact(x),old=x['old'][1] if x['old'] else 0,rank=x['scorerank'] if ranked else 0,lc=x['lc'],pc=x['pc'],sig=x['signal'],cur=x['full'],yr=x['year'],sch=school_line(x),ratings=stage_ratings(x),school_fallback=x['school_fallback'],overlay_net=x['overlay_ranking']['net'],overlay_core_usable=x['overlay_ranking']['core_usable'],summary=travel_text(x),counts=x['history']['counts'],reset=x['reset'],goal=x['goal'],auction=bool(x['auction']),clear=x['near']==[] and x['crime']=='NO_HIGH_AT_POINT',active=not x['inactive'],gap=x['gap'],hidden=bool(x['signal'] and x['old'] and 'cut' not in x['old'][2]),warn=' · '.join(x['reasons'][:4]),data=details(x))
def travel_text(x):
 st,km,walk=x['station'];stop,m,n=x['bus']
 return (f'{st} · {km} km direct · {walk or "?"} min walk' if st else 'Station unknown')+' · '+(f'Bus {m} m direct · {n} AM pickups' if stop else 'No verified nearby bus')
def stats(j,prev):
 D=j['rows'];A=[x for x in D if not x['inactive']]
 return dict(matched=len(D),active=len(A),address_resolved=sum(x['address_resolved'] for x in A),address_unresolved=sum(not x['address_resolved'] for x in A),eligible_school_one=sum(x['address_resolved'] and any(v is not None for v in stage_ratings(x)) for x in A),eligible_icsea_fallback=sum(bool(x['school_fallback']) for x in A),eligible_school_both=sum(x['address_resolved'] and all(v is not None for v in stage_ratings(x)) for x in A),groups=dict(collections.Counter(x['group'] for x in D)),known=sum(bool(x['year']) for x in A),older=sum(bool(x['year'] and x['year']<1996) for x in A),dated=sum(x['pc']!=None for x in A),either=sum(x['signal']>0 for x in A),repeat=sum(x['signal']>=2 for x in A),current=sum(x['full']>=2 for x in A),both=sum(all(v is not None for v in stage_ratings(x)) for x in A),one=sum(any(v is not None for v in stage_ratings(x)) for x in A),bus=sum(x['bus'][1]!=None for x in A),station=sum(x['station'][1]!=None for x in A),journey=sum(bool(x['trip']) for x in A),layers=sum(len(x['layers']) for x in A),unpriced=j['gate'].get('NO_NUMERIC_PRICE',0))
def section(j,prev):
 s=stats(j,prev);D=j['rows'];A=[x for x in D if not x['inactive']]
 H=[x for x in D if x['group']=='House'];T=[x for x in D if x['group']=='Townhouse']
 def tab(head,body):
  return '<div class="scroll"><table><thead><tr>'+''.join('<th>'+v+'</th>' for v in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+str(z)+'</td>' for z in row)+'</tr>' for row in body)+'</tbody></table></div>'
 def stat(n,t):return '<div><strong>'+str(n)+'</strong>'+t+'</div>'
 def intro(n,t):return f'<small>NSW HOME REVIEW &nbsp; / &nbsp; {n}</small><h2>{t}</h2>'
 def ratings(x):return esc(school_coverage(x))
 def short(x):
  return [link(x),x['year'] or 'Unknown',span(x['lo'],x['hi']),'/'.join(map(str,x['b'])),ratings(x),trips(x)]
 def panel(x,tag,why):
  return f"<article><small>{tag}</small><h3>{link(x)}</h3><b>{x['year'] or 'Year unverified'} · {fact(x)}</b><p>{esc(school_line(x))}</p><p>{esc(why)}</p></article>"
 title=f"""<div class="mast"><small>NSW &nbsp; / &nbsp; FAMILY HOME REVIEW &nbsp; &nbsp; {j['run'][:10]} &nbsp; · &nbsp; {j['run'][11:16]} Sydney</small><h1>Which homes fit the family?</h1><p>1996+ preferred; unknown neutral &nbsp; · &nbsp; $800k preferred &nbsp; · &nbsp; $1m maximum &nbsp; · &nbsp; No knockdown or rebuild</p></div>"""
 title+='<div class="stats">'+stat(s['active'],'without offer flag')+stat(len(H),'house candidates')+stat(len(T),'townhouse candidates')+stat(sum(not x['year'] for x in H+T),'ranked with year unknown')+'</div>'
 header=['REA listing','Year','Guide','Beds / bath / car','School P / S','AM / PM']
 title+='<p class="muted">The year may be reported or advertised. None of these homes has purchase clearance. School P / S is the Year 5 and Year 9 reading and numeracy index, with NSW at 100. Times are planned trips to central Parramatta and back.</p>'
 fixed=j['rid']==ev.SNAPSHOT and H and H[0]['ids']==['152777680'] and [x['ids'][0] for x in H+T]==['152777680','152892236','152713732','152546988','152355168','151527492']
 if fixed:
  a=H[0]
  title+=f"""<div class="hero"><small>FIRST ENQUIRY &nbsp; / &nbsp; CONFIRM POSSESSION BEFORE A VISIT</small><h2>{link(a)}</h2><b>Reported 2019 &nbsp; · &nbsp; {fact(a)}</b>
  <p><b>Why it leads</b> &nbsp; REA moved from $870,000–$920,000 to $840,000–$870,000. The home has a main bathroom, ensuite and separate double garage. Its low guide is $40,000 above target. Check the lease end date, vacant possession and whether the house itself is freestanding. The listing describes the garage as detached.</p>
  <p><b>Schools</b> &nbsp; Bardia Public School 101.1 (2025) and Ingleburn High School 92.8 (2026). The primary result is slightly above NSW. The high school result is lower.</p>
  <p><b>Transport and site</b> &nbsp; Edmondson Park station is 870 m straight-line, about 17 minutes’ walk. The bus stop opposite Bardia Public School is 182 m away with 11 departures from 7 to 9 am. No flood or bushfire point hit. A high theft-from-vehicle contour is 19 m away. Check street parking, noise, title and insurance.</p></div>"""
 title+='<h2>Ranked separately by dwelling type</h2>'
 title+=tab(header,[short(v) for v in H[:4]+T[:2]]) if H or T else '<p>No property has enough evidence for this group.</p>'
 title+='<p class="muted">The first '+str(min(len(H),4))+' rows are house advertisements. Townhouses follow. Listing links open REA. Confirm price, title, layout, occupancy and physical condition before relying on the shortlist.</p>'
 if not fixed:
  def brief(x):
   h=x['history']
   movement=(f"First low {money(h['initial'])} to {money(x['lo'])}. " if h['initial'] else "Opening guide unverified. ")
   return f"{x['age_source']}. {movement}{h['current']} cuts and {h['rises']} rises this campaign. {travel_text(x)}. " + (', '.join(x['reasons']) or 'Confirm condition, possession and approvals.')
  chosen=H[:2]+T[:2]
  if chosen:
   lead=chosen[0]
   title+=f'<div class="hero"><small>FIRST ENQUIRY · {lead["group"].upper()}</small><h2>{link(lead)}</h2><p>{esc(brief(lead))}</p><p>{esc(school_line(lead))}</p></div>'
  more=intro('02','What to check')+'<div class="grid">'+''.join(panel(x,x['group'].upper(),brief(x)) for x in chosen)+'</div>'
  watch=sorted([x for x in A if x['group'] in ('House','Townhouse','Title or attached') and not x['year'] and (x['goal'] or x['full']>=2)],key=lambda x:-x['score'])
  if watch:more+='<h2>Ranked opportunities with unverified construction year</h2>'+tab(header,[short(v) for v in watch[:5]])
  coverage=intro('03','One history for each listing')+'<p>DropBee is frozen. Only REA adds observations. Changes at a source boundary or a new listing ID are never counted as reductions without dated evidence.</p>'
  coverage+='<div class="stats">'+stat(s['dated'],'dated archive records')+stat(s['either'],'at least one cut')+stat(s['repeat'],'2+ across history')+stat(s['current'],'2+ in latest campaign')+'</div>'
  coverage+=f"<h2>School and transport coverage</h2><p>Of {s['active']} homes, {s['both']} have both school scores, {s['one']-s['both']} have one and {s['active']-s['one']} have neither. One mapped score is sufficient; each missing stage is neutral, even when both are missing. School scores compare reading and numeracy with the same-year NSW benchmark of 100. Confirm catchments before relying on the results.</p><p>Station distance is recorded for {s['station']}, the two-way trip for {s['journey']} and bus service within 500 m for {s['bus']}. See the interactive report for each of the 32 site outcomes. Unavailable layers remain open.</p>"
  return [title,more,coverage]
 two=intro('02','Which compromise suits your family?')
 two+='<div class="grid">'
 two+=panel(H[1],'SHORTER COMMUTE','Werrington station is 400 m direct and about 10 minutes on foot. The ad describes a freestanding home and a downstairs bedroom with bathroom access. The current low is $50k below the archived $999k. A high theft-from-vehicle contour crosses the mapped point. Four high categories lie within 200 m.')
 two+=panel(T[0],'WITHIN THE PREFERRED BUDGET','The original $780k fell to $700k, then rose to $715k. At $750k you retain $50k below the target. St Marys station is about 27 minutes on foot. Check SP92344, levies, defects and the mapped domestic-assault contour at the point.')
 two+=panel(H[2],'CLOSE TO THE COMMUTE LIMIT','The 1996 year just meets the preference. The low guide rose from $800k to $845k. Macarthur station is about 18 minutes on foot. The return trip leaves only 1½ minutes before the 90-minute limit. Three high categories are nearby.')
 two+=panel(T[1],'FASTEST TOWNHOUSE TRIP','The archived ad explicitly says built in 2019. A stop is 110 m away. Compared with Oxley Park, this saves about 23–24 minutes each way and costs at least $200k more. Review salinity mapping, vehicle crime, strata costs and SP97960.')
 two+='</div>'
 two+='<h2>Good leads held back by evidence gaps</h2>'
 def at(prefix):return next(x for x in D if x['a'].startswith(prefix))
 two+=tab(['REA listing','Price / year','Reason to wait'],[[link(x),span(x['lo'],x['hi'])+' · '+str(x['year'] or 'unknown'),why] for prefix,why in [
 ('15 Private','Four bedrooms, two bathrooms and no nearby high contour. Two cuts in one chain. Confirm completion year. A modern interior does not establish a build date.'),
 ('5/66 Barry','Three price cuts. A 2023 strata registration does not establish construction year. Verify levies and review four nearby high categories.'),
 ('13 Wedgetail','The card says four bedrooms but the description repeatedly says three. Check the approved layout.'),
 ('22 Gerring','Removed from the house ranking. The reported 1960 build is outside preference and the second bathroom is external. Neither land area nor lot-based sales can override age.') ] for x in [at(prefix)]])
 two+='<p class="muted">The 2022 house at 99 Arthur Allen Drive, Bardia has an extra bedroom, but three high-density categories at the point and no qualifying bus service within 500 m in the saved timetable. The 2019 Bardia home has the stronger overall fit.</p>'
 three=intro('03','One history for each listing')
 three+=f"""<p>DropBee is frozen. The archive supplies dated events up to the first REA observation for the exact campaign. From that point REA controls. A matching same-day opening price can close an earlier movement once. A discrepancy alone never creates a cut.</p>
 <div class="stats">{stat(s['dated'],'dated archive records')}{stat(s['either'],'at least one cut')}{stat(s['repeat'],'2+ across history')}{stat(s['current'],'2+ in latest campaign')}</div>"""
 three+=tab(['Example','Chronology','How it counts'],[
 ['15 Private Circuit','$1.099m → $999k → $949k–$999k','Two cuts. The archived $949k overlaps the local change. The upper guide remained $999k.'],
 ['37 Spur Street','$999k → $949k → $949k–$979k','One historical cut. The first REA range confirms the same low.'],
 ['670 George Street','$975k → $900k → $880k → withdrawn → relisted at $750k','Two earlier cuts, one withdrawal, one relisting and zero new cuts.'],
 ['3/4 Braddon Street','$780k → $700k → $715k–$750k','One cut and one rise. The price recovery removes the negotiation bonus.']])
 three+='<h2>School and transport coverage</h2>'
 three+=f"""<p>Of {s['active']} homes, <b>{s['both']}</b> have usable results for both mapped stages, {s['one']-s['both']} have one and {s['active']-s['one']} have neither. One mapped score is sufficient; missing stages contribute zero ranking points and do not exclude a property. A suburb option receives no points. Results use the latest complete same-year reading and numeracy pair. Compare each against NSW 100. This measures academic performance only.</p>
 <p>Station distances are available for {s['station']} homes, two-way plans for {s['journey']} and a scheduled bus stop within 500 m for {s['bus']}. Distances are straight-line unless marked as routes. A departure count includes all directions and destinations.</p>
 <div class="note"><b>Site coverage</b> &nbsp; All 32 stored outcomes per active home are shown in the interactive report. {j['audit']['status']['terrain'].get('NO_EXACT_LOCATION',0)} homes lack a verified point for terrain. A recorded failure or unavailable source leaves a check open. Confirm title, easements, flood and fire exposure, insurance, building and pest, planning approvals and schools before committing.</div>"""
 three+='<footer>Sources &nbsp; REA capture and archived advertising, frozen DropBee events, NSW Spatial Services, Planning Portal, BOCSAR, TfNSW, NSW school profiles and ACARA benchmarks. School results are secondary-source reports. <a href="https://schoolfinder.education.nsw.gov.au/index">NSW School Finder</a><a href="https://www.nsw.gov.au/housing-and-construction/buying-and-selling-property/buying-property-nsw/inspecting-a-property/inspection-reports">Inspection reports</a></footer>'
 return [title,two,three]


CSS="""
*{box-sizing:border-box}body{margin:0;background:#f4f3ed;color:#193839;font:16px/1.5 system-ui,sans-serif}main{max-width:1020px;margin:auto;padding:18px}section{background:#fff;padding:26px;margin-bottom:18px;border-radius:14px}a{color:#08665f;text-decoration-thickness:1px;text-underline-offset:3px}h1,h2,h3{font-family:Georgia,serif;line-height:1.15;margin:10px 0}h1{font-size:clamp(32px,5vw,51px);font-weight:normal}h2{font-size:29px}h3{font-size:21px}p{margin:8px 0 13px}small,.k{font-weight:750;font-size:12px;letter-spacing:1.2px;color:#8a501c}.mast{background:#103c3b;color:white;padding:22px;border-radius:10px}.mast small{color:#a9e3d1}.stats,.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}.stats{grid-template-columns:repeat(4,1fr);padding:16px 0;border-bottom:1px solid #d9e5df}.stats div{font-size:14px}.stats strong{display:block;font:34px Georgia;color:#096457}.grid article{border-top:3px solid #b8d4c8;padding:12px 6px}.muted,footer{color:#506366;font-size:14px}.hero,.note{border-radius:8px;background:#e9f4ef;padding:18px;margin:14px 0}.note{background:#fff4de}.hero p:last-child,article p:last-child,.mast p:last-child{margin-bottom:0}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:15px}td,th{text-align:left;vertical-align:top;border-bottom:1px solid #d3dfdc;padding:10px}th{background:#ebf1ee;color:#1b524c}td:first-child{min-width:130px;font-weight:600}summary{cursor:pointer;overflow-wrap:anywhere}details{border-top:1px solid #c9d6d1;padding:12px 0}summary strong{font-size:18px;color:#125c52}summary div{padding-top:4px}.tags{color:#895018;font-size:14px}.bar{display:flex;gap:9px;flex-wrap:wrap;margin-bottom:14px}select,button,input{font:inherit;max-width:100%;border:1px solid #aac0b9;border-radius:7px;background:white;padding:9px;color:#154543}button{cursor:pointer;background:#e2f0eb}button:hover{background:#bdded3}input{width:100%}label{font-size:14px}select{display:block}dl{margin:8px 0;display:grid;grid-template-columns:176px 1fr;font-size:15px}dt,dd{border-top:1px solid #e3eae7;padding:7px;margin:0;overflow-wrap:anywhere}dt{font-weight:650}nav{padding:6px 0 17px}nav a{margin-right:16px}.count{font-weight:700;padding:10px 0}footer a{margin-right:10px}.hero h2 a{color:#113e3b}
@media(max-width:660px){main{padding:6px}section{padding:14px}.grid,dl{display:block}.stats{grid-template-columns:1fr 1fr}.hero,.mast{padding:13px}article{margin-bottom:14px}table{font-size:14px}td,th{padding:7px}dd{border:none;padding-top:0}h2{font-size:25px}.bar label{width:100%}select{width:100%;font-size:16px}}
@page{size:A4;margin:12mm 12mm 11mm}
@media print{body{background:white;font-size:9.7pt;line-height:1.34;print-color-adjust:exact;-webkit-print-color-adjust:exact}main{max-width:none;padding:0}section{margin:0;padding:0;border-radius:0}.sheet+.sheet{break-before:page}.web,nav{display:none}.mast{padding:14px}h1{font-size:29pt}h2{font-size:18pt;margin:12px 0 7px}h3{font-size:13.5pt;margin:6px 0}.stats{padding:10px 0}.stats strong{font-size:20pt}.stats div,small,.muted,footer{font-size:9pt}.hero,.note{padding:12px;margin:10px 0}td,th{padding:5.2px 6px;font-size:9.65pt}p{margin:6px 0 9px}article,.grid article{padding:8px 4px}.scroll{overflow:visible}td:first-child{max-width:172px}.sheet:first-of-type td:first-child{min-width:112px}.sheet:first-of-type td,.sheet:first-of-type th{font-size:9.1pt}.sheet:nth-of-type(2) td{font-size:9pt}tr{break-inside:avoid}}
"""
UI=r"""
<section id="explore" class="web"><small>PROPERTY EXPLORER</small><h2>Find a home or check an exclusion</h2>
<p>Combine filters. Select an address to see the evidence and open its listing. Known pre-1996 dwellings stay outside preferred groups. Unknown construction years are neutral and ranked alongside other eligible homes. School scores are shown for mapped catchments. Open a card for individual layers and the complete price chain.</p>
<div class="bar"><button onclick="preset('House','','')">Houses</button><button onclick="preset('Townhouse','','')">Townhouses</button><button onclick="preset('Active','goal','repeat')">≤ $800k + repeated</button><button onclick="preset('Active','','missed')">Newly flagged cuts</button><button onclick="preset('Intake','','')">Screened out</button><button onclick="preset('All','','')">Reset all</button></div>
<form id="form" class="bar"><input type="search" id="q" aria-label="Search address or ID" placeholder="Search all addresses, suburbs or REA IDs">
<label>Group<select id="g"><option>All</option><option value="Active">Address resolved / no offer flag</option><option>Intake</option></select></label>
<label>Type<select id="t"><option value="">All types</option><option>house</option><option>townhouse</option></select></label>
<label>Build evidence<select id="age"><option value="">Any age</option><option value="fit">1996 onward</option><option value="new">2010 onward</option><option value="old">Before 1996</option><option value="missing">Unverified</option></select></label>
<label>School indices<select id="school"><option value="">Any coverage</option><option value="both">Both mapped scores</option><option value="one">At least one academic score</option><option value="fallback">ICSEA fallback only</option><option value="high">Both ≥ 100</option><option value="primary">Primary ≥ 100</option></select></label>
<label>Guide<select id="price"><option value="">Any price</option><option value="goal">Upper ≤ $800k</option><option value="low">Lower ≤ $800k</option><option value="stretch">Above $800k, within cap</option><option value="auction">Auction flag</option></select></label>
<label>Movements<select id="moves"><option value="">All histories</option><option value="cut">Any dated cut</option><option value="repeat">2+ across history</option><option value="same">2+ latest campaign</option><option value="local">REA cuts</option><option value="missed">Newly flagged</option><option value="reset">Withdrawal or relist</option><option value="none">No dated cut observed</option></select></label>
<label>Order<select id="sort"><option value="">Review order</option><option value="price">Lowest upper guide</option><option value="trip">Shortest longer trip</option><option value="cuts">Most historical cuts</option><option value="old">Previous position</option><option value="gap">Largest sales gap</option></select></label>
<label><input style="width:auto" type="checkbox" id="calm"> No mapped high within 200 m or at point</label>
<label><input style="width:auto" type="checkbox" id="bath"> 2+ advertised bathrooms</label></form>
<div id="count" class="count" aria-live="polite"></div><div id="list"></div><button id="more">Show more</button>
<noscript>Open the downloaded HTML in a browser with JavaScript for address search. The inspection brief above is readable offline without scripts.</noscript></section>
<script>
const $=id=>document.getElementById(id),rows=JSON.parse($('data').textContent);
const el=(tag,s)=>{let e=document.createElement(tag);e.textContent=s;return e};
for(const s of new Set(rows.map(x=>x.g)))$('g').add(new Option(s,s));
function preset(group,price,moves){$('form').reset();$('g').value=group;$('moves').value=moves;$('price').value=price;run()}
let shown=[],offset=0;
function run(){
const y=$('age').value,r=$('school').value,g=$('g').value,t=$('t').value,z=$('price').value,m=$('moves').value,q=$('q').value.trim().toLowerCase(),o=$('sort').value;
shown=rows.filter(x=>(!y||!x.intake&&({fit:x.yr>=1996,new:x.yr>=2010,old:x.yr&&x.yr<1996,missing:!x.yr})[y])&&(!r||!x.intake&&({both:x.ratings.every(Boolean),one:x.ratings.some(Boolean),fallback:!!x.school_fallback,high:x.ratings.every(n=>n>=100),primary:x.ratings[0]>=100})[r])&&(!q||(x.a+' '+x.id).toLowerCase().includes(q))&&(g==='All'||g===x.g||g==='Active'&&x.active||g==='Intake'&&x.intake)&&(!t||x.t===t)&&(!z||({goal:x.goal,low:x.lo&&x.lo<=800000,stretch:x.lo>800000&&x.hi<=1000000&&!x.auction,auction:x.auction})[z])&&(!m||!x.intake&&({cut:x.sig>0,repeat:x.sig>=2,same:x.cur>=2,local:x.lc>0,missed:x.hidden,reset:x.reset,none:!x.sig})[m])&&(!$('calm').checked||x.clear)&&(!$('bath').checked||x.b[1]>=2))
const key=x=>({price:x.hi||1e10,trip:x.trip||9999,cuts:-(x.sig||0),old:x.old||99999,gap:-(x.gap??-9999)})[o];
if(o)shown.sort((a,b)=>key(a)-key(b));offset=0;$('list').replaceChildren();moreRows()
}
function moreRows(){
for(const x of shown.slice(offset,offset+25)){
const d=el('details',''),s=el('summary','');s.append(el('strong',x.a),el('div',x.facts));if(!x.intake){s.append(el('div','Build year '+(x.yr||'unverified')+' · '+x.sch),el('div',x.summary))}const status=el('div',x.g+(x.rank?' #'+x.rank:'')+(x.intake?'':' · Cuts '+x.sig+' ('+x.cur+' current) · rises '+x.counts.rise+' · withdrawals '+x.counts.withdrawn+' · relistings '+x.counts.relisted+(x.old?' · old #'+x.old:''))+(x.warn?' · '+x.warn:''));status.className='tags';s.append(status);d.append(s);
if(x.url&&x.url.startsWith('https://www.realestate.com.au/')){let a=el('a','REA '+x.id+' ↗');a.href=x.url;a.target='_blank';a.rel='noopener';d.append(a)}
const dl=el('dl','');for(const [k,v] of x.data)dl.append(el('dt',k),el('dd',v));d.append(dl);$('list').append(d)}
offset=Math.min(shown.length,offset+25);$('count').textContent=shown.length+' matches · '+offset+' shown';$('more').hidden=offset>=shown.length
}
$('form').onsubmit=e=>e.preventDefault();$('form').oninput=run;$('more').onclick=moreRows;run()
</script>"""
def render(j,prev):
 D=process(j,prev); s=stats(j,prev); gate=j['gate']; pages=section(j,prev)
 data=[pack(x) for x in D]
 for i,a,raw,reason,t,b,h,c,banner,url,hi,au in j['skip']:
  kind=t.lower() or ('townhouse' if 'property-townhouse-' in url else 'house' if 'property-house-' in url else 'other')
  label={'NO_NUMERIC_PRICE':'Unpriced','CRIME_THRESHOLD':'Suburb threshold','NO_USABLE_ADDRESS':'Address unavailable','UNRESOLVED':'Identity unresolved','ABOVE_LOWER_GUIDE_CAP':'Above cap','LAYOUT':'Layout below collection criteria'}[reason]
  auction=bool(au or 'auction' in raw.lower())
  data.append(dict(id=i,a=a or 'Address withheld',t=kind,g=label,intake=True,active=False,hi=hi,goal=bool(hi and hi<=800000 and not auction and not re.search('over|from|above',raw,re.I)),auction=auction,url=url,b=[b,h,c],facts=(raw or 'No numerical guide')+f' · {b} / {h} / {c}',warn=' · '.join(filter(None,[banner,au])),data=[['Intake',label+' · outside the matched review. Verify status and all screening fields before comparison.']]))
 assert len(data)+j['counts']['duplicate']==sum(gate.values())
 assert len(set(x['k'] for x in D))==len(D)
 assert all((x['year'] is None or x['year']>=1996) and len(x['condition'])>=2 for x in D if x['group'] in ('House','Townhouse'))
 assert all(x['address_resolved'] and not x['inactive'] and x['hi']<=1000000 and not x['hold'] and not x['works'] and x['trip']<=(60 if x['group']=='Townhouse' else 90) and not x['auction'] for x in D if x['group'] in ('House','Townhouse'))
 missing=[html.unescape(z[3]) for z in prev if not any(z[0] in x['ids'] for x in D)]
 about=f"""<section class="web" id="audit"><small>AGENT RULES AND COVERAGE</small><h2>How the ranking works</h2>
 <p>Known pre-1996 homes remain outside preferred groups; missing or conflicting construction years are neutral, not eligibility gates. Homes need a numeric bounded guide within $1m, 3/1/1 or better, interior evidence, complete descriptions, acceptable planned travel and no blocking flags. A reported year remains subject to verification. Strata dates do not establish build years. Older dwellings, works, unconfirmed types, auctions, unresolved hazards and under-offer listings remain searchable separately. Unknown years remain clearly labelled; no age points are awarded or deducted for absence alone.</p>
 <p>Address coverage: {s['address_unresolved']} of {s['active']} without offer flag lack an exact usable point and remain in conditional research unless another independent gate applies; {s['address_resolved']} have a usable location, of which {s['eligible_school_one']} have a mapped school academic score and {s['eligible_icsea_fallback']} have mapped ICSEA background values as a separate fallback. Unresolved addresses are retained for conditional research and are not automatically labelled new construction. A development address does not establish legal unit identity, completion or whole-site hazard clearance. Academic score absence alone never excludes a resolved address.</p>
 <p>Land area and area-matched sales receive zero points. Neither can establish the value of the building. An excluded older home is not automatically a demolition case. Check the separate tables for the reason an ad was set aside.</p>
 <p>Within a group, the guide, slower trip, station walk, bus service, rooms, mapped crime, road and site flags, occupancy, strata costs and net price movements affect priority. Up to 7 history points are possible. A final rise, mixed change or withheld guide cancels that bonus. Repeated cuts alone cannot move a home between groups.</p>
 <p>Each mapped school stage can add or subtract up to five points at 0.55 per index point above or below 100. The NSW index benchmark is 100. One mapped primary or secondary score is sufficient. Each available stage contributes independently; each missing stage contributes zero ranking points (neutral, not an actual school index of 100). Even if neither score is available, school evidence alone never excludes or downgrades a home. If neither academic stage is available, display actual mapped ICSEA values (national benchmark 1000) as a separately labelled background fallback. Do not convert these to academic points or impute missing values. Suburb proxies remain informational. A high score cannot cancel a hold. The index is 50 × (reading / NSW reading + numeracy / NSW numeracy). Each year and grade is matched separately.</p>
 <p>Site ranking evaluates all 21 core mapped checks plus 11 supplementary checks. Missing, failed or unqualified data are neutral. Mapped cautions have field-specific deductions capped at 12 in total; verified morning bus service adds up to 2. Planning controls and regional watershed context remain neutral absent actual conflict. Terrain is an optional local-gradient indicator. Generic overlay, road, crash and bus points are not counted twice. Existing independent hazard, address, legal, price and commute gates remain. Every property card shows the individual field scores.</p>
 <details><summary>All 32 site fields and data gaps</summary><p>{len(j['audit']['registry'])} tools registered. Each line counts stored status records. No point, unverified or unavailable results do not constitute checks passed. The coverage map includes property, school, environmental and transport evidence.</p><dl>"""+''.join('<dt>'+esc(k.replace('_',' '))+'</dt><dd>'+esc(' · '.join(str(n)+' '+v.lower().replace('_',' ') for v,n in sorted(z.items())))+'</dd>' for k,z in j['audit']['status'].items())+f"""</dl></details>
 <details><summary>Intake audit and previous report</summary><p>{sum(gate.values()):,} raw cards, {gate['ELIGIBLE']} admitted, {j['counts']['duplicate']} duplicates and {j['counts']['unresolved']} unresolved. {s['matched']} matched including {s['groups'].get('Under offer',0)} under offer. The unchanged suburb gate removed {gate.get('CRIME_THRESHOLD',0)} before detailed research. {s['unpriced']} had no numeric guide. A record in the intake group is outside the recommendation pool.</p>
 <p>Earlier positions refer to the original 775-home report. Its listing IDs absent from this matched review are represented by these addresses. {esc(' · '.join(missing))}</p><p>Review {j['rid']}</p></details></section>"""
 encoded=json.dumps(data,separators=(',',':'),ensure_ascii=False).replace('<',r'\u003c')
 return '<!doctype html><html lang="en-AU"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>NSW home review · '+j['run'][:10]+'</title><style>'+CSS+'</style></head><body><main><nav><a href="#explore">Search all homes ↓</a><a href="#audit">Method and exclusions</a></nav>'+''.join('<section class="sheet">'+z+'</section>' for z in pages)+about+'<script type="application/json" id="data">'+encoded+'</script>'+UI+'</main></body></html>'
def main():
 if '--after-search' in sys.argv:
  try:
   addr_scope.run()
   import address_street_recovery
   address_street_recovery.run()
   import address_scope_transport
   address_scope_transport.run()
  except Exception as e:print('Address recovery incomplete:',type(e).__name__,flush=True)
  import subprocess
  try:
   subprocess.run([str(ROOT/'.venv_spatial/bin/python'),str(ROOT/'neighbourhood_tenure.py')],timeout=180,check=True)
  except (OSError,subprocess.SubprocessError) as e:
   print('SA1 enrichment incomplete; cached results or neutral missing status retained:',type(e).__name__)
 j=extract()
 prev=read(ROOT/'home_review_baseline.json')
 result=render(j,prev)
 ev.persist(j)
 # Freeze the exact decision data before publishing, including manual refreshes.
 import recommendation_outcome_agent as outcome
 from contextlib import closing
 import sqlite3
 with closing(sqlite3.connect(outcome.DB,timeout=30)) as db:
  snapshot_receipt=outcome.capture(db)
 print('Recommendation snapshot',json.dumps(snapshot_receipt))
 folder=ROOT/'reports'; file=folder/('Family-Home-Review-'+j['run'][:10]+'-'+j['rid'][:8]+'.html')
 tmp=file.with_suffix('.html.tmp');tmp.write_text(result,encoding='utf8');tmp.replace(file)
 current=folder/'family_home_review_current.html';recent=current.with_suffix('.new');recent.write_text(result,encoding='utf8');recent.replace(current)
 print('MCP',len(j['audit']['calls']),'cache hits',j['audit']['cache_hits'],'new',j['audit']['new_cache'],'new site fields',j['audit']['site_writes'])
 print(file,hashlib.sha256(result.encode()).hexdigest());print(json.dumps(stats(j,prev)))
if __name__=='__main__':main()
