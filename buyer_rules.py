"""Shared owner policy and display order, across all suburbs."""
from pathlib import Path
import json, re, html


POLICY = json.loads((Path(__file__).resolve().parent / 'data/rea_master_owner_policy_current.json').read_text())
PREFERRED = POLICY['preferred_budget_aud']
LIMIT = POLICY['max_purchase_price_aud']
if (PREFERRED, LIMIT) != (800000, 1000000) or any(POLICY['type_policies'][k]['cap'] != LIMIT for k in ('house','townhouse')):
    raise ValueError('Review owner budget projections before running')
ORDER = ('PRIORITY','VERIFY','CONDITIONAL','WATCH','HOLD','OUTSIDE')
WORKS = re.compile(
    r'\b(?:house\s*(?:and|&|\+)\s*land|home\s*(?:and|&|\+)\s*land\s+package|land\s+only|vacant\s+(?:block|land|lot)|'
    r'land\s+package|off\s+the\s+plan|to\s+be\s+(?:built|constructed|demolished)|under\s+construction|'
    r'not\s+yet\s+built|build\s+your\s+(?:own|dream)|knock\s*down|tear\s*down|kdrb?|'
    r'demoli(?:sh(?:ed|ing)?|tion)|uninhabitable|unliveable|fire\s+(?:damaged|affected)|'
    r'rebuild\s+(?:required|opportunity)|requires?\s+(?:a\s+)?(?:complete|major|structural)\s+(?:renovation|repair)s?)\b',re.I)
NEGATED = re.compile(r'\b(?:no|not|never|without|no need (?:for|to)|does not require|isn.t|is not)\s+(?:(?:an?|any|the)\s+)?$',re.I)

def signals(*sources):
    """Inspect actual text before lossy keyword extraction. Keep brief evidence only."""
    result=[]
    for source in sources:
        t=re.sub(r'\s+',' ',re.sub(r'[-‐‑–—/]+',' ',html.unescape(str(source or ''))))
        for m in WORKS.finditer(t):
            before=t[max(0,m.start()-60):m.start()]
            after=t[m.end():m.end()+45]
            if re.search(r'(?:metro|station|rail|school|shopping centre|motorway|airport|neighbouring property)\s*[(,]?\s*$',before,re.I):
                continue
            if NEGATED.search(before) or re.match(r'\s+(?:(?:is|was)\s+)?(?:not required|unnecessary|not necessary)\b',after,re.I):
                continue
            if m[0].casefold() not in result:
                result.append(m[0].casefold())
    return result

def auction_text(d):
    for c in d.get('campaigns') or []:
        obs=c.get('observations') or []
        if obs and re.search(r'\bauction\b|\bbidding\b',obs[-1].get('auction') or '',re.I):
            return obs[-1]['auction']
    return 'Auction guide' if d.get('guide',{}).get('auction_guide') else ''

def annotate(d):
    g=d.get('guide') or {}
    auction=auction_text(d)
    if auction:
        g.update(auction_guide=True,auction_detail=auction,upper_limit_known_from_ad=False,status='AUCTION_GUIDE_NON_BINDING')
        for field in ('strict','negotiation'):
            fit=d.get(field,{})
            if fit.get('result')=='WITHIN SCREEN':
                fit['result']='PENDING'
                fit.setdefault('missing',[]).append('auction outcome or agreed price')
    lo=g.get('lower_aud')
    hi=g.get('upper_aud')
    d.setdefault('negotiation',{}).update(target_price_aud=PREFERRED,maximum_aud=LIMIT,
        lower_gap_aud=max(0,lo-PREFERRED) if lo else None,upper_gap_aud=max(0,hi-PREFERRED) if hi else None)

def protect(d):
    m=d.get('market') or {}
    g=d.get('guide') or {}
    q=d['opportunity']
    n=m.get('negotiation') or {}
    why=None
    if q['lane'] in ('HOLD','OUTSIDE') or q['works']:
        why='No offer suggestion while a hold, exclusion or construction warning applies.'
    elif not g.get('lower_aud') or g['lower_aud']>LIMIT:
        why='No eligible current numeric guide.'
    elif g.get('auction_guide'):
        why='Priced auction retained. Guide is indicative only. Reserve unknown. Maximum $1,000,000.'
    elif not g.get('upper_limit_known_from_ad'):
        why='Verify the price range before estimating an offer.'
    elif len(d.get('campaigns',[]))>1:
        why='Reconcile simultaneous campaigns before estimating an offer.'
    elif max(n.get('opening_offer') or 0,n.get('target_price') or 0)>LIMIT:
        why='Estimate exceeds the absolute purchase limit. No bid suggested.'
    if why:
        m['negotiation']={'available':False,'why':why}
    elif n.get('available'):
        n['note']='Indicative only. Verify availability, condition, title, risks and comparable sales. Preferred $800,000. Maximum $1,000,000.'
    if q['works']:
        for key in ('strict','negotiation'):
            fit=d.get(key,{})
            if fit.get('result')=='WITHIN SCREEN':
                fit['result']='PENDING'
                fit.setdefault('missing',[]).append('existing liveable dwelling')
        d['decision']='Separate from move-in candidates · '+', '.join(q['works']) if not d.get('blockers') else d['decision']

def evidence_points(d,m):
    # Small tie breakers only. Do not treat missing scores, levies or travel as zero cost.
    result={}
    trip=d.get('fields',{}).get('commute',{}).get('value')
    if trip and len(trip)==2 and all(isinstance(t,(float,int)) for t in trip):
        result['Parramatta trip']=round(max(-3,min(3,(60-max(trip))/10)),2)
    station=(m.get('station') or {}).get('route_km')
    if isinstance(station,(float,int)):result['Station walk']=round(max(-2,min(2,2-station)),2)
    departures=((m.get('official_extra_context') or {}).get('bus_service') or {}).get('departures_7_to_9')
    if isinstance(departures,(int,float)):result['Morning buses']=round(min(1,departures/12),2)
    for stage in ('primary','secondary'):
        schools=(m.get('school_performance') or {}).get(stage) or []
        scores=[(s.get('standard_score') or {}).get('score') for s in schools if s.get('basis')=='Official mapped catchment']
        if len(scores)==1 and isinstance(scores[0],(float,int)):
            result[stage.title()+' score']=round(max(-1,min(1,(scores[0]-100)/10)),2)
    fees=m.get('outgoing_evidence') or {}
    if fees.get('annual_total_aud') is not None:
        result['Reported charges']=-round(min(6,fees['annual_total_aud']/2000),2)
    elif (fees.get('strata') or {}).get('annual_aud') is not None:
        result['Reported levy']=-round(min(6,fees['strata']['annual_aud']/2000),2)
    return result

def sortkey(d):
    q=d.get('opportunity') or {}
    lane=q.get('lane')
    return (ORDER.index(lane) if lane in ORDER else len(ORDER),-float(q.get('score') or 0),d.get('address','').casefold())
