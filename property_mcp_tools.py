"""Private, scoped tools over the canonical property framework.
All reads are cache/snapshot reads unless the site tool explicitly fetches missing official evidence.
"""
import json, re, sqlite3
from contextlib import closing
import property_size as ps
import official_site_context as site
from listing_facts import address_key
from site_context_mcp import SCHEMA as SITE,lookup as site_lookup

ADDR={'type':'string','minLength':5,'maxLength':200}
def spec(name,description,props=None,required=None):
 return {'name':name,'description':description,'inputSchema':{'type':'object','properties':props or {},'required':required or [],'additionalProperties':False},'annotations':{'readOnlyHint':True,'destructiveHint':False,'idempotentHint':True,'openWorldHint':False}}
TOOLS=[SITE,
 spec('nsw_property_recommendation_outcomes','Read immutable recommendation snapshots and later observed outcomes for exact address; no assumption of sale from disappearance.',{'address':ADDR,'limit':{'type':'integer','minimum':1,'maximum':50}},['address']),
 spec('nsw_property_valuation_accuracy','Read independent cohort evaluation of frozen exploratory reference ranges against later reported and registered prices; unavailable errors remain null.'),
 spec('nsw_property_dossier','Read the latest published exact-property framework dossier, evidence and holds. Cached, not live availability or purchase clearance.',{'address':ADDR},['address']),
 spec('nsw_property_inventory','Find current stored active candidate properties, optionally filter category and advertised lower price. Paginated, max 50; not live availability.',{'category':{'type':'string','enum':['house','townhouse','other']},'max_price_aud':{'type':'integer','minimum':1},'offset':{'type':'integer','minimum':0},'limit':{'type':'integer','minimum':1,'maximum':50}}),
 spec('nsw_property_price_history','Read dated advertised campaign observations and exact registered sale history; includes source and staleness context.',{'address':ADDR},['address']),
 spec('nsw_property_ownership_costs','Read actual advertised strata/council/water amounts and separate government tariff/rate scenarios, not verified bills.',{'address':ADDR},['address']),
 spec('nsw_property_area_title','Read cached land/floor/strata area, title clues, strata-plan evidence and building-age indicators; not certified title.',{'address':ADDR},['address']),
 spec('nsw_property_neighbourhood','Read cached crime, school, commute, station, flood and bushfire evidence, with scope and dates.',{'address':ADDR},['address']),
 spec('nsw_property_listing_evidence','Read archived listing description and characteristics, exact campaign and capture date; no live portal access.',{'address':ADDR},['address']),
 spec('nsw_property_research_coverage','Read current inventory counts and field-level coverage, including unknown and unavailable outcomes. No network calls.'),
 spec('nsw_property_valuation','Private comparable-sales house benchmark with observed quartiles and retrospective validation; not a formal valuation. No strata valuation.',{'address':ADDR},['address']),
 spec('nsw_rental_benchmark','Official NSW bond-lodgement benchmark by postcode, category and bedrooms; not an individual rent appraisal.',{'address':ADDR},['address']),
 spec('nsw_suburb_growth','Equal-period suburb house sales median changes with settlement lag buffer, not individual capital growth.',{'address':ADDR},['address']),
 spec('nsw_suburb_demographics','ABS 2021 SEIFA locality context; not individual characteristics or safety ratings.',{'address':ADDR},['address']),
 spec('nsw_property_comparables','Private noncommercial registered-sales comparison for exact house and usable land area; includes dates and scope.',{'address':ADDR},['address']),
 spec('nsw_market_liquidity_summary','Read the latest market liquidity database snapshot, source dates and coverage. No network or write.'),
 spec('nsw_market_liquidity_suburb','Read stored market liquidity by exact suburb and optional dwelling type, including external dated selling time, selected sale counts, and registered title-class statistics.',{'suburb':{'type':'string','minLength':1,'maxLength':200},'kind':{'type':'string','enum':['house','townhouse']}},['suburb']),
 spec('nsw_market_recent_sales','Read selected reported sales, selling duration evidence and source dates. Not a complete market register.',{'suburb':{'type':'string','maxLength':200},'kind':{'type':'string','enum':['house','townhouse']},'days':{'type':'integer','minimum':1,'maximum':365},'limit':{'type':'integer','minimum':1,'maximum':50},'offset':{'type':'integer','minimum':0}}),
 spec('nsw_market_negotiation_opportunities','Read cached active candidates by reduction count, optional suburb/type and upper asking guide. Signals not seller motivation.',{'suburb':{'type':'string','maxLength':200},'kind':{'type':'string','enum':['house','townhouse']},'max_price_aud':{'type':'integer','minimum':1},'min_reductions':{'type':'integer','minimum':0},'limit':{'type':'integer','minimum':1,'maximum':50},'offset':{'type':'integer','minimum':0}}),
 spec('nsw_market_registered_sales','Read local government-derived registered Residence sales cache by exact suburb, days and title class. Cache endpoint and registration lag explicit. Strata is not townhouse-only.',{'suburb':{'type':'string','minLength':1,'maxLength':200},'title_class':{'type':'string','enum':['strata','non_strata']},'days':{'type':'integer','minimum':1,'maximum':365},'limit':{'type':'integer','minimum':1,'maximum':50},'offset':{'type':'integer','minimum':0}},['suburb']),
 spec('nsw_property_full_assessment','Read current family ranking assessment, unified campaign history, comparable sales, ownership costs, planning and market-liquidity evidence for exact address.',{'address':ADDR},['address']),
]
def conn():return sqlite3.connect('file:'+str(ps.DB)+'?mode=ro',uri=True)
def address(a):
 if not isinstance(a,str) or not 5<=len(a)<=200 or not re.match(r'^(?:unit )?\d',a,re.I) or ',' not in a or any(ord(c)<32 for c in a):raise ValueError('Exact street address, unit if applicable, and NSW suburb required')
 return a
from contextvars import ContextVar
review_context=ContextVar('nsw_review_context',default=None)
def report():
 r=review_context.get() or ps.current_review()
 if not r or not r.get('dossiers'):raise ValueError('No published framework inventory')
 return r
def dossier(r,a):
 a=address(a);k=address_key(a)
 ds=[d for d in r['dossiers'].values() if address_key(d['address'])==k]
 if len(ds)!=1:raise ValueError('No unique exact match in latest published inventory; site-context tool accepts new addresses')
 return ds[0]
def base(r,d):return {'address':d['address'],'inventory_run':r.get('inventory_run'),'availability':d.get('availability'),'scope':'Stored evidence; current availability not independently verified.'}
def invoke(name,args):
 if not isinstance(args,dict):raise ValueError('Arguments must be object')
 spec=next((x for x in TOOLS if x['name']==name),None)
 if spec is None:raise ValueError('Unknown property tool')
 sch=spec['inputSchema']
 if set(args)-set(sch['properties']) or set(sch.get('required',[]))-set(args):raise ValueError('Unexpected or missing arguments')
 if name==SITE['name']:return site_lookup(**args)
 if name in ('nsw_property_recommendation_outcomes','nsw_property_valuation_accuracy'):
  from recommendation_outcome_agent import read_query
  if name=='nsw_property_valuation_accuracy':
   if args:raise ValueError('No arguments accepted')
   return read_query()
  if set(args)-{'address','limit'}:raise ValueError('Unexpected arguments')
  return read_query(address(args.get('address')),args.get('limit',10))
 route={'nsw_market_liquidity_summary':'summary','nsw_market_liquidity_suburb':'suburb','nsw_market_recent_sales':'sales','nsw_market_negotiation_opportunities':'opportunities','nsw_property_full_assessment':'property','nsw_market_registered_sales':'registered_sales'}
 if name in route:
  from property_query import query
  return query(route[name],**args)
 r=report()
 ds=list(r['dossiers'].values())
 active=[d for d in ds if site.active(d)]
 if name=='nsw_property_inventory':
  off=args.get('offset',0);limit=args.get('limit',25);cap=args.get('max_price_aud');cat=args.get('category')
  if type(off) is not int or off<0 or type(limit) is not int or not 1<=limit<=50 or (cap is not None and (type(cap) is not int or cap<1)) or cat not in (None,'house','townhouse','other'):raise ValueError('Invalid filters')
  rows=[d for d in active if (not cat or (d.get('category') if d.get('category') in ('house','townhouse') else 'other')==cat) and (cap is None or (d['guide'].get('lower_aud') is not None and d['guide']['lower_aud']<=cap))]
  from buyer_rules import sortkey
  rows.sort(key=sortkey)
  return {'inventory_run':r.get('inventory_run'),'active_candidates':len(active),'matched':len(rows),'offset':off,'next_offset':off+limit if off+limit<len(rows) else None,'properties':[dict(address=d['address'],category=d.get('category'),guide=d['guide'],opportunity=d.get('opportunity'),availability=d['availability'],campaigns=[{'listing_id':q['listing_id'],'url':q.get('url')} for q in d.get('campaigns',[])]) for d in rows[off:off+limit]],'scope':'Latest published search, not live confirmation'}
 if name=='nsw_property_research_coverage':
  with closing(conn()) as c:
   counts=c.execute('SELECT field,status,count(*) FROM monitor_active_field_coverage WHERE run_at=? GROUP BY 1,2',(r['inventory_run'],)).fetchall()
  return {'inventory_run':r['inventory_run'],'distinct_properties':len(ds),'active_candidates':len(active),'excluded_inactive':len(ds)-len(active),'field_counts':[dict(field=f,status=t,count=n) for f,t,n in counts]}
 d=dossier(r,args['address']);m=d.get('market',{});out=base(r,d);k=address_key(d['address'])
 if name in ('nsw_property_valuation','nsw_rental_benchmark','nsw_suburb_growth','nsw_suburb_demographics','nsw_property_comparables'):
  import independent_market as im
  f={'nsw_property_valuation':'valuation','nsw_rental_benchmark':'rent','nsw_suburb_growth':'growth','nsw_suburb_demographics':'demographics','nsw_property_comparables':'valuation'}[name]
  q=getattr(im,f)(d)
  if name=='nsw_property_valuation':
   with closing(conn()) as c:
    v=c.execute('SELECT payload FROM monitor_market_model_validation WHERE version=?',(im.VERSION,)).fetchone()
   out['validation']=json.loads(v[0]) if v else None
  out['evidence']=q
  return out
 if name=='nsw_property_dossier':
  out['dossier']=d
 elif name=='nsw_property_price_history':
  with closing(conn()) as c:
   out['reduction_percentages']={f:json.loads(p) for f,p in c.execute("SELECT field,payload FROM monitor_active_field_coverage WHERE run_at=? AND dwelling_key=? AND field IN ('observed_price_reduction_pct','dropbee_reduction_pct')",(r['inventory_run'],k))}
   hit=c.execute("SELECT payload FROM monitor_active_field_coverage WHERE run_at=? AND dwelling_key=? AND field='dropbee_reported_price_history'",(r['inventory_run'],k)).fetchone()
   out['dropbee_reported_price_history']=json.loads(hit[0]) if hit else None
   hit=c.execute("SELECT payload FROM monitor_active_field_coverage WHERE run_at=? AND dwelling_key=? AND field='price_movement_counts'",(r['inventory_run'],k)).fetchone()
   out['price_movement_counts']=json.loads(hit[0]) if hit else None
  out['latest_rea_guide']=d.get('guide')
  with closing(conn()) as c:
   if c.execute("select 1 from sqlite_master where name='monitor_home_decisions'").fetchone():
    row=c.execute("select history from monitor_home_decisions where review_id=(select value from monitor_state where name='inventory_review_id') and dwelling_key=? and version='family-v2'",(k,)).fetchone()
    if row and r.get('inventory_run')==c.execute("select value from monitor_state where name='current_search_run'").fetchone()[0]:
     out['unified_history']=json.loads(row[0])
     out['history_scope']='Use unified_history for movement counts. Other fields contain original source evidence only.'
  out.update(campaign_history=m.get('campaign_history'),guide_changes=m.get('guide_changes'),days_on_market=m.get('days_on_market'),registered_sales=m.get('own_sales'),price_history=d.get('price_history'),suburb_sales=m.get('suburb_sales'),suburb_trend=m.get('suburb_trend'))
 elif name=='nsw_property_ownership_costs':
  with closing(conn()) as c:
   out['reported_fees']={f:json.loads(p) for f,p in c.execute('SELECT field,payload FROM monitor_property_fee_summary WHERE dwelling_key=?',(k,))}
   out['government_scenarios']={f:json.loads(p) for f,p in c.execute('SELECT field,payload FROM monitor_official_outgoing_estimates WHERE dwelling_key=? ORDER BY version',(k,))}
  out['warning']='Reported amounts and conditional estimates are distinct; missing does not mean zero.'
 elif name=='nsw_property_area_title':
  with closing(conn()) as c:
   hit=c.execute('SELECT payload FROM monitor_property_size WHERE dwelling_key=?',(k,)).fetchone()
  out.update(area=json.loads(hit[0]) if hit else m.get('property_size'),strata_plan=m.get('strata_plan'),building_age=d.get('building_age'),title_notes=[n for n in d['notes'] if n['check'] in ('title','parcel','strata','strata_scheme')])
 elif name=='nsw_property_neighbourhood':
  import official_extra_context as extra
  out['official_extra_context']=extra.for_dossier(d)
  import school_metrics
  out.update(station=m.get('station'),crime=m.get('crime'),school_performance=school_metrics.for_address(d['address'],m.get('schools')) or m.get('school_performance'),suburb_travel=m.get('suburb_travel'),commute=d['fields'].get('commute'),notes=[n for n in d['notes'] if n['check'] in ('crime','crime_hotspots','school_catchment','schools','commute','station','flood','bushfire','nearby_amenities','parks')])
 elif name=='nsw_property_listing_evidence':
  with closing(conn()) as c:
   rows=c.execute('SELECT capture_id,listing_id,url,captured_at,coverage,source,description FROM monitor_listing_detail_captures WHERE dwelling_key=? ORDER BY captured_at DESC LIMIT 10',(k,)).fetchall()
   out['captures']=[dict(capture_id=i,listing_id=l,url=u,captured_at=t,coverage=v,source=s,description=d) for i,l,u,t,v,s,d in rows]
   out['characteristics']=[dict(capture_id=i,field=f,evidence=e) for i,f,e in c.execute('SELECT capture_id,field,evidence FROM monitor_listing_characteristic_evidence WHERE capture_id IN (SELECT capture_id FROM monitor_listing_detail_captures WHERE dwelling_key=?)',(k,))]
  out['status']='ARCHIVED' if rows else 'NOT_CAPTURED'
 return out
