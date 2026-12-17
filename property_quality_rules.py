"""Independent qualitative family-home assessment. No imports from ranking agent.
Only evidence is accepted. This is not a building inspection or valuation.
"""
import re,math
VERSION='independent-quality-v1'
HARD_WORDS=re.compile(r'\b(?:knock[- ]?down|demolition (?:site|required)|value (?:is )?in the land|land value only|uninhabitable|not (?:yet constructed|habitable|liveable)|major (?:structural )?repairs required|house (?:and|&) land(?: package)?|construction to commence|proposed dwelling|to be constructed|extensive renovations required)\b',re.I)
ROOMS=re.compile(r'\b(?:kitchen|bathroom|living (?:room|area|space)|lounge|laundry|ensuite|bedroom)\b',re.I)
def finite(x):return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def assess(e):
 """Blind qualitative judgment: raw records only. No original ranks or scores."""
 hard=[];review=[];positive=[];unknown=[];facts={}
 def test(name,status,value,ref):
  facts[name]=dict(status=status,value=value,ref=ref)
 cards=e['cards']; card=cards[0] if cards else {}; ref=card.get('url')
 prices={(c.get('price_low'),c.get('price_high')) for c in cards}
 layout=(card.get('beds'),card.get('baths'),card.get('cars'));kind=e['kind']
 lo,hi=card.get('price_low'),card.get('price_high')
 if not cards:review.append('No matching current REA card')
 if len(prices)>1:review.append('Current campaign guides conflict')
 if not e['address_point']:review.append('Exact dwelling location unresolved; retain for conditional investigation')
 if e.get('address_location',{}).get('status') in ('DEVELOPMENT_OR_STREET_NUMBER_MATCH','STREET_ONLY_MATCH'):review.append('Development/street-number location only; unit/title and full-site safety unverified')
 test('address','observed' if e['address_point'] else 'unknown',e['address_point'],e.get('address_ref'))
 if e['availability']!='Observed in REA sale search; availability not independently verified' or any(re.search(r'under (?:offer|contract)|sold|deposit taken',str(c.get('banner','')),re.I) for c in cards):hard.append('Not available in archived snapshot')
 if kind not in ('house','townhouse'):hard.append('Not confirmed house or townhouse')
 if not finite(lo) or not finite(hi):review.append('Numeric bounded guide absent')
 elif hi>1000000:hard.append('Upper guide exceeds $1m')
 elif hi<=800000:positive.append('Entire guide at or below $800k')
 elif lo<=800000:positive.append('Guide overlaps $800k target')
 test('guide','observed' if finite(lo) and finite(hi) else 'unknown',[lo,hi],ref)
 if any(c.get('auction') or re.search(r'\bauction\b',str(c.get('price_text','')),re.I) for c in cards):review.append('Auction guide is not executable price')
 if any(not finite(v) for v in layout):review.append('Layout not established')
 elif any(v<m for v,m in zip(layout,(3,1,1))):hard.append('Below 3/1/1 minimum')
 elif layout[1]>=2:positive.append('Advertised two or more bathrooms')
 test('layout','observed' if all(finite(v) for v in layout) else 'unknown',layout,ref)
 trip=e['commute'];limit=90  # 90 min for a house or a townhouse (his 16 Dec words)
 if isinstance(trip,list) and len(trip)==2 and all(finite(v) and v>0 for v in trip):
  if max(trip)>limit:hard.append('Commute exceeds category limit')
  elif max(trip)<=limit-15:positive.append('Commute has at least 15 min headroom')
 else:review.append('Two-way commute not established')
 test('commute','observed' if isinstance(trip,list) and len(trip)==2 and all(finite(v) for v in trip) else 'unknown',trip,e.get('commute_ref'))
 year=e['year'];test('year','observed' if year else 'unknown',year,e['year_refs'])
 if year and year<1996:hard.append('Reported pre-1996 dwelling outside preference')
 elif not year:unknown.append('Unknown/conflicting construction year: neutral')
 if e['blockers']:review.append('Existing property-specific blocker requires independent resolution')
 for n in e['hazards']:
  if n['status']=='MAPPED AT ADDRESS POINT':review.append('Mapped '+n['check']+' at address point')
  if n.get('conflict'):review.append('Conflicting official '+n['check']+' mapping; verify before purchase')
  if n['status']=='UNKNOWN':unknown.append(n['check'].title()+' map evidence unavailable; not clearance')
 if not e['hazards']:unknown.append('Flood/bushfire source outcomes absent')
 text=e['description'];desc_ref=e['description_ref'];hits=[]
 for m in HARD_WORDS.finditer(text):
  # A marketing mention of a possibility is not proof of required reconstruction.
  hits.append(text[max(0,m.start()-55):m.end()+55].replace('\n',' '))
 if hits:review.append('Potential demolition, unbuilt or major works wording: verify context')
 rooms=sorted(set(v.lower() for v in ROOMS.findall(text)))
 if not e['full_description']:review.append('Full listing description unavailable')
 elif len(rooms)<2:review.append('Insufficient interior description')
 else:positive.append('Archived ad describes multiple interior rooms')
 test('description','observed' if e['full_description'] else 'partial',dict(rooms=rooms,works_quotes=hits),desc_ref)
 if re.search(r'\b(?:external bathroom|bathroom outside|unapproved|currently tenanted|tenancy in place|leased until|dual occupancy|duplex|shared driveway|community title)\b',text,re.I):review.append('Title, approved layout or vacant possession needs clarification')
 if finite(layout[0]) and layout[0]>=4 and re.search(r'\bthree[ -]bedrooms?\b',text,re.I):review.append('Advertised bedroom count may conflict with description; inspect context')
 if kind=='house' and '/' in e['address'].split(',')[0]:review.append('Unit-style house address; confirm title and dwelling type')
 school=e['school'];mapped=[];formula_errors=[]
 for stage in ('primary','secondary'):
  for z in school.get(stage,[]):
   if not str(z.get('basis','')).startswith('Official mapped catchment'):continue
   q=z.get('standard_score') or {};vals=[q.get(k) for k in ('reading','numeracy','nsw_reading','nsw_numeracy')]
   if all(finite(v) and v>0 for v in vals) and finite(q.get('score')):
    expected=round(50*(vals[0]/vals[2]+vals[1]/vals[3]),1)
    if abs(expected-q['score'])>.11 or q.get('grade')!=(5 if stage=='primary' else 9):formula_errors.append(z.get('name'))
    else:mapped.append(dict(name=z.get('name'),stage=stage,index=q['score'],year=q.get('year'),sources=q.get('sources',[])))
 if formula_errors:review.append('School formula/grade discrepancy: '+', '.join(formula_errors))
 if mapped:
  if all(v['index']>=100 for v in mapped):positive.append('Available mapped academic index at or above NSW benchmark')
 else:unknown.append('No usable academic pair; ICSEA background or missing stays neutral')
 test('schools','observed' if mapped else 'unknown',mapped,'monitor_listing_schools; reported values, not independently ACARA verified')
 if e['nearby_crime'].get('status')=='CHECKED':
  cats=e['nearby_crime'].get('categories')
  if cats==[]:positive.append('No mapped high-density contour within research radius')
  elif cats:review.append('Nearby high-density crime contours: inspect context')
 else:unknown.append('Nearby crime evidence unavailable')
 for f,z in e['overlays'].items():
  if f in ('land_acquisition','mapped_easement','epi_heritage','state_heritage','riparian_lands') and z.get('status') in ('POINT_INTERSECTION','MULTIPLE_POINT_INTERSECTIONS') and z.get('matches'):review.append('Mapped '+f.replace('_',' ')+'; verify whole lot/title')
 unknown+=['Physical condition, defects and exact title not inspected','Comparable dwelling value not established by area-matched sales']
 # Only an independent reviewer can turn a desktop lead into a validated recommendation.
 verdict='OUTSIDE_PREFERENCE' if hard else 'REVIEW_REQUIRED' if review else 'DESKTOP_CANDIDATE'
 return dict(verdict=verdict,hard=hard,review=list(dict.fromkeys(review)),positive=positive,unknown=unknown,facts=facts,guide=[lo,hi],type=kind,year=year,commute=trip)
