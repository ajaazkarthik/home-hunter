#!/usr/bin/env python3
"""Evidence-labelled, deterministic REA master inventory and second-pass family property screen.

Dated REA on-site captures are immutable inputs. No REA requests, no personal portal
changes, no implicit agent approval or owner-policy compatibility mutation.
Existing owner-guided NSW pipeline sources provide dated, exact-address enrichment only.
"""
from __future__ import annotations
import collections, datetime, hashlib, json, pathlib, re, csv, html, math
from decimal import Decimal
from zoneinfo import ZoneInfo

ROOT=pathlib.Path(__file__).resolve().parent
D=ROOT/'data'; R=ROOT/'reports'; R.mkdir(parents=True,exist_ok=True)
DATE='20261124'; NOW=datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(timespec='seconds')
POLICY=json.loads((D/'rea_master_owner_policy_20261124.json').read_text())['type_policies']  # Historical Nov24 replay only
POLICY_NOTES={
 'source':'24 Nov 2026 direct owner instructions from this project conversation',
 'scope':'Newest REA snapshot as master, second pass using current evidence and existing NSW buyer framework; replaces dated general $1M/90min display policy for this REA project, not historical pipeline code.',
 'commute':'TfNSW weekday planned public transport to central Parramatta in two directions, route for exact building point only; NOT drive-time, office-door, child dropoff or actual peak verification',
 'construction':'Hard 1996+ building-year criterion for house; townhouse/apartment year also flagged as unknown but no automatic rejection until clarified (30-year statement specifically applied to houses).',
 'title':'A listing marketed as House is NOT evidence of detached Torrens freehold; ownership, title, strata/community, fees and approvals pending until legally verified.',
 'attached_decline':'Owner would prefer ~10% 12-month decline in comparable attached property type, but only type-specific published series with >=10 sales considered; no unsupported depreciation claims.',
 'assumptions':'Uses existing 3 bed, 2 bath, 1 parking minimum and house-first preference; floor risk, school, crime, cash outgoings and condition must be independently investigated.',
 'non_goals':'No REA saved-property/favourite mutation; no recurring task; no unverified "approved for purchase" status.'}

RAW_FILES=[D/'rea_house_950k_three_regions_raw_20261124.json',D/'rea_townhouses_850k_apartments_800k_ALL_20261124.json']
SOURCES=[*RAW_FILES,D/'rea_saved_properties_20261124.json',D/'rea_townhouse_apartment_commute_samples_20261124.json',D/'oneoff_house_search_950k_90min_20261124.json',D/'oneoff_950k_commutes_20261124.json',D/'eight_house_full_due_diligence_20261122.json',D/'tfnsw_commute_evidence.json',D/'on_demand_listing_commute_20261122.json',D/'market_decline_review_20261119.json',D/'property_first_candidates.json',D/'candidate_enrichment_current.json',D/'hazard_rail_current.json',D/'oneoff_950k_hazards_20261124.json',D/'houses_90min_hazard_20261122.json',D/'nsw_official_parcels_current.json',D/'rea_saved_search_alerts_latest.json',D/'pipeline_run_current.json']

def load(p):return json.loads(p.read_text()) if p.exists() else {}
def normaddr(x):
 x=str(x or '').lower().replace('&',' and ').replace('–','-').replace('’',"'")
 x=re.sub(r'\s+nsw\s+\d{4}\s*$','',x)
 x=re.sub(r'\s+nsw\s*$','',x)
 x=re.sub(r'[^a-z0-9/]','',x)
 return x

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None

from listing_facts import price_parse

# Values taken from old sources only after exact building/address identity. Some source rows have missing postcodes.
def evidence_index(rows,address_key='address'):
 index=collections.defaultdict(list)
 for row in rows:
  a=row.get(address_key)
  if a:index[normaddr(a)].append(row)
 return index

def first_idx(index,address):
 return (index.get(normaddr(address)) or [None])[0]

raw_house=load(RAW_FILES[0]);raw_attached=load(RAW_FILES[1]); saved=load(D/'rea_saved_properties_20261124.json')
assert len(raw_house['properties'])==1315 and len(raw_attached['properties'])==1652
saved_id={str(x['property_id']) for x in saved.get('properties',[]) if x.get('property_id')}
saved_addr={normaddr(x['address']) for x in saved.get('properties',[])}
all_input=[]
for row in raw_house['properties']:all_input.append(('house',row))
for row in raw_attached['properties']:all_input.append((row['property_category'],row))
assert len(all_input)==2967
ids=[str(r['property_id']) for _,r in all_input]
assert len(ids)==len(set(ids)),'Duplicate REA listing ID unexpectedly found across category exports'

oneoff=load(D/'oneoff_house_search_950k_90min_20261124.json');oidx=evidence_index(oneoff.get('candidates',[]))
eight=load(D/'eight_house_full_due_diligence_20261122.json');eidx=evidence_index(eight.get('homes',[]))
old=load(D/'property_first_candidates.json');oldidx=evidence_index(old.get('rows',[]))
enrich=load(D/'candidate_enrichment_current.json');nidx=evidence_index(enrich.get('rows',[]))
official=load(D/'nsw_official_parcels_current.json');ofidx=evidence_index(official.get('properties',[]))
market=load(D/'market_decline_review_20261119.json')
market_index=collections.defaultdict(list)
for item in market.get('rows',[]):market_index[str(item.get('suburb','')).casefold()].append(item)

# Transport files may hold repeated versions of the same address; select newest evidence if actual matched point.
commutes=collections.defaultdict(list)
for row in load(D/'rea_townhouse_apartment_commute_samples_20261124.json').get('samples',[]):
 if row.get('sample_property_id') and row.get('status','').startswith('SAMPLE_PLANNED_TRANSIT_'):
  k='id:'+str(row['sample_property_id']);commutes[k].append({'source':'TfNSW Nov25/NSW exact address point','date':'2026-11-25','am':row.get('am_planned_min'),'pm':row.get('pm_planned_min'),'lat':row.get('lat'),'lon':row.get('lon'),'scope':'EXACT LISTING SAMPLE at mapped building point'})
for row in load(D/'oneoff_950k_commutes_20261124.json').get('rows',[]):
 a=row.get('address')
 if a:commutes['addr:'+normaddr(a)].append({'source':'TfNSW one-off house Nov25 / exact NSW address point','date':'2026-11-25','am':row.get('am_best_planned_minutes'),'pm':row.get('pm_best_planned_minutes'),'lat':row.get('lat'),'lon':row.get('lon'),'scope':'MATCHED BUILDING ADDRESS'})
for row in eight.get('homes',[]):
 t=row.get('planned_public_transport_minutes') or {};a=row.get('address')
 if a and t:commutes['addr:'+normaddr(a)].append({'source':'Eight-house TfNSW planned Nov23','date':row.get('transport_date'),'am':t.get('am'),'pm':t.get('pm'),'lat':(row.get('official_address_point') or {}).get('map_point',{}).get('lat'),'lon':(row.get('official_address_point') or {}).get('map_point',{}).get('lon'),'scope':'MATCHED BUILDING ADDRESS'})
tfnsw_doc=load(D/'tfnsw_commute_evidence.json')
for row in tfnsw_doc.get('results',[]):
 am=[v.get('planned_minutes') for v in row.get('am',[]) if isinstance(v.get('planned_minutes'),(int,float))];pm=[v.get('planned_minutes') for v in row.get('pm',[]) if isinstance(v.get('planned_minutes'),(int,float))]
 if row.get('address'):commutes['addr:'+normaddr(row['address'])].append({'source':'TfNSW prior property framework plan Nov18','date':str(tfnsw_doc.get('journey_date') or tfnsw_doc.get('checked_on') or '2026-11-18')[:10],'am':min(am,default=None),'pm':min(pm,default=None),'lat':None,'lon':None,'scope':'MATCHED BUILDING ADDRESS'})
for row in load(D/'on_demand_listing_commute_20261122.json').get('rows',[]):
 if row.get('address'):
  commutes['addr:'+normaddr(row['address'])].append({'source':'On-demand TfNSW / 22 Nov','date':'2026-11-22','am':row.get('am_minutes') or row.get('am_best_planned_minutes'),'pm':row.get('pm_minutes') or row.get('pm_best_planned_minutes'),'lat':row.get('lat'),'lon':row.get('lon'),'scope':'SOURCE ADDRESS MATCH; verify precise point'})

hazard_sources=[D/'oneoff_950k_hazards_20261124.json',D/'houses_90min_hazard_20261122.json',D/'hazard_rail_current.json']
hazard_by_address=collections.defaultdict(list)
for fp in hazard_sources:
 for row in load(fp).get('rows',[]):
  if row.get('address'):hazard_by_address[normaddr(row['address'])].append((fp.name,row))
for row in eight.get('homes',[]):
 if row.get('address'):hazard_by_address[normaddr(row['address'])].append(('eight_house_full_due_diligence_20261122.json',{'flood':row.get('flood_point'),'bushfire':row.get('bushfire_point')}))

# Determine source-appropriate suburb-specific home trend (not individual property depreciation).
def market_evidence(suburb,category):
 rows=market_index.get(str(suburb or '').casefold(),[])
 wanted='units' if category=='apartment' else 'townhouse'
 valid=[]
 for m in rows:
  segment=str(m.get('segment','')).lower()
  if category=='house' and 'house' not in segment:continue
  if category=='townhouse' and not any(x in segment for x in ('town','villa','duplex')):continue
  if category=='apartment' and 'unit' not in segment and 'apartment' not in segment:continue
  valid.append(m)
 if not valid:return {'status':'NO_TYPE_SPECIFIC_EVIDENCE','annual_change_pct':None,'sale_sample':None,'period':None,'source':None}
 row=sorted(valid,key=lambda x:int(x.get('sales') or 0),reverse=True)[0]
 pct=row.get('annual_change_pct');n=row.get('sales')
 status='STATISTICALLY_THIN_TYPE_SPECIFIC_SAMPLE' if n is None or int(n)<10 else ('TYPE_SPECIFIC_DECLINE_AT_LEAST_10_PCT' if pct is not None and pct<=-10 else 'TYPE_SPECIFIC_TREND_NOT_DOWN_10_PCT')
 return {'status':status,'annual_change_pct':pct,'sale_sample':n,'segment':row.get('segment'),'period':row.get('period'),'source':row.get('source')}

def get_commute(category,property_id,address,cap):
 opts=commutes.get('id:'+str(property_id),[])+commutes.get('addr:'+normaddr(address),[])
 # Latest usable exact-address result first; never inherit sampled time from same suburb or station centroid.
 valid=[x for x in opts if isinstance(x.get('am'),(float,int)) and isinstance(x.get('pm'),(float,int)) and x['am']>0 and x['pm']>0]
 if not valid:return {'status':'NOT_CHECKED_FOR_THIS_EXACT_PROPERTY','am_minutes':None,'pm_minutes':None,'source':None,'date':None,'lat':None,'lon':None,'scope':'No per-property transport evidence; suburb exemplar is NOT transferable'}
 latest=sorted(valid,key=lambda x:(x['date'] or ''),reverse=True)[0];status='WITHIN_PLANNED_'+str(cap) if max(latest['am'],latest['pm'])<=cap else 'OVER_PLANNED_'+str(cap)
 return {'status':status,'am_minutes':latest['am'],'pm_minutes':latest['pm'],'source':latest['source'],'date':latest['date'],'lat':latest['lat'],'lon':latest['lon'],'scope':latest['scope']+'; not actual door-to-door work or driving'}

RED_CONDITION=re.compile(r'\b(?:knock\s*down|demoli(?:sh|tion)|tear\s*down|uninhabitable|major\s+renovation|full\s+renovation|fire[- ]damaged|renovator.s\s+delight|builder.s\s+project|land\s+value\s+only|house\s*and\s*land\s*package|off[- ]the[- ]plan|to\s+be\s+built|vacant\s+land)\b',re.I)
PRICE_OPEN_END=re.compile(r'\b(?:from\s+\$|offers?\s+(?:above|over)|starting\s+from|contact\s+agent)\b',re.I)

def type_evidence(record,category):
 label=str(record.get('property_type_on_card') or '').casefold()
 if category=='house':
  if label=='house':return 'REA_MARKETED_AS_HOUSE_TITLE_UNVERIFIED'
  if any(w in label for w in ('duplex','semi','town','villa','apartment','unit')):return 'NOT_DETACHED_IN_CARD_LABEL'
  return 'HOUSE_CARD_TYPE_NOT_CLEAR'
 if category=='townhouse':return 'REA_MARKETED_AS_TOWNHOUSE_TITLE_UNVERIFIED' if 'townhouse' in label else 'CATEGORY_MISMATCH_CHECK_TITLE'
 return 'REA_MARKETED_AS_UNIT_APARTMENT_STRATA_UNVERIFIED' if any(w in label for w in ('unit','apartment')) else 'CATEGORY_MISMATCH_CHECK_TITLE'

records=[]
for category,raw in all_input:
 pol=POLICY[category];number=str(raw['property_id']);address=raw['address'];a=normaddr(address); p=price_parse(raw.get('price_text'))
 b,ba,c=(raw.get('bedrooms'),raw.get('bathrooms'),raw.get('car_spaces'))
 layout='ADVERTISED_3_2_1_PLUS' if all(isinstance(x,int) and x>=m for x,m in zip((b,ba,c),pol['min_layout'])) else 'ADVERTISED_BELOW_3_2_1' if all(isinstance(x,int) for x in (b,ba,c)) else 'LAYOUT_UNKNOWN'
 status='UNDER_OFFER_OR_CONTRACT' if any(re.search(r'under\s+(?:offer|contract)|sold|withdrawn|off\s*market',str(x),re.I) for x in (raw.get('status_text') or [])) else 'STATUS_NOT_AGENT_CONFIRMED'
 typ=type_evidence(raw,category);full=raw.get('full_card_text') or ''
 condition='MAJOR_WORK_OR_UNBUILT_KEYWORD_REVIEW' if RED_CONDITION.search(full) else 'CONDITION_UNVERIFIED_NO_RED_KEYWORD_IN_CARD'
 commute=get_commute(category,number,address,pol['journey_minutes_each_way'])
 o=first_idx(oidx,address);ee=first_idx(eidx,address);history=first_idx(oldidx,address);en=first_idx(nidx,address);gov=first_idx(ofidx,address)
 year=o.get('year') if o else None
 year_source=o.get('age_basis') if year else None
 if not year and ee:
  # Older house dossier does not establish build year unless explicit.
  if ee.get('year_built'):year=int(ee['year_built']);year_source='Eight-house dossier explicitly reported building year'
 age='PUBLISHED_1996_OR_LATER_NOT_LEGAL_PROOF' if isinstance(year,int) and year>=1996 else 'PUBLISHED_PRE_1996_OUTSIDE_HOUSE_LIMIT' if isinstance(year,int) and year<1996 else 'CONSTRUCTION_YEAR_UNKNOWN'
 age_screen='HARD_AGE_LIMIT_APPLICABLE' if category=='house' else 'AGE_PREFERENCE_NOT_APPLIED_AS_HARD_REJECT'
 hazard_options=hazard_by_address.get(a,[])
 risk=None
 if hazard_options:
  source,hrow=hazard_options[0];f=hrow.get('flood') or {};fire=hrow.get('bushfire') or {}
  risk={'source':source,'flood_point_status':f.get('status'),'bushfire_point_status':fire.get('status'),'flood_point_features':f.get('features',[]),'bushfire_point_features':fire.get('features',[]),'point_only_not_legal_clearance':True}
  if re.search(r'MAPPED AT ADDRESS POINT',str(f.get('status'))+' '+str(fire.get('status')),re.I):risk['escalation']='MAPPED_HAZARD_REQUIRES_COUNCIL_REVIEW'
 market_value=market_evidence(raw.get('suburb'),category)
 is_saved=(number in saved_id or a in saved_addr)
 fees=None;legal=None;crimerate=None;schools=[];previous_sale=None
 if ee:
  fees=ee.get('fees');legal=(ee.get('official_address_point') or {}).get('lotidstring');crimerate=(ee.get('suburb_crime') or {}).get('incident_rate_per_100k');schools=(ee.get('public_school_mapped') or {}).get('primary',[]);previous_sale=ee.get('previous_sold')
 if history and not fees:fees={'strata_quarterly':history.get('strata_levy_quarterly')} if history.get('strata_levy_quarterly') else None
 if not schools and en:schools=[{'name':z.get('school') or z.get('name')} for z in ((en.get('school_catchments') or {}).get('primary') or [])]
 # Hard source evidence screen. These are NOT legal rejections or offer approvals.
 blockers=[];result='PENDING_DEEP_DUE_DILIGENCE'
 if layout=='ADVERTISED_BELOW_3_2_1':blockers.append('Layout advertised below required 3 bed / 2 bath / 1 parking')
 if layout=='LAYOUT_UNKNOWN':blockers.append('Bed/bath/parking not fully disclosed')
 if p['upper_aud'] is None:blockers.append('No parseable advertised price upper bound')
 elif p['upper_aud']>pol['cap']:blockers.append('Advertised guide upper bound exceeds category hard cap')
 if p['auction_guide']:blockers.append('Auction guide is non-binding; agent reserve/executable price unverified')
 if p['open_ended']:blockers.append('Price is open-ended/starting guide; upper budget not established')
 if p['investment_only']:blockers.append('Investment/tenanted restrictions; vacant possession unknown')
 if status=='UNDER_OFFER_OR_CONTRACT':blockers.append('Listing advertised under offer/contract/sold')
 if typ in ('NOT_DETACHED_IN_CARD_LABEL','CATEGORY_MISMATCH_CHECK_TITLE'):blockers.append('Dwelling type does not match requested category')
 if condition=='MAJOR_WORK_OR_UNBUILT_KEYWORD_REVIEW':blockers.append('Card mentions significant renovation/knockdown/unbuilt; inspect full listing')
 if category=='house' and age=='PUBLISHED_PRE_1996_OUTSIDE_HOUSE_LIMIT':blockers.append('Reported house built before 1996')
 if commute['status'].startswith('OVER_PLANNED_'):blockers.append('Official planned public transport exceeds category time cap for matched property')
 if risk and risk.get('escalation'):blockers.append('NSW planning mapped point hazard; request written council mapping/certificate')
 if category=='house' and typ=='HOUSE_CARD_TYPE_NOT_CLEAR':blockers.append('Detached house type not clear')
 # Preserve previously documented listing and legal-identity conflicts instead of losing them in broad REA card data.
 historic=[]
 if o:
  historic.append({'source':'oneoff_house_search_950k_90min_20261124','status':o.get('status'),'detail':o.get('status_detail')})
  oldstatus=str(o.get('status') or '')
  if ('TITLE_REVIEW' in oldstatus or 'FLOOD_REVIEW' in oldstatus or 'SECOND_BATHROOM' in oldstatus or 'BATHROOM_BUSHFIRE' in oldstatus or 'HOLD_BUILD_YEAR_PRICE' in oldstatus or 'HOLD_PRICE_YEAR' in oldstatus):
   blockers.append('Known property-specific title, flood, legal bathroom or bushfire issue from Nov24 source')
 if history:
  histstatus=str(history.get('status') or '')
  risk_notes=str(history.get('risk_notes') or '')
  historic.append({'source':'property_first_candidates (dated NSW framework)','status':histstatus,'detail':risk_notes[:1400]})
  explicit_flags=[]
  if re.search(r'CONFLICTING_ASKING|AUCTION_TERMS_CONFLICT',histstatus,re.I) or re.search(r'SERIOUS PRICE GUIDE CONFLICT|agent guide.*vs.*[\$0-9]|auction terms conflict',risk_notes,re.I):
   explicit_flags.append('Existing framework recorded conflicting price/auction terms; seller written guide required')
  if re.search(r'AGENT/DIRECT LISTING CROSSCHECK[^.;]*duplex|agent description explicitly (?:says|describes)[^.;]*duplex',risk_notes,re.I):
   explicit_flags.append('Selling agent description identifies duplex; cannot treat as freestanding house')
  if re.search(r'one family bathroom[^.;]*downstairs toilet|only one full bathroom|second bathroom situated in laundry|second bathroom[^.;]*laundry|direct REA listing[^.;]*3/1/1|3/1/1 direct REA listing',risk_notes,re.I):
   explicit_flags.append('Independent bathroom descriptions conflict with REA card: legal second bathroom unverified')
  if re.search(r'rental listing[^.;]*ambiguity|RENTAL listing[^.;]*status|leased September 2026|tenanted[^.;]*vacant',risk_notes,re.I):
   explicit_flags.append('Rental/tenancy or vacant-possession conflict documented in prior framework')
  if re.search(r'Bushfire vegetation buffer|vegetation buffer overlay|Domain also reports flood|mapped bushfire buffer',risk_notes,re.I):
   explicit_flags.append('Earlier planning/bushfire or flood source reported a specific conflict')
  if category=='house' and re.search(r'A-suffix may indicate duplex/subdivision',risk_notes,re.I):
   explicit_flags.append('A-suffix property requires subdivided or duplex title check')
  blockers.extend(explicit_flags)
 if ee:
  historic.append({'source':'eight_house_full_due_diligence_20261122','status':'LEGAL_PURCHASE_NOT_CLEARED','detail':'; '.join(ee.get('flags') or [])[:2000]})
  if any(re.search(r'detached|townhouse|title|community|strata|second bathroom|unapproved|external bathroom',str(f),re.I) for f in (ee.get('flags') or [])):
   blockers.append('Older independent property diligence flags title or bathroom legal uncertainty')
 if re.search(r'address\s+(?:available\s+)?on\s+request|^lot\s+|^project\s+',address,re.I):
  blockers.append('Exact street location withheld or marketing placeholder; cannot validate property or commute')
 # Interpret only source-backed disqualifications; all others remain research queue rather than real approved sale.
 hard=[x for x in blockers if any(y in x for y in ('Layout advertised below','Advertised guide upper bound exceeds','under offer/contract/sold','does not match requested','built before 1996','exceeds category time cap'))]
 if hard:result='FILTER_EXCLUDED_OR_INACTIVE'
 elif blockers:result='FILTER_HOLD_PRICE_CONDITION_OR_TITLE'
 elif layout=='LAYOUT_UNKNOWN' or p['upper_aud'] is None:result='FILTER_NEEDS_BASIC_EVIDENCE'
 else:result='RESEARCH_CANDIDATE_UNCLEARED'
 if result=='RESEARCH_CANDIDATE_UNCLEARED':
  if commute['status'].startswith('WITHIN_PLANNED_'):tier='EXACT_COMMUTE_SCREEN_PASS_UNCLEARED'
  else:tier='COMMUTE_AND_BUYER_CHECKS_PENDING'
 else:tier=result
 # Explicit followups cannot be mistakenly interpreted as completed.
 pending=['Legal bedrooms, bathrooms and parking approvals','Registered Torrens/community/strata title, easements, lot plans','Full council s10.7, flood/overland flow and bushfire / engineering check','Independent building and pest inspection for move-in condition','Actual weekday office-door and school-run commute, driving if relevant','School catchment and enrolment confirmation','Insurance quotes, council/water charges and if attached strata levies and funds','Market-relative valuation and completed sale comparables','Current agent-confirmed price/availability and vacant possession']
 if category=='house' and year is None:pending.append('Verified construction/occupation year >= 1996')
 if category!='house':pending.append('Construction age and capital works history; older building is not automatically rejected')
 score=0
 if result=='RESEARCH_CANDIDATE_UNCLEARED':score+=100
 if layout=='ADVERTISED_3_2_1_PLUS':score+=30
 if p['upper_aud'] and p['upper_aud']<=pol['cap']:score+=min(20,round((pol['cap']-p['upper_aud'])/pol['cap']*100))
 if commute['status'].startswith('WITHIN_PLANNED_'):score+=50
 if age=='PUBLISHED_1996_OR_LATER_NOT_LEGAL_PROOF':score+=10
 if is_saved:score+=8
 if market_value['status']=='TYPE_SPECIFIC_DECLINE_AT_LEAST_10_PCT':score+=6
 if risk and risk.get('escalation'):score-=80
 if len(blockers):score-=len(blockers)*15
 if category=='house' and year is None:score-=15
 if category=='house' and 'Central Coast' in str(raw.get('search_region_label') or '') and commute['am_minutes'] is None:score-=16
 if 'Exact street location withheld' in ' '.join(blockers):score-=35
 records.append({'rea_id':number,'category':category,'address':address,'suburb':raw.get('suburb'),'url':raw['url'],'agent':raw.get('first_agent_line'),
 'rea_region':raw.get('search_region_label') or raw.get('rea_regions') or raw.get('search_region'),'price':p,'cap_aud':pol['cap'],'listed_bedrooms':b,'listed_bathrooms':ba,'listed_carspaces':c,
 'listed_area':raw.get('advertised_area'),'card_dwelling_type':raw.get('property_type_on_card'),'title_screen':typ,'advertised_layout_screen':layout,'listing_status':status,'condition_screen':condition,
 'published_year_built':year,'year_source':year_source,'age_screen':age,'age_rule':age_screen,'commute_target_minutes_each_way':pol['journey_minutes_each_way'],'commute_evidence':commute,
 'hazard_evidence':risk,'market_evidence':market_value,'in_user_saved_126':is_saved,'previous_sale_source':previous_sale,'strata_or_council_fee_source':fees,
 'recorded_suburb_crime_per100k_from_existing_report':crimerate,'known_primary_catchments_from_existing_report':schools,'existing_local_property_observation':bool(history or o or ee),
 'screening_result':result,'research_tier':tier,'screening_exclusions_or_holds':blockers,'historical_property_flags':historic,'must_verify_before_offer':pending,'research_queue_score':score,'source_capture_date':'2026-11-24'})

assert len(records)==2967 and len({x['rea_id'] for x in records})==2967

# Integrity of source snapshots and record completeness.
manifest={
 'generated':NOW,'authoritative_master':'data/rea_master_inventory_current.json','source':'REA signed-in manual-filter pages captured on 24 Nov 2026; immutable local snapshots','scope':'Three type-specific REA on-site-filtered search exports, not exhaustive real-time buy market or an isochrone','total_distinct_rea_ids':2967,
 'search_categories':{'house':1315,'townhouse':182,'apartment':1470},'source_files':[{'path':str(p.relative_to(ROOT)),'exists':p.exists(),'sha256':sha(p),'bytes':p.stat().st_size if p.exists() else None} for p in SOURCES],
 'new_owner_policy':POLICY,'notes':POLICY_NOTES,
 'old_framework_policy':'data/owner_search_policy_current.json is legacy ($1m/90min) for old pipeline. DO NOT use it to classify this new REA master. For this master use data/rea_master_owner_policy_current.json.',
 'integrity':{'all_listing_ids_unique':True,'no_undocumented_search_extensions':True,'prior_REA_saved_records_preserved':len(saved.get('properties',[]))==126},
 'period':'24 Nov 2026; no schedule created'}
(D/'rea_master_inventory_current.json').write_text(json.dumps({'manifest':manifest,'records':[{'rea_id':r['rea_id'],'category':r['category'],'address':r['address'],'suburb':r['suburb'],'url':r['url'],'source_capture_date':r['source_capture_date'],'in_user_saved_126':r['in_user_saved_126']} for r in records]},indent=2,ensure_ascii=False)+'\n')
(D/f'rea_master_screening_{DATE}.json').write_text(json.dumps({'manifest':manifest,'screening_time':NOW,'records':records},indent=2,ensure_ascii=False)+'\n')
(D/'rea_master_screening_current.json').write_text(json.dumps({'manifest':manifest,'screening_time':NOW,'records':records},indent=2,ensure_ascii=False)+'\n')

# CSV for every captured property, including rejection reasons. This is not a shortlist-only file.
cols=['rea_id','category','address','suburb','url','agent','rea_region','displayed_price','guide_low','guide_high','price_status','price_open_ended','auction','cap_aud','beds','baths','cars','listed_area','card_type','title_screen','advertised_layout_screen','listing_status','condition_screen','published_year_built','age_screen','commute_am','commute_pm','commute_status','commute_source','hazard_flood_status','hazard_bushfire_status','market_status','market_pct','market_sales','saved_before','screening_result','research_tier','blockers','research_queue_score']
with (D/f'rea_master_screening_{DATE}.csv').open('w',newline='',encoding='utf8') as f:
 w=csv.DictWriter(f,fieldnames=cols);w.writeheader()
 for r in records:
  p=r['price'];j=r['commute_evidence'];h=r['hazard_evidence'] or {};m=r['market_evidence']
  w.writerow({'rea_id':r['rea_id'],'category':r['category'],'address':r['address'],'suburb':r['suburb'],'url':r['url'],'agent':r['agent'],'rea_region':r['rea_region'],
  'displayed_price':p['raw'],'guide_low':p['lower_aud'],'guide_high':p['upper_aud'],'price_status':p['status'],'price_open_ended':p['open_ended'],'auction':p['auction_guide'],'cap_aud':r['cap_aud'],'beds':r['listed_bedrooms'],'baths':r['listed_bathrooms'],'cars':r['listed_carspaces'],'listed_area':r['listed_area'],'card_type':r['card_dwelling_type'],'title_screen':r['title_screen'],'advertised_layout_screen':r['advertised_layout_screen'],'listing_status':r['listing_status'],'condition_screen':r['condition_screen'],'published_year_built':r['published_year_built'],'age_screen':r['age_screen'],'commute_am':j['am_minutes'],'commute_pm':j['pm_minutes'],'commute_status':j['status'],'commute_source':j['source'],'hazard_flood_status':h.get('flood_point_status'),'hazard_bushfire_status':h.get('bushfire_point_status'),'market_status':m.get('status'),'market_pct':m.get('annual_change_pct'),'market_sales':m.get('sale_sample'),'saved_before':r['in_user_saved_126'],'screening_result':r['screening_result'],'research_tier':r['research_tier'],'blockers':' | '.join(r['screening_exclusions_or_holds']),'research_queue_score':r['research_queue_score']})

by_cat={}
for cat,policy in POLICY.items():
 sub=[r for r in records if r['category']==cat]
 stages={
  'input_source_listings':len(sub),'advertised_layout_3_2_1_plus':sum(r['advertised_layout_screen']=='ADVERTISED_3_2_1_PLUS' for r in sub),
  'advertised_upper_budget_at_or_below_cap':sum(r['price']['upper_aud'] is not None and r['price']['upper_aud']<=policy['cap'] and not r['price']['open_ended'] for r in sub),
  'price_missing_or_unparseable':sum(r['price']['upper_aud'] is None for r in sub),
  'guide_above_category_cap':sum(r['price']['upper_aud'] is not None and r['price']['upper_aud']>policy['cap'] for r in sub),
  'auction_guide_only':sum(r['price']['auction_guide'] for r in sub),
  'under_offer_or_contract_status':sum(r['listing_status']=='UNDER_OFFER_OR_CONTRACT' for r in sub),
  'condition_red_keyword':sum(r['condition_screen']=='MAJOR_WORK_OR_UNBUILT_KEYWORD_REVIEW' for r in sub),
  'matching_card_property_type':sum(r['title_screen'].startswith('REA_MARKETED_AS_') for r in sub),
  'hard_basic_screen_can_progress':sum(r['screening_result']=='RESEARCH_CANDIDATE_UNCLEARED' for r in sub),
  'hold_for_more_price_or_condition':sum(r['screening_result']=='FILTER_HOLD_PRICE_CONDITION_OR_TITLE' for r in sub),
  'excluded_by_basic_filter_or_inactive':sum(r['screening_result']=='FILTER_EXCLUDED_OR_INACTIVE' for r in sub),
  'strict_exact_property_planned_commute_within_limit':sum(r['commute_evidence']['status'].startswith('WITHIN_PLANNED_') for r in sub),
  'strict_exact_property_planned_commute_over_limit':sum(r['commute_evidence']['status'].startswith('OVER_PLANNED_') for r in sub),
  'actual_door_to_door_peak_commute_verified':0,
  'reported_build_year_1996_or_later':sum(r['age_screen']=='PUBLISHED_1996_OR_LATER_NOT_LEGAL_PROOF' for r in sub),
  'owner_previous_126_saved_matches':sum(r['in_user_saved_126'] for r in sub),
  'legal_title_and_flood_cleared':0,'purchase_ready':0}
 assert sum(r['screening_result'].startswith('FILTER_') or r['screening_result']=='RESEARCH_CANDIDATE_UNCLEARED' for r in sub)==len(sub)
 by_cat[cat]=stages

# Queue only means investigation next, NOT purchase recommendation.
queues={cat:sorted([r for r in records if r['category']==cat and r['screening_result']=='RESEARCH_CANDIDATE_UNCLEARED'],key=lambda x:(-x['research_queue_score'], x['price']['upper_aud'] or 1e9,x['address']))[:50] for cat in POLICY}
summary={'generated':NOW,'source_records':len(records),'unique_ids':len(set(r['rea_id'] for r in records)),'categories':by_cat,
 'all_records':[{'category':cat,'source':len([r for r in records if r['category']==cat])} for cat in POLICY],
 'overall':{'advertised_3_2_1':sum(r['advertised_layout_screen']=='ADVERTISED_3_2_1_PLUS' for r in records),'basically_progressable_uncleared':sum(r['screening_result']=='RESEARCH_CANDIDATE_UNCLEARED' for r in records),'exact_commute_planned_within':sum(r['commute_evidence']['status'].startswith('WITHIN_PLANNED_') for r in records),'exact_commute_planned_over':sum(r['commute_evidence']['status'].startswith('OVER_PLANNED_') for r in records),'purchase_ready':0},
 'warning':'No item has legally verified house age/title/safety/insurance/strata and fully verified office commute. Screening is informational, not conveyancing clearance.',
 'top_evidence_queue':{cat:[{'rea_id':r['rea_id'],'address':r['address'],'url':r['url'],'guide':r['price']['raw'],'price_high':r['price']['upper_aud'],'beds':r['listed_bedrooms'],'baths':r['listed_bathrooms'],'cars':r['listed_carspaces'],'score':r['research_queue_score'],'commute':r['commute_evidence'],'reported_year':r['published_year_built'],'saved_before':r['in_user_saved_126'],'hazard':r['hazard_evidence'],'market':r['market_evidence']} for r in arr] for cat,arr in queues.items()}}
(D/'rea_master_screening_summary_current.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n')
print('SCREENED',json.dumps({'total':len(records),'category':by_cat,'overall':summary['overall'],'top3':{c:[x['address'] for x in q[:3]] for c,q in queues.items()}},indent=2),flush=True)
