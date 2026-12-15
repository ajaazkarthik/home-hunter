"""Private family-home context. Never turn land-only matches into fair-value estimates."""
import collections,datetime as dt,functools,json,math,re,sqlite3,statistics
from pathlib import Path
from listing_facts import address_key
from twice_weekly.sales import split_address
import independent_market as im
ROOT=Path(__file__).resolve().parent; DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
VERSION='family_value_cost_v1'
SOURCE=im.URL
def finite(v):return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)
def day(s):
 try:return dt.date.fromisoformat(str(s)[:10])
 except (TypeError,ValueError):return None
def typ(v):
 v=str(v or '').lower().strip()
 return v if v in ('house','townhouse') else None
def condition(text):
 # Marketing condition descriptions are not inspections; no silent imputation.
 t=str(text or '').lower()
 if re.search(r'knock.?down|land value only|uninhabitable|to be constructed|house and land package|major renovation|required structural|fire damaged',t):return 'EXCLUDE_WORKS'
 if re.search(r'original condition|renovation required|needs renovation|renovator.s delight|needs work',t):return 'WORK_REQUIRED'
 if re.search(r'fully renovated|recently renovated|newly renovated|brand new|near new|as new',t):return 'REPORTED_RENOVATED_OR_NEW'
 if re.search(r'well.maintained|move.in.ready|immaculate|modern kitchen|updated kitchen',t):return 'REPORTED_MAINTAINED'
 return 'UNKNOWN'
@functools.lru_cache(maxsize=1)
def catalog():
 # Exact property address + registered Residence sale + contemporaneous archived listing.
 # Missing type/layout or mixed historical identity is excluded.
 c=sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)
 v=im.ro(im.VG);cut=dt.date.today();low=cut-dt.timedelta(days=365)
 caps=collections.defaultdict(list)
 for lid,stamp,t in c.execute('select listing_id,captured_at,description from monitor_listing_detail_captures'):
  caps[str(lid)].append((day(stamp),t))
 rows=collections.defaultdict(list)
 for lid,a,t,b,ba,car,first,last,url in c.execute('select listing_id,address,property_type,beds,baths,cars,first_seen,last_seen,url from listings'):
  p=split_address(a or '')
  kind=typ(t) or typ(re.search(r'/property-(house|townhouse)-',url or '').group(1) if re.search(r'/property-(house|townhouse)-',url or '') else '')
  if not p or not kind or not all(finite(z) and z>0 for z in (b,ba,car)):continue
  u,n,st,sub=p
  rows[(sub,u,n,*st)].append((str(lid),a,kind,b,ba,car,day(first),day(last),url))
 results=collections.defaultdict(list);seen=set()
 for sub in {p[0] for p in rows}:
  q=v.execute("select unit,house,street_base,street_type,street,contract,settlement,price,area,strata,legal from sales where suburb=? and purpose='Residence' and contract>=? and contract<? and settlement>=contract and settlement<=? and price>0",(sub,str(low),str(cut),str(cut)))
  for u,n,s,st,street,contract,settle,price,area,strata,legal in q:
   key=(sub,u,n,s,st); d=day(contract)
   if not d:continue
   matches=[z for z in rows.get(key,[]) if z[6] and z[7] and z[6]<=d+dt.timedelta(days=45) and z[7]>=d-dt.timedelta(days=180)]
   layouts={(z[2],z[3],z[4],z[5]) for z in matches}
   if len(layouts)!=1:continue
   kind,b,ba,car=next(iter(layouts))
   if (kind=='house' and (strata or u)) or (kind=='townhouse' and not strata):continue
   if not finite(area) or area<=0:area=None
   evidence=[(stamp,t,z) for z in matches for stamp,t in caps[z[0]] if stamp and abs((stamp-d).days)<=120]
   if evidence:
    stamp,t,z=min(evidence,key=lambda x:abs((x[0]-d).days));cond=condition(t)
   else:stamp,t,z=None,'',matches[0];cond='UNKNOWN'
   if cond in ('EXCLUDE_WORKS','WORK_REQUIRED'):continue
   ident=(key,contract,price)
   if ident in seen:continue
   seen.add(ident)
   results[(sub,kind,b)].append(dict(address=z[1],address_key=address_key(z[1]),kind=kind,beds=b,baths=ba,cars=car,contract=contract,settlement=settle,price_aud=price,land_m2=area,legal=legal,condition=cond,listing_url=z[8],listing_id=z[0],listing_first_seen=str(z[6]),listing_last_seen=str(z[7]),condition_capture_date=str(stamp) if stamp else None,sale_source=SOURCE))
 # Targeted public sold-listing cross-checks; require unique matching registered sale.
 public=ROOT/'data/home_public_sold_evidence_20261215.json'
 if public.exists():
  for e in json.loads(public.read_text()):
   p=split_address(e['registry_address'])
   if not p:continue
   u,n,st,sub=p
   rr=v.execute("select contract,settlement,price,area,strata,legal from sales where suburb=? and unit=? and house=? and street_base=? and street_type=? and price=? and purpose='Residence' and contract>=? and contract<? and settlement>=contract and settlement<=?",(sub,u,n,*st,e['price_aud'],str(low),str(cut),str(cut))).fetchall()
   if len(rr)!=1:continue
   contract,settle,price,area,strata,legal=rr[0];kind=e['kind']
   if (kind=='house' and (strata or u)) or (kind=='townhouse' and not strata):continue
   key=(sub,u,n,*st);ident=(key,contract,price)
   if ident in seen:continue
   seen.add(ident)
   results[(sub,kind,e['beds'])].append(dict(address=e['address'],address_key=address_key(e['registry_address']),kind=kind,beds=e['beds'],baths=e['baths'],cars=e['cars'],contract=contract,settlement=settle,price_aud=price,land_m2=area,legal=legal,condition=e['condition'],listing_url=e['url'],listing_id=None,condition_capture_date=None,sale_source=SOURCE,layout_source='Public sold listing cross-check',registry_address=e['registry_address']))
 # Reuse incrementally reconciled and independently sourced typed sales.
 from recent_sales_agent import qualified_catalog
 for z in qualified_catalog(c):
  if not low<=day(z['contract'])<cut or day(z['settlement'])>cut:continue
  p=split_address(z['address'])
  if not p:continue
  u,n,st,sub=p; ident=((sub,u,n,*st),z['contract'],z['price_aud'])
  if ident in seen:continue
  seen.add(ident);results[(sub,z['kind'],z['beds'])].append(z)
 c.close();v.close()
 return results
def valuation(x):
 p=split_address(x['a']);b=x['b'];kind=x['ty'];area=x.get('sqm');cond=x.get('value_condition','UNKNOWN')
 q=dict(status='INSUFFICIENT_MATCHED_DWELLING_SALES',version=VERSION,source=SOURCE,subject_condition=cond,comparables=[],points=0,method='Registered Residence sale joined to contemporaneous archived listing or exact-address public sold-listing layout and type; same suburb, same bedrooms, bathrooms within one, car spaces within one; house land within 25%; strata townhouse only. No land-only proxy or uninspected condition assumption.')
 if not p or len(b)<3 or not all(finite(z) for z in b[:3]) or kind not in ('house','townhouse') or (kind=='house' and (p[0] or x.get('strata') or not finite(area) or area<=0)) or x.get('works'):return dict(q,status='NOT_QUALIFIED')
 rows=[]
 for z in catalog().get((p[3],kind,b[0]),[]):
  if address_key(x['a']) in (z['address_key'],address_key(z['address'])) or abs(z['baths']-b[1])>1 or abs(z['cars']-b[2])>1:continue
  if kind=='house' and (not z['land_m2'] or not .75*area<=z['land_m2']<=1.25*area):continue
  if cond!='UNKNOWN' and z['condition']!='UNKNOWN' and cond!=z['condition']:continue
  rows.append(z)
 rows.sort(key=lambda z:(z['condition']==cond and cond!='UNKNOWN',z['baths']==b[1],z['cars']==b[2],z['contract']),reverse=True)
 unique={}
 for z in rows:unique.setdefault(z['address_key'],z)
 q['comparables']=list(unique.values())[:10];q['count']=len(q['comparables'])
 q['independent_scheme_count']=len({(str(z['legal']).split('/')[-1] if z['kind']=='townhouse' and z.get('legal') else z['address_key']) for z in q['comparables']})
 q['condition_matched_count']=sum(cond!='UNKNOWN' and z['condition']==cond for z in q['comparables'])
 if q['count']>=3 and q['independent_scheme_count']>=3:
  vals=[z['price_aud'] for z in q['comparables']]
  q.update(status='MATCHED_DWELLING_RESEARCH_RANGE',median_aud=round(statistics.median(vals)),p25_aud=round(im.qtile(vals,.25)),p75_aud=round(im.qtile(vals,.75)),limitation='Observed prices, not certified fair value; no independent condition inspection or calibrated prediction interval.')
  if x.get('hi') and x.get('bounded') and not x.get('auction'):q['guide_vs_median_pct']=round(100*(x['hi']/q['median_aud']-1),2)
 # No automatic valuation bonus until holdout quality and sample coverage are established.
 return q
@functools.lru_cache(maxsize=512)
def trends(sub,kind):
 q=dict(status='NO_RELIABLE_TYPE_SPLIT',source=SOURCE,periods={},points=0,scope='Non-strata residence median changes; mix-sensitive, not repeat-sales return; 90-day lag buffer.')
 if kind=='townhouse':
  import townhouse_market_trends as th
  return th.trend(sub)
 if kind!='house':return q
 end=(day(im.meta()['latest_contract'])-dt.timedelta(days=90)).replace(day=1)
 def shift(d,n):
  m=d.year*12+d.month-1+n;return dt.date(m//12,m%12+1,1)
 from contextlib import closing
 with closing(im.ro(im.VG)) as c:
  for n in (3,6,12):
   def sample(a,b):
    r=[z[0] for z in c.execute("select price from sales where suburb=? and strata=0 and unit='' and purpose='Residence' and area between 80 and 1500 and contract>=? and contract<? and settlement>=contract and settlement<? and price>0",(sub,str(a),str(b),str(dt.date.today())))]
    return dict(start=str(a),end_exclusive=str(b),count=len(r),median_aud=round(statistics.median(r)) if len(r)>=15 else None)
   prev=sample(shift(end,-2*n),shift(end,-n));cur=sample(shift(end,-n),end)
   change=round(100*(cur['median_aud']/prev['median_aud']-1),2) if cur['median_aud'] and prev['median_aud'] else None
   q['periods'][str(n)]=dict(previous=prev,current=cur,change_pct=change)
 q['status']='AVAILABLE' if any(z['change_pct'] is not None for z in q['periods'].values()) else 'THIN_SAMPLE';q['end_exclusive']=str(end)
 return q
@functools.lru_cache(maxsize=1)
def tenure():
 return {z['suburb'].casefold():z for z in json.loads((ROOT/'data/housing_tenure_2021.json').read_text())['rows']}
def housing(x):
 p=split_address(x['a']);z=tenure().get(p[3]) if p else None
 area=x.get('neighbourhood_tenure') or {}
 return dict(status='SA1_AREA_CONTEXT' if area.get('status')=='SA1_AREA_CONTEXT' else 'SUBURB_2021_CONTEXT_ONLY' if z else 'UNAVAILABLE',sa1_context=area,suburb_context=z,exact_proximity_status='NO_VERIFIED_ADDRESS_LEVEL_SOURCE',points=0,scope='Official 2021 SA1 aggregated housing tenure where available, otherwise historical suburb context; ABS random perturbation; not current dwelling addresses, exact distance or safety. No inference about individual residents.')
def costs(x):
 f=x.get('fee') or [None,None,None];raw=x.get('cost_sources') or {};water=raw.get('water') or {};council=raw.get('council') or {};attached=bool(x.get('strata'))
 out=dict(status='PARTIAL',currency='AUD',annual={},scenario={},missing=[],scope='Recurring property outgoings only, excluding mortgage, maintenance, utility electricity/gas, repairs and special levies. No unknown amounts imputed as actual.')
 for n,v in zip(('strata','council','water'),f):
  if finite(v) and v>=0:out['annual'][n]=dict(amount=v,basis='reported annual amount')
  elif n=='strata' and not attached:out['annual'][n]=dict(amount=0,basis='assumed no strata; confirm title')
  else:out['annual'][n]=dict(amount=None,basis='unverified');out['missing'].append(n)
 out['annual']['insurance']=dict(amount=None,basis='individual quote unavailable');out['missing'].append('insurance')
 if not finite(f[1]) and council.get('status')=='ORDINARY_RATE_SCENARIO' and finite(council.get('ordinary_annual_aud')):
  out['scenario']['council']=dict(amount=council['ordinary_annual_aud'],basis='ordinary rate only; waste and other charges excluded',source=council.get('rule',{}).get('source'))
 if not finite(f[2]) and water.get('status')=='TARIFF_SCENARIO':
  # 200 kL annual usage is an explicit editable budgeting assumption, not household measurement.
  low=water.get('metered_annual_without_stormwater');high=water.get('metered_annual_with_stormwater');u=water.get('usage_per_kl')
  if all(finite(z) for z in (low,high,u)):out['scenario']['water']=dict(low=round(low+200*u,2),high=round(high+200*u,2),usage_kl=200,basis='conditional metered Sydney Water scenario; not actual bill; confirm not included in strata',source=water.get('source'))
 out['scenario']['insurance']=dict(amount=611 if attached else 2805,basis='NSW 2026 Canstar contents-only average if scheme covers building; otherwise obtain building quote' if attached else 'NSW 2026 Canstar home+contents average, not subject quote',source='https://www.canstar.com.au/home-insurance/')
 vals=[z['amount'] for z in out['annual'].values() if finite(z['amount'])]
 out['known_subtotal_annual']=round(sum(vals),2) if vals else None
 out['known_subtotal_monthly']=round(sum(vals)/12,2) if vals else None
 # Calculate conditional total only if all recurring items have a reported amount or explicit qualified scenario; never sum strata and possibly included water as a certain total.
 actual=out['annual'];lo=hi=0;missing=[]
 for n,z in actual.items():
  if finite(z['amount']):lo+=z['amount'];hi+=z['amount'];continue
  s=out['scenario'].get(n,{})
  if finite(s.get('amount')):lo+=s['amount'];hi+=s['amount']
  elif finite(s.get('low')) and finite(s.get('high')):lo+=s['low'];hi+=s['high']
  else:missing.append(n)
 out['conditional_subtotal_range_annual']=[round(lo,2),round(hi,2)]
 out['conditional_total_range_annual']=None if missing or attached else [round(lo,2),round(hi,2)]
 out['conditional_total_range_monthly']=None if missing or attached else [round(lo/12,2),round(hi/12,2)]
 out['unresolved_scenario_components']=missing
 from ownership_budget_scenarios import scenarios
 out['purchase_budget_scenarios']=scenarios(x,out)
 return out
def assess(x):
 from market_context import suburb_of
 from twice_weekly.sales import norm
 sub=norm(suburb_of(x['a']))
 import government_dwelling_evidence as gov
 return dict(version=VERSION,valuation=valuation(x),costs=costs(x),suburb_trends=trends(sub,x['ty']) if sub else {'status':'UNAVAILABLE','points':0},housing=housing(x),government_planning=gov.for_address(x['a']))
