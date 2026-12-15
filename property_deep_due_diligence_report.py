#!/usr/bin/env python3
"""Eight-house research report, using the existing evidenced NSW buyer pipeline.

Integrates only observed records and source-attributed published statistics:
  - owner current search policy and canonical recommendation receipt
  - individual listing observations and NSW Spatial Services point/cadastre
  - NSW VG-derived completed transactions (3rd-party mirror, PRIVATE use)
  - suburb 3/4-bed house median and unofficial BOCSAR/ABS suburb rates
  - NSW DoE school catchment polygon, BOCSAR hotspot polygon, transport,
    NSW planning mapped point hazards and local parks.
Fails closed if the ranked feed changed since the canonical refresh.
The report is not an agent inspection, a licensed valuation or legal approval.
"""
from __future__ import annotations
import csv,datetime,hashlib,html,json,pathlib,re,sqlite3,statistics
from collections import Counter
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';REPORT=ROOT/'reports'
TZ=ZoneInfo('Australia/Sydney')
def load(p):return json.loads((ROOT/p).read_text())
def sha(p):return hashlib.sha256((ROOT/p).read_bytes()).hexdigest()
def money(v):
 if not isinstance(v,(int,float)):return 'Not verified'
 return '$'+format(round(v),',')
def norm(s):return re.sub(r'[^a-z0-9]','',str(s).lower())
def fn(x):return html.escape(str(x),quote=True)
def hlink(url,label):
 if not str(url).startswith('https://'):return fn(label)
 return '<a href="'+fn(url)+'" target="_blank" rel="noopener noreferrer">'+fn(label)+'</a>'
now=datetime.datetime.now(TZ)
policy=load('data/owner_search_policy_current.json')
rank=load('data/value_rank_current.json')
receipt=load('data/recommendation_refresh_receipt.json')
if sha('data/property_first_candidates.json')!=receipt['feed_sha256'] or sha('reports/buyer_summary.csv')!=receipt['dashboard_sha256']:
 raise RuntimeError('FAIL_CLOSED: source feed or dashboard mutated without canonical recommendation rebuild')
if policy['max_purchase_price_aud']!=1000000 or policy['max_commute_minutes_each_way']!=90:
 raise RuntimeError('FAIL_CLOSED: owner price/travel policy not current')
if rank['status']!='PROVISIONAL_INSPECTION_QUEUE' or len(rank['groups']['House'])!=8:
 raise RuntimeError('FAIL_CLOSED: expected eight currently screened house records')
if str(receipt['checked_on'])[:10]!=now.date().isoformat():raise RuntimeError('Stale canonical refresh receipt, do not use as fresh')
links={norm(x['address']):x for x in load('data/property_first_candidates.json')['rows']}
enrich={norm(x['address']):x for x in load('data/candidate_enrichment_current.json')['rows']}
off={norm(x['address']):x for x in load('data/nsw_official_parcels_current.json')['properties']}
external=load('data/owner_eight_homes_market_crime_external_20261122.json')
market={(x['suburb'].lower(),x['bedrooms']):x for x in external['market']}
crime={x['suburb'].lower():x for x in external['crime']}
old_sale={norm(x['address']):x for x in external['older_subject_sale_profile']}
avms={norm(x['address']):x for x in external['model_estimates']}
con=sqlite3.connect(D/'valuer_general/subject_suburbs_sales.sqlite');con.row_factory=sqlite3.Row
all_sales={s:[dict(r) for r in con.execute('select * from sales where lower(suburb)=?',[s.lower()])] for s in {'Woodcroft','Whalan','Jordan Springs','Leumeah','Glenmore Park'}}
def exact_match(row, sales):
 a=row['address'].split(', ')[0]
 m=re.match(r'^(\d+[A-Za-z]?)\s+(.+)$',a)
 if not m:return []
 number,street=m.groups()
 ab={'circuit':'cct','court':'ct','street':'st','road':'rd','avenue':'ave','drive':'dr','place':'pl'}
 def street_norm(q):
  s=' '.join(str(q).lower().split())
  for full,short in ab.items():s=re.sub(r'\b'+full+r'\b',short,s)
  return norm(s)
 return sorted([x for x in sales if norm(x['house_number'])==norm(number) and street_norm(x['street'])==street_norm(street)
                and x['is_ordinary_sale']==1],key=lambda x:x['settlement_date'] or '',reverse=True)
def verified_vg_comps(sales,subject_area,address,bedroom_median,how_many=4):
 after='2025-01-01'
 rows=[x for x in sales if x['settlement_date']>=after and x['is_ordinary_sale']==1 and
        x['strata_plan_marker']==0 and x['nature_code']=='R' and (x['area_m2'] or 0)>=80 and
        max(500000,0.7*bedroom_median)<=x['price']<=3000000 and
        norm(x['property_address'])!=norm(address)]
 if subject_area:
  rows=[x for x in rows if .55*subject_area<=x['area_m2']<=1.8*subject_area]
  rows.sort(key=lambda x:(abs(x['area_m2']-subject_area)/subject_area,
                          (now.date()-datetime.date.fromisoformat(x['settlement_date'])).days/900))
 else:
  rows.sort(key=lambda x:x['settlement_date'],reverse=True)
 return [{'address':x['property_address'],'price':x['price'],'settlement_date':x['settlement_date'],
          'contract_date':x['contract_date'],'area_m2':round(x['area_m2'],1),
          'legal':x['legal'],'source':'Mirror of NSW Valuer General PSI completed transaction (not NSW direct original)',
          'match_basis':'Same suburb, similar land area, but bedrooms/bathrooms and distance NOT VERIFIED' if subject_area else 'Recent same suburb, bed/bath and distance NOT VERIFIED'}
         for x in rows[:how_many]]
notes={
'16 Dianella Circuit':['Advertised House but 60/DP270508 may involve community/estate scheme; obtain Torrens/community title, restrictions and any estate levy. Do not presume zero strata or full independent land.','Original 2022 sale $736,000; advertised guide is $890k-$940k, but that is not a repeat-sale valuation or realised growth.','Mapped motor-vehicle-theft high-density contour appears among overlapping 2026 Q2 crime map layers; identify local street/police context.'],
'109 Samarai Road':['High suburb incident rate relative to other shortlisted suburbs, including a domestic-assault hotspot contour: inspect street conditions and school/community preferences. This is not a claim that this address is unsafe.','An archived 2014 sale advert called this a 3-bedroom, ONE-bathroom house; present listing says 3/2. Confirm whether second bathroom is council-approved and appropriate for everyday use.','891m² marketed land, potential extensions/granny flat and detached structures require council approval, boundaries, easements and planning review.'],
'63 Private Circuit':['At $999k, $1,000 remains before the price ceiling; allow for stamp duty and acquisition costs outside the purchase budget.','Last VG-derived completed sale $760k in 2021; historical 2018 $665k per Domain. No direct property-specific 2026 valuation verified.','Jordan Springs local development and any Jordan Springs East constraints need lot-specific planning/engineering checks; no generalisation from postcode.'],
'15 Private Circuit':['Four bedrooms with double garage; $999k guide leaves very little room under cap. Title restrictions and community/estate fees unknown.','A Domain Insight model of $0.90m-$1.18m midpoint $1.04m exists but its crawled source is old; NOT a current valuation.','Jordan Springs public school mapped; planned future Jordan Springs high school starts staged year groups in 2027, catchment/eligibility must be checked independently.'],
'49 Cropton Street':['Three bedrooms plus lounge; upper guide $999,950 leaves only $50 below the cap.','330m² advertised area is smaller than overall suburb non-strata land median: do not treat house median as property AVM.','No verified exact previous settled transaction in locally sampled VG sales; price history from portals not substitutes for title search.'],
'10 Portsmouth Circuit':['Past 2023 completed sale $840,000, latest marketed guide $949k-$989k; different dates and market movement, NOT a proven bargain.','A source described a higher individual guide than an indexed search; get written current price guide and agent status before an offer.','Small 300m² land vs broad Jordan Springs sample; check construction quality and original strata/estate controls.'],
'11B Hughes Street':['Property number has B suffix, possible attached/duplex design; verify actual registered independent title, party walls, easements and all estate charges.','Four-bedroom asking guide $880k-$950k below suburb 4-bedroom median, but title and land differences may fully explain it.','Leumeah has a higher derived suburb recorded-incident rate than Woodcroft, Glenmore Park and Jordan Springs; compare street and school setting.'],
'17 Jirramba Court':['Published guide tops out at $1m; auction/offer conditions and seller price floor not verified.','A historical 2001 sale $268k is too old for a practical valuation; compare recent 3/2 sales and physically inspect condition.','86-minute morning planned public transport journey is only 4 minutes under the cap; actual workplace/traffic or school run could exceed 90.']
}
homes=[]
for source_row in rank['groups']['House']:
 address=source_row['address'];k=norm(address);p=links.get(k,{});e=enrich.get(k,{});g=off.get(k,{})
 if not p or not e:raise RuntimeError('FAIL_CLOSED: Missing property feed or enrichment for '+address)
 suburb=p['suburb'];beds=int(p.get('beds') or 0);seg=market.get((suburb.lower(),beds));cr=crime.get(suburb.lower())
 if not seg or not cr:raise RuntimeError('FAIL_CLOSED: Missing market or suburb incident rate for '+address)
 st=all_sales[suburb];ex=exact_match(source_row,st)
 best=ex[0] if ex else None
 fallback=old_sale.get(k)
 if best:
  previous={'price':best['price'],'date':best['settlement_date'],'date_kind':'Completed settlement registered in VG-derived PSI mirror',
            'legal':best['legal'],'area_m2':best['area_m2'],
            'source':'https://www.nsw.gov.au/housing-and-construction/land-values-nsw/how-to-find-property-sales-information',
            'confidence':'EXACT_NUMBER_AND_NORMALIZED_STREET_RECORDED__REGISTERED_TITLE_STILL_NOT_VIEWED',
            'earlier_advertisement':fallback if fallback and str(fallback['sold_date'])<str(best['settlement_date'])[:4] else None}
 elif fallback:
  previous={'price':fallback['sold_price'],'date':fallback['sold_date'],
            'date_kind':'Older publicly advertised/historical sold information, not matched VG mirror',
            'source':fallback['source'],'confidence':'PUBLIC_ARCHIVED_PROPERTY_HISTORY_NOT_IN_LOCAL_VG_YEAR_SCOPE',
            'historical_layout':fallback.get('advertised_layout_at_sale')}
 else:
  previous={'price':None,'date':None,'date_kind':'No exact matching registered/advertised previous sale verified from indexed sources',
            'source':None,'confidence':'UNKNOWN_NOT_ASSUMED_NEVER_SOLD'}
 parcel=(g.get('cadastre_parcels') or [{}])[0] if g else {}
 ar=parcel.get('planlotarea')
 guide_low=float(p['guide_low']);guide_high=float(p['guide_high'])
 leg={key:val.get('status','UNKNOWN') for key,val in (e.get('hazard_rail') or {}).items() if key in ('flood','bushfire')}
 hz=e.get('hazard_rail') or {}
 hot=e.get('crime_hotspots') or {}
 mapped=[{'category':name.replace('_2026_Q2',''),'densities':v['mapped_density']} for name,v in hot.items() if v.get('mapped_density')]
 transit=e.get('transport') or {}
 minutes={tag:min((v['planned_minutes'] for v in transit.get(tag,[]) if isinstance(v.get('planned_minutes'),(int,float))),default=None) for tag in ('am','pm')}
 if minutes['am'] is None or minutes['pm'] is None or max(minutes.values())>90:
  raise RuntimeError('FAIL_CLOSED: incomplete / >90 min official planned journey for '+address)
 school=e.get('school_catchments') or {}
 schools={tag:[{'name':v['school'],'code':v['school_code'],'type':v['type'],
               'grades':v.get('grades',{})} for v in school.get(tag,[])]
          for tag in ('primary','secondary','future')}
 pois=[{'name':x['name'],'type':x['type'],'straight_m':x['straight_line_m']} for x in
        (e.get('poi') or {}).get('within_1500m',[]) if x.get('type')=='Park' and x.get('name') not in ('(unnamed)','')]
 land=round(float(ar),1) if isinstance(ar,(int,float)) else float(p['land_m2']) if p.get('land_m2') else 401.0 if '17 Jirramba' in address else None
 valid=[v for v in st if v['settlement_date']>='2025-11-01' and v['settlement_date']<='2026-10-31'
        and v['is_ordinary_sale']==1 and v['strata_plan_marker']==0 and v['nature_code']=='R'
        and (v['area_m2'] or 0)>=80 and 500000<=v['price']<=3000000]
 vg_median=statistics.median(v['price'] for v in valid) if valid else None
 record={
 'address':address,'suburb':suburb,'type':'Advertised house; title type not proven',
 'asking_low_aud':int(guide_low),'asking_high_aud':int(guide_high),'layout':source_row['beds_baths_parking'],
 'listing_url':p.get('listing_url') or p.get('research_link'),'land_area_m2':land,
 'land_area_evidence':'Government mapped cadastral parcel area (not verified ownership boundary)' if ar else 'Advertised area; not verified legal title area',
 'official_address_point':{'status':g.get('verification','NOT_EXACT_MATCHED'),'lotidstring':parcel.get('lotidstring'),
                           'coordinate_source':e.get('coordinate_source'),'map_point':{'lat':e['lat'],'lon':e['lon']}},
 'previous_sold':previous,'suburb_market':seg,'suburb_crime':cr,
 'crime_hotspot_layers':mapped,'crime_hotspot_period':'BOCSAR published spatial contours 2026 Q2; not incident count at home',
 'flood_point':hz.get('flood'),'bushfire_point':hz.get('bushfire'),
 'public_school_mapped':schools,
 'park_nearby':pois[:4],
 'nearest_station':hz.get('rail',{}).get('station'),'station_walk_minutes':hz.get('rail',{}).get('walk_minutes'),
 'planned_public_transport_minutes':minutes,'transport_date':transit.get('journey_date'),
 'fees':{'strata_quarterly':p.get('strata_levy_quarterly'),'council_quarterly':p.get('council_rates_quarterly'),'water_quarterly':p.get('water_rates_quarterly')},
 'indicative_property_model':avms.get(k),'recent_vg_suburb_nonSP_median_aud':vg_median,
 'recent_vg_suburb_nonSP_sample':len(valid),
 'completed_sale_comparables_land_only':verified_vg_comps(st,land,address,seg['bedroom_median']),
 'suburb_3_4bed_asking_difference_mid_pct':round((((guide_low+guide_high)/2)-seg['bedroom_median'])/seg['bedroom_median']*100,1),
 'flags':next((v for key,v in notes.items() if key in address),[]),
 'legal_purchase_status':'NOT CLEARED: missing current council s10.7/full site flood/overland flow, title/easements/levies, actual building/pest, insurance, school enrolment, peak road commute and seller reserve',
 'source_caution':'Local VG records are a public independently republished mirror, not a direct signed Land Registry title; public market figures are medians, not an AVM; crime rates are independently derived BOCSAR/ABS 2021, not address risk.',
 }
 homes.append(record)
out={'generated_at':now.isoformat(),'owner_policy':policy,'sources':external['official_sources'],
 'evidence_provenance':{'canonical_refresh':receipt['checked_on'],
 'canonical_receipt_sha256':sha('data/recommendation_refresh_receipt.json'),
 'canonical_property_feed_sha256':sha('data/property_first_candidates.json'),
 'canonical_dashboard_sha256':sha('reports/buyer_summary.csv'),
 'local_valuergeneral_data':'2026-11-16 independent mirror 6-year PSI sales; completed contracts and settlement timestamps; not registry official download',
 'school_and_hotspot_layers':'NSW government education catchments and BOCSAR crime density spatial archives retrieved 2026-11-18',
 'nsw_flood_and_bushfire':'NSW planning mapped address point 2026-11-17 to 2026-11-22; NO HIT NOT CLEARANCE',
 'external_market_rates':'REA Nov25-Oct26 (Leumeah Oct25-Sep26), safesuburbs and aucrimetracker crime derived Jul25-Jun26'},
 'property_count':len(homes),'homes':homes,'limits':['No official individual title search or section 10.7 site-specific certificate',
 'No school quality/NAPLAN score verified for matched catchments; no promise of enrolment',
 'No trustworthy full-property independent AVM for most homes; suburb medians and previous prices are NOT subject value estimates',
 'Crime rates based on police-recorded incidents/population and do not measure an address probability or quality of people',
 'No on-site building inspection, insurance quote or signed current seller guide',
 'Journeys are proposed TfNSW central Parramatta public transit only; no car traffic or actual office door-time']}
D.joinpath('eight_house_full_due_diligence_20261122.json').write_text(json.dumps(out,indent=2)+'\n')
print('STRUCTURED_EIGHT_HOUSE_DOSSIERS',len(homes),'WITH_SCHOOL_CRIME_SALE_MEDIAN_HAZARD_TRANSPORT',flush=True)
for h in homes:
 v=h['previous_sold'];print('DETAIL',h['address'],'PREVIOUS',v['price'],v['date'],'CRIME',h['suburb_crime']['incident_rate_per_100k'],
 'HOUSE_MED',h['suburb_market']['bedroom_median'],'COMPS',len(h['completed_sale_comparables_land_only']),
 'SCHOOLS',','.join(q['name'] for q in h['public_school_mapped']['primary']),flush=True)
con.close()
