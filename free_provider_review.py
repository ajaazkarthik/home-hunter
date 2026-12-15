"""Personal research cross-checks for the existing housing review; never a clearance gate.
No portal crawling, automated signup, scheduled API use, or commercial export.
Only the explicit CLI makes a bounded, free-plan API request. No response persistence.
"""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import sqlite3
from contextlib import closing
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from listing_facts import address_key

ROOT = Path(__file__).resolve().parent

def read(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default

def catalog(root=ROOT):
    return read(root/'free_provider_catalog.json', [])

OWNER_PRICE_STATUS = 'OWNER_SUPPLIED_PRICE_HISTORY_UNVERIFIED'
GUIDED_PRICE_STATUS = 'DATED_GUIDED_PRICE_HISTORY_NOT_CURRENT_GUIDE'
STRUCTURED_PRICE_STATUSES = (OWNER_PRICE_STATUS, GUIDED_PRICE_STATUS)

def owner_price_history(c):
    """Previously imported personal evidence, no network or new provider ingestion."""
    out = {}
    for key, raw in c.execute(
        "SELECT dwelling_key,payload FROM monitor_supplementary_provider_evidence "
        "WHERE provider='DropBee' AND status IN (?,?) ORDER BY observed_on,rowid",
        STRUCTURED_PRICE_STATUSES):
        p = json.loads(raw)
        if p.get('matched_address') and p.get('match_state') != 'UNMATCHED_OR_AMBIGUOUS' and isinstance(p.get('summary'),dict):
            prior=out.get(key,{})
            # A later suburb-card summary must not replace a detailed timeline.
            if len(p['summary'].get('price_history') or []) >= len(prior.get('summary',{}).get('price_history') or []):
                out[key] = p
    return out

def evidence(index):
    """Read existing owner-personal evidence only. Never mutate listing facts or risk status."""
    out = {}
    def add(row, provider, date, source, summary, status):
        if not row.get('address') or not date or not source:
            return
        out.setdefault(index.key(row['address']), []).append(dict(provider=provider, observed_on=str(date)[:10],
            source=source, summary=summary, status=status))
    root=index.root/'data'
    for r in read(root/'knest_observations.json',{}).get('rows',[]):
        if r.get('status')=='PREVIEW_RETRIEVED':
            add(r,'Knest AI',r.get('checked_on'),r.get('source'),
                {k:r[k] for k in ('land_m2','layout','backyard_aspect','street_type','noise','risk_note') if k in r},
                'DATED_PREVIEW_NOT_CLEARANCE')
        elif r.get('status')=='FULL_FREE_REPORT_RETRIEVED':
            add(r,'Knest AI',r.get('checked_on'),r.get('source'),
                {k:r[k] for k in ('land_m2','layout','backyard_aspect','land_score','location_score','price_score','level_relative_to_road_m','lot_gradient_display_m','privacy','zoning_display','hazards_display','nearest_bus','primary_school','secondary_school','pocket_median_display','pocket_sales_display','street_turnover_pct_5yr','last_sale_display','risk_note') if k in r},
                'DATED_FULL_REPORT_NOT_CLEARANCE')
    d=read(root/'free_valuation_observations.json',{})
    for r in d.get('records',[]):
        if r.get('status')=='RETRIEVED_INDICATIVE':
            add(r,'Proplo',r.get('as_of'),r.get('source'),{k:r[k] for k in ('low','mid','high','confidence','notes') if k in r},
                'DATED_MODEL_NOT_SALE')
    for r in d.get('attempts',[]):
        if r.get('status','').startswith('FAILED'):
            add(r,'Proplo',r.get('as_of'),'https://proplo.com.au/value/','Historical lookup failed; no new valuation.','FAILED_RETAIN_PRIOR')
    permitted={'PropRadar':'DATED_GUIDED_MODEL_NOT_SALE','DropBee':'DATED_GUIDED_PRICE_HISTORY_NOT_CURRENT_GUIDE','Property Rove':'DATED_GUIDED_HAZARD_NOT_CLEARANCE'}
    for r in read(root/'personal_guided_provider_notes.json',{}).get('rows',[]):
        if permitted.get(r.get('provider'))==r.get('status') and r.get('summary'):
            add(r,r['provider'],r.get('observed_on'),r.get('source'),r['summary'],r['status'])
    for r in read(root/'building_age_observations_current.json',{}).get('rows',[]):
        if r.get('status') in {'REPORTED_YEAR_NOT_CERTIFIED','CONFLICTING_REPORTED_YEARS_NOT_CERTIFIED','SCHEME_REGISTRATION_NOT_BUILD_YEAR','VISUAL_SUPPORT_ONLY_NOT_EXACT_YEAR','CERTIFICATE_RECORD_NOT_BUILD_YEAR'}:
            add(r,r.get('provider'),r.get('observed_on'),r.get('source'),r.get('summary'),r.get('status'))
    db = root/'search_twice_weekly/listing_history.sqlite'
    if db.exists():
        with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=10)) as c:
            if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='monitor_supplementary_provider_evidence'").fetchone():
                for p in owner_price_history(c).values():
                    add({'address':p['matched_address']},'DropBee',p['observed_on'],p['source'],
                        {**p['summary'],'provenance':p['provenance']},p.get('status',OWNER_PRICE_STATUS))
    return out

def render_catalog(items,E):
    return '<details><summary>Free provider coverage and guided checks (on-demand, no automatic bulk queries)</summary><ul>'+''.join(
        '<li><b>'+E(p['name'])+'</b> · '+E(p['status'])+' · '+E(p['action'])+
        (' <a href="'+E(p['url'])+'">Provider</a>' if p.get('url') else '')+'</li>' for p in items)+'</ul></details>'

def render_evidence(items,E,citation):
    if not items:
        return ''
    return '<details><summary>Supplementary free-provider evidence — historical, not clearance</summary><ul>'+''.join(
        '<li><b>'+E(r['provider'])+'</b> · '+E(r['observed_on'])+' · '+E(r['status'])+' · '+E(r['summary'])+' · '+citation(r['source'])+'</li>'
        for r in items)+'</ul></details>'

BASES={'propradar':'https://api.propradar.com.au/v1','mapview':'https://api.mapview.ai/v1'}
KEYS={'propradar':('PROPRADAR_API_KEY','PROPRADAR_KEY'),'mapview':('MAPVIEW_API_KEY','MAPVIEW_KEY')}
class Blocked(Exception): pass

def api(provider,path,params=None):
    if provider=='propradar':
        raise Blocked('TIME_LIMITED_TRIAL_DISABLED_USE_BROWSER')
    key=next((os.environ.get(k) for k in KEYS[provider] if os.environ.get(k)),None)
    if not key:
        raise Blocked('NEEDS_FREE_API_KEY')
    header={'X-API-Key':key} if provider=='propradar' else {'Authorization':'Bearer '+key}
    url=BASES[provider]+path+('?' + urlencode(params) if params else '')
    try:
        with urlopen(Request(url,headers={**header,'Accept':'application/json'}),timeout=15) as response:
            return json.loads(response.read(2_000_000))
    except HTTPError as e:
        raise Blocked('HTTP_'+str(e.code)) from None
    except (URLError,TimeoutError,ValueError) as e:
        raise Blocked(type(e).__name__) from None

def usage(provider):
    if provider=='propradar':
        raise Blocked('TIME_LIMITED_TRIAL_DISABLED_USE_BROWSER')
    u=api(provider,'/usage')
    d=u.get('data',{});p=d.get('plan',{})
    if p.get('code')!='free' or p.get('overage') is not False or not isinstance(d.get('remaining'),int):
        raise Blocked('FREE_NO_OVERAGE_PLAN_NOT_CONFIRMED')
    return d['remaining']

def exact(a,b):
    # Provider may punctuate state and postcode differently. Never drop a unit or street number.
    def norm(x):
        return address_key(re.sub(r',\s*NSW\s*,?\s*(\d{4})$',r' NSW \1',str(x),flags=re.I))
    def postcode(x):
        m=re.search(r'\b(\d{4})\s*$',str(x))
        return m.group(1) if m else None
    return bool(postcode(a) and postcode(a)==postcode(b) and norm(a)==norm(b))

def propradar(address):
    raise Blocked('TIME_LIMITED_TRIAL_DISABLED_USE_BROWSER')

def mapview(address,lat,lon):
    if not (-44<=lat<=-9 and 112<=lon<=154):
        raise Blocked('INVALID_AUSTRALIAN_COORDINATES')
    if usage('mapview')<6:
        raise Blocked('INSUFFICIENT_FREE_CREDITS')
    d=api('mapview','/addresses/suggest',{'q':address})
    matches=[r for r in d.get('data',[]) if exact(address,r.get('text','')) and r.get('placeId')]
    if len(matches)!=1:
        raise Blocked('EXACT_DWELLING_NOT_UNIQUE')
    m=matches[0]
    r=api('mapview','/must-knows',{'lat':lat,'lng':lon,'state':'NSW','address':address,'placeId':m['placeId']})
    if not isinstance(r.get('data'),dict):
        raise Blocked('UNEXPECTED_RESPONSE')
    return {'attribution':'MapView','source':'https://mapview.ai/','status':'SUPPLEMENTARY_NOT_COUNCIL_OR_TITLE_CLEARANCE',
            'address_match':m['text'],'official_coordinate_supplied':[lat,lon],'record':r}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--provider',choices=BASES)
    p.add_argument('--address')
    p.add_argument('--lat',type=float)
    p.add_argument('--lon',type=float)
    p.add_argument('--official-point-confirmed',action='store_true')
    args=p.parse_args()
    if not args.provider:
        print(json.dumps(catalog(),indent=2));return 0
    try:
        if not args.address:
            result={'status':'FREE_PLAN_CONFIRMED','remaining':usage(args.provider)}
        elif args.provider=='propradar':
            result=propradar(args.address)
        else:
            if not args.official_point_confirmed or args.lat is None or args.lon is None:
                raise Blocked('EXACT_OFFICIAL_POINT_REQUIRED')
            result=mapview(args.address,args.lat,args.lon)
        print(json.dumps(result,indent=2));return 0
    except Blocked as e:
        print(json.dumps({'provider':args.provider,'status':str(e)}));return 2

if __name__=='__main__':
    raise SystemExit(main())
