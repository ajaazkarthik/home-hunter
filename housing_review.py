"""On-demand family home intake. Historical snapshots remain reproducible."""
import argparse
from collections import Counter
import datetime
import fcntl
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
from urllib.parse import urlencode
import uuid

from condition_checks import CHECKS, ORDERS, scan_document
from housing_sources import EvidenceIndex, official_checks, today
from price_history import history, label_sale, render_history
from sale_archive import lookup as lookup_sales
from listing_facts import link_key, price_parse


def fact_cache_days():
    """Days an address fact (official checks, school and crime maps) is reused before it is fetched again (config.json)."""
    try:
        return int(json.loads((Path(__file__).resolve().parent/'config.json').read_text()).get('fact_cache_days',30))
    except (OSError,ValueError,TypeError):
        return 30


def fresh(date,days=None,now=None):
    """True when an ISO date is within the reuse window. The advertised guide is never cached (it comes from each intake)."""
    try:
        age=(datetime.date.fromisoformat(now or today())-datetime.date.fromisoformat(str(date)[:10])).days
    except ValueError:
        return False
    return 0<=age<=(fact_cache_days() if days is None else days)
from listing_intake import ADDRESS_LINE, listing_fields, read_input, text_rows
import market_context
import free_provider_review

ROOT=Path(__file__).resolve().parent
CATEGORY={'house':'house','detached house':'house','townhouse':'townhouse','villa':'townhouse',
          'duplex':'townhouse','duplex/semi-detached':'townhouse','semi-detached':'townhouse',
          'apartment':'apartment','unit':'apartment','flat':'apartment','apartment/unit':'apartment'}
OTHER_CHECKS={
    'availability':'Confirm current availability, price, campaign terms, occupancy and vacant possession.',
    'title':'Verify exact lot, plan, tenure, easements, covenants and legal layout against the contract.',
    'flood':'Obtain subject and common-property council flood, overland-flow and drainage evidence.',
    'bushfire':'Check council bushfire mapping, site conditions and insurability.',
    'commute':'Check both weekday directions to the actual office, including walking, waiting and school drop-off.',
    'station':'Walk the route to the nearest station and check the service to Parramatta.',
    'school_catchment':'Verify catchment for the child’s grade, enrolment and walking route.',
    'crime':'Review dated suburb rates and mapped local contours separately.',
    'parks':'Check safe pedestrian access, crossings, parks and daily amenities.',
    'ownership_fees':'Verify council, water, insurance, maintenance, strata and special levies with dated documents.',
    'last_sale':'Compare recent settled sales by dwelling type, layout, condition and title.',
    'finance':'Review insurance terms, total purchase costs, finance and contract with appropriate professionals.'
}


def valid_date(value):
    return datetime.date.fromisoformat(str(value)[:10]).isoformat()


def connect(path):
    db=sqlite3.connect(path,timeout=30)
    if str(path)!=':memory:':os.chmod(path,0o600)
    db.execute('CREATE TABLE IF NOT EXISTS observations (digest TEXT PRIMARY KEY, payload TEXT NOT NULL)')
    return db


def save(db,entries):
    with db:
        for entry in entries:
            value=json.dumps(entry,sort_keys=True,ensure_ascii=False)
            db.execute('INSERT OR IGNORE INTO observations VALUES (?,?)',(hashlib.sha256(value.encode()).hexdigest(),value))


def load_entry(index,entry):
    if entry['kind']=='fact':
        index.add(entry['record'],entry['source'],entry['date'])
    else:
        index.note(entry['address'],**entry['record'])


def admit(index,raw):
    fields=listing_fields(raw)
    if fields.get('observed_on'):
        try:
            if valid_date(fields['observed_on'])>today():
                return None,fields,'Original observation date is in the future'
        except ValueError:
            return None,fields,'Provide a valid ISO observation date'
    a=fields.get('address')
    url=link_key(fields.get('url'))
    by_url=index.links.get(url,set())
    if a and (not isinstance(a,str) or re.search(r'address (?:available )?on request',a,re.I)):
        return None,fields,'Exact dwelling address required'
    k=index.key(a) if a else ''
    if len(by_url)>1 or (k and by_url and k not in by_url):
        return None,fields,'Conflicting address and link; verify the exact unit'
    if by_url and not k:
        k=next(iter(by_url))
        fields['address']=index.facts[k][-1]['address']
    if not k or (k not in index.facts and not ADDRESS_LINE.fullmatch(str(a))):
        return None,fields,'Supply the visible address and suburb, listing card or search-results export'
    return k,fields,''


def usable(field,value):
    if field=='layout':
        return bool(value and any(n is not None for n in value))
    return value not in (None,'',[],{}) and str(value).lower() not in ('unknown','unverified')


def finding_id(note):
    signature=json.dumps([note['check'],note['source'],note['date'],note['summary']],sort_keys=True,ensure_ascii=False)
    return hashlib.sha256(signature.encode()).hexdigest()[:20]


def screen(index,key,age=None):
    facts=sorted(index.facts[key],key=lambda r:r['date'])
    fields={}
    conflicts=[]
    for r in facts:
        for k in ('address','url','type','price','availability','year','layout','commute'):
            value=r.get(k)
            if not usable(k,value):
                continue
            if k=='availability' and re.search(r'UNKNOWN|UNVERIFIED|NOT_AGENT|NOT_CONFIRMED',str(value),re.I) and k in fields:
                continue
            prev=fields.get(k)
            # Multiple observations of a guide on the latest day warrant reconciliation.
            if k=='price' and prev and prev['date']==r['date'] and price_parse(value)['amounts_aud']!=price_parse(prev['value'])['amounts_aud']:
                conflicts.append((r['date'],'Conflicting same-day advertised guides'))
            fields[k]=dict(value=value,date=r['date'],source=r['source'])
    if age and age['status'] in ('CONFIRMED','REPORTED') and age.get('year'):
        evidence=next((r for r in age['observations'] if r.get('year')==age['year'] and r.get('level') in ('confirmed','reported')),None)
        if evidence and (age['status']=='CONFIRMED' or 'year' not in fields):
            fields['year']=dict(value=age['year'],date=evidence['observed_on'],source=evidence['reference'],qualification=age['status'])
    def val(k,default=None):
        return fields.get(k,{}).get('value',default)
    notes=[dict(n) for n in index.notes[key]]
    # Marketing text is only an indication to inspect, including any negation.
    for fact in facts:
        description=fact.get('full_card_text') or ''
        for check,(_,pattern,_,_) in CHECKS.items():
            if match:=re.search(pattern,description,re.I):
                excerpt=' '.join(description[max(0,match.start()-55):match.end()+85].split())
                note=dict(check=check,summary='Listing wording needs verification: '+excerpt,source=fact['source'],date=fact['date'],severity='review')
                if note not in notes:notes.append(note)
    addr=val('address')
    locality=re.sub(r'\s+(?:NSW\s+)?\d{4}$','',addr.split(',')[-1].strip(),flags=re.I).casefold()
    if c:=index.crime.get(locality):
        notes.append(dict(check='crime',summary=c,source=c['source'],date=c['period'][-10:],severity='evidence'))
    # An unresolved finding never expires because a different source was refreshed.
    resolved={n.get('resolves') for n in notes if n.get('severity')=='resolution'}
    for n in notes:
        if n['severity']=='hold':
            n['finding_id']=finding_id(n)
            if n['finding_id'] in resolved:
                n['severity']='resolved history'
    blockers=list(dict.fromkeys(str(n['summary']) for n in notes if n['severity']=='hold'))
    for n in notes:
        if n['check']=='commute' and isinstance(n['summary'],dict) and n['summary'].get('minutes'):
            if n['date']>=fields.get('commute',{}).get('date',''):
                fields['commute']=dict(value=n['summary']['minutes'],date=n['date'],source=n['source'])
    for day,msg in conflicts:
        if day==fields.get('price',{}).get('date') and msg not in blockers:
            blockers.append(msg)
    p=price_parse(val('price')); category=CATEGORY.get(str(val('type','')).casefold())
    pol=index.policy.get(category,{})
    layout=val('layout',[None,None,None])
    def fit(cap,minimum):
        failed=[]; missing=[]
        if not category:missing.append('dwelling type')
        elif pol.get('enabled') is False:failed.append('dwelling type excluded from current search')
        if p['lower_aud'] and cap and p['lower_aud']>cap:
            failed.append('guide exceeds cap')
        elif not p['upper_limit_known_from_ad']:
            missing.append('bounded advertised price')
        elif cap and p['upper_aud']>cap:
            failed.append('guide upper end exceeds cap')
        for value,limit,name in zip(layout,minimum,['bedrooms','bathrooms','parking']):
            if value is None:missing.append(name)
            elif value<limit:failed.append(name+' below minimum')
        # Age is a preference and is assessed separately, not an admission failure.
        if val('commute') and pol:
            if max(val('commute'))>pol['journey_minutes_each_way']:failed.append('planned commute exceeds limit')
        else:missing.append('two-way planned commute')
        return dict(result='OUTSIDE' if failed else 'PENDING' if missing else 'WITHIN SCREEN',failed=failed,missing=missing)
    strict=fit(pol.get('cap'),pol.get('min_layout',[3,1,1]))
    negotiation=fit(index.overlay['advertised_search_ceiling_aud'],index.overlay['min_layout'])
    if p['lower_aud'] and p['upper_aud'] and p['lower_aud']<=index.overlay['advertised_search_ceiling_aud']<p['upper_aud'] and index.overlay['include_negotiation_queue_for_ranges_over_cap']:
        negotiation['result']='RANGE OVER CEILING — WATCH' if negotiation['failed']==['guide upper end exceeds cap'] else negotiation['result']
    negotiation['target_price_aud']=index.overlay['target_purchase_price_aud']
    if p['investment_only']:blockers.append('Vacant possession needs verification')
    status=str(val('availability',''))
    inactive=bool(re.search(r'\bsold\b|under[_ ](?:offer|contract)|withdrawn|off.market',status,re.I))
    if inactive:blockers.insert(0,'Availability recorded as '+status)
    if not inactive and not status:status='Availability unconfirmed'
    pending=[]
    for k,(title,_,action,ref) in CHECKS.items():
        relevant=[n for n in notes if n['check']==k]
        state='Documented hold' if any(n['severity']=='hold' for n in relevant) else 'Evidence to review' if relevant else 'Evidence needed'
        pending.append(dict(check=k,title=title,status=state,action=action,guidance=ref))
    for k,action in OTHER_CHECKS.items():
        pending.append(dict(check=k,title=k.replace('_',' ').capitalize(),
                            status='Evidence to review' if any(n['check']==k for n in notes) or (k in fields) else 'Evidence needed',action=action))
    price_date=fields.get('price',{}).get('date')
    stale=not price_date or (datetime.date.fromisoformat(today())-datetime.date.fromisoformat(price_date)).days>14
    reviews=[str(n['summary']) for n in notes if n['severity']=='review' and n['check'] in ('structure','moisture','disputes','targeted_note','prior screening')]
    if age and age['status']=='CONFLICT':reviews.append('Conflicting construction years; resolve before relying on age.')
    if pol.get('construction_year_min'):
        if not str(val('year')).isdigit():reviews.append('Construction year unknown; retain for value review, verify before purchase.')
        elif int(val('year'))<pol['construction_year_min']:reviews.append('Reported older than preferred construction year; conditional value review.')
    if inactive:decision='Inactive / recheck campaign'
    elif blockers:decision='Hold — material evidence or conflict'
    elif strict['result']=='OUTSIDE':decision='Outside strict screen'
    elif reviews:decision='Review flagged evidence'
    elif stale:decision='Recheck advertised price'
    else:decision='Further evidence required'
    return dict(address=addr,decision=decision,strict=strict,negotiation=negotiation,category=category,
                policy=pol,guide=p,guide_stale=stale,availability=status,fields=fields,blockers=blockers,
                notes=notes,checks=pending,review_flags=list(dict.fromkeys(reviews)),purchase_cleared=False)


def reconcile(index,rows,db,live=True,document=None,scope='dwelling',doc_date=None,source='Owner submission',live_limit=15,incremental=False):
    for raw, in db.execute('SELECT payload FROM observations ORDER BY rowid'):
        load_entry(index,json.loads(raw))
    known=set(index.facts)
    entries=[]; result=[]
    # Resolve address-bearing inputs first so an adjacent link can match the same batch.
    claims={}
    for raw in rows:
        f=listing_fields(raw)
        if f.get('url') and isinstance(f.get('address'),str):
            claims.setdefault(link_key(f['url']),set()).add(index.key(f['address']))
    ambiguous_links={url for url,addresses in claims.items() if url and len(addresses)>1}
    for raw in sorted(rows,key=lambda x:not x.get('address')):
        k,f,_=admit(index,raw)
        if not k or link_key(f.get('url')) in ambiguous_links:continue
        date=valid_date(f.pop('observed_on',None) or today())
        if date>today():raise ValueError('Future observation date')
        entry=dict(kind='fact',record=f,source=raw.get('_input_file') or source,date=date)
        load_entry(index,entry);entries.append(entry)
    seen={}
    for num,raw in enumerate(rows,1):
        k,f,reason=admit(index,raw)
        if link_key(f.get('url')) in ambiguous_links:
            k=None;reason='One link was supplied for multiple different addresses; confirm each listing'
        disposition='unresolved' if not k else 'duplicate' if k in seen else 'matched' if k in known else 'new'
        result.append(dict(number=num,input=raw.get('address') or raw.get('url') or raw.get('raw') or str(raw),
                           disposition=disposition,key=k,reason=reason,duplicate_of=seen.get(k)))
        if k:seen.setdefault(k,num)
    if document and (len(rows)!=1 or len(seen)!=1):
        raise ValueError('Attach documents to one exact property at a time')
    for raw,r in zip(rows,result):
        if not r['key']:
            continue
        for item in raw.get('findings',[]):
            status=item.get('status')
            if status not in ('documented issue','scope-limited negative','conflicting','review required','verified rectification'):
                raise ValueError('Invalid reviewed finding status')
            if item.get('check') not in {*CHECKS,*OTHER_CHECKS} or not all(str(item.get(n) or '').strip() for n in ('source','date','scope','reference','summary')):
                raise ValueError('Reviewed findings need check, source, date, scope, reference and summary')
            if item['scope'] not in ('dwelling','building','scheme') or valid_date(item['date'])>today():
                raise ValueError('Invalid finding scope or date')
            note=dict(check=item['check'],summary=f"{status} ({item['scope']}) — {item['summary']}",
                      source=f"{item['source']} · {item['reference']}",date=valid_date(item['date']),scope=item['scope'],
                      severity='hold' if status in ('documented issue','conflicting') else 'review')
            if status=='verified rectification':
                prior=next((n for n in index.notes[r['key']] if n['severity']=='hold' and finding_id(n)==item.get('resolves')),None)
                if not prior or prior['check']!=note['check'] or prior.get('scope','dwelling')!=note['scope'] or note['date']<=prior['date']:
                    raise ValueError('Rectification must cite a prior exact-property finding ID, matching check and later dated evidence')
                note.update(severity='resolution',resolves=item['resolves'])
            entry=dict(kind='note',address=index.facts[r['key']][-1]['address'],record=note)
            if note not in index.notes[r['key']]:
                entries.append(entry);load_entry(index,entry)
    for ordinal,k in enumerate(seen):
        addr=index.facts[k][-1]['address']
        def store_note(note):
            entry=dict(kind='note',address=addr,record=note)
            if note not in index.notes[k]:
                entries.append(entry);load_entry(index,entry)
        if document:
            for path in document:
                info=scan_document(path,scope,valid_date(doc_date or today()))
                base=dict(source=info['document']+' · SHA256 '+info['sha256'],date=info['date'],severity='review')
                store_note(dict(**base,check='document',summary={k:v for k,v in info.items() if k!='mentions'}))
                for m in info['mentions']:
                    store_note(dict(**base,check=m['check'],summary=f"{scope}, p{m['page']}: {m['excerpt']} [mention requires review]"))
        if live and not incremental and ordinal<live_limit:
            recent={n['check'] for n in index.notes[k] if fresh(n['date']) and n['severity'] not in ('unavailable',) and n['check'] in ('parcel','commute','flood','bushfire','station')}
            if len(recent)<5:
                for note in official_checks(addr):store_note(note)
        elif live and not incremental:
            index.note(addr,'official refresh',f'Deferred after the {live_limit}-dwelling service limit; select this dwelling separately.','Intake',today(),'unavailable')
    if live:
        points=[]
        # School and crime matches come from dated local archives; reuse them while the archive is unchanged and in the window.
        spatial_days=fact_cache_days()
        for k in list(seen)[:live_limit]:
            records=sorted(index.notes[k],key=lambda n:n['date'],reverse=True)
            point=next((n['summary'] for n in records if n['check']=='parcel' and isinstance(n['summary'],dict)
                        and n['summary'].get('verification','').startswith('ADDRESS_POINT_MATCHED')
                        and n['summary'].get('lat') and n['summary'].get('lon')),None)
            have={n['check'] for n in records if n['check'] in ('school_catchment','crime_hotspots') and fresh(n['date'],spatial_days)}
            if point and len(have)<2 and not any(n['check']=='spatial refresh' and fresh(n['date'],7) for n in records):
                points.append(dict(address=index.facts[k][-1]['address'],lat=point['lat'],lon=point['lon']))
        if points:
            try:
                proc=subprocess.run([str(index.root/'.venv_spatial/bin/python'),str(index.root/'housing_spatial.py')],
                                    input=json.dumps(points),capture_output=True,text=True,check=True,timeout=max(120,len(points)*2))
                spatial=json.loads(proc.stdout)
            except (OSError,subprocess.SubprocessError,ValueError) as exc:
                spatial={p['address']:[dict(check='spatial refresh',summary='School and crime map lookup unavailable: '+type(exc).__name__,
                                     source='NSW local spatial archives',date=today(),severity='unavailable')] for p in points}
            for address,notes in spatial.items():
                for note in notes:
                    if note not in index.notes[index.key(address)]:
                        entry=dict(kind='note',address=address,record=note)
                        entries.append(entry);load_entry(index,entry)
    import building_age
    persistent=bool(db.execute('PRAGMA database_list').fetchone()[2])
    ages=building_age.snapshot(index,seen)
    age_queue={'complete':all(a['complete'] for a in ages.values()),'counts':{}}
    dossiers={k:screen(index,k,ages.get(k)) for k in seen}
    for k,dossier in dossiers.items():
        if k in ages:dossier['building_age']=ages[k]
    if incremental:
        from property_incremental import campaign_history
        for raw,r in zip(rows,result):
            if r['key'] and raw.get('listing_id'):
                d=dossiers[r['key']]
                d.setdefault('campaigns',[]).append(dict(listing_id=str(raw['listing_id']),url=raw.get('url'),lane=raw.get('work_lane'),advertised_price=raw.get('price'),land_m2=raw.get('land_m2'),floor_m2=raw.get('floor_m2'),observations=campaign_history(raw['listing_id'])))
    # Public government valuation data, only on live incremental reviews, once per
    # dwelling/source-year. Never trigger external lookups in offline replay.
    if live and incremental and persistent and index.root.resolve()==ROOT.resolve():
        import official_outgoings
        if official_outgoings.current_tariff():
            official_outgoings.fetch_pilot(list(dossiers.values()),limit=None,group_size=25,include_fee_cases=False)
    # Same cache-first site context used by the standalone MCP. New live
    # dwelling/point/field only; leave sold and under-offer campaigns untouched.
    if live and persistent and index.root.resolve()==ROOT.resolve():
        import official_site_context
        candidates=list(dossiers.values()) if incremental else list(dossiers.values())[:live_limit]
        site_receipt=official_site_context.enrich_new(candidates)
        print('OFFICIAL_SITE_CONTEXT',site_receipt,flush=True)
        import official_extra_context
        print('OFFICIAL_EXTRA_CONTEXT',official_extra_context.enrich_new(candidates),flush=True)
    archived=lookup_sales(index,seen,db)
    free_evidence=free_provider_review.evidence(index)
    for key,dossier in dossiers.items():
        dossier['free_provider_evidence']=free_evidence.get(key,[])
        dossier['price_history']=history(index,key,index.facts[key],archived[key])
        from price_movement import assess as price_movements
        dossier['price_movement_counts']=price_movements(dossier)
        try:
            dossier['market']=market_context.build(dossier,index.facts[key])
        except Exception as exc:
            dossier['market']=dict(error='Market context unavailable: '+type(exc).__name__,missing=[])
    import opportunity_review,nearby_hotspots,buyer_rules
    if persistent and index.root.resolve()==ROOT.resolve():nearby_hotspots.attach(list(dossiers.values()))
    external=opportunity_review.load_external(index.root)
    for key,dossier in dossiers.items():
        dossier['external_guide_evidence']=external.get(key,[])
        buyer_rules.annotate(dossier)
        dossier['opportunity']=q=opportunity_review.assess(dossier)
        buyer_rules.protect(dossier)
        m=dossier.get('market') or {}
        m.setdefault('independent_market_rows',[]).extend([
            dict(label='Opportunity rank / verification',value=q['lane']+' · score '+str(q['score'])+' · '+'; '.join(q['verification']),source='Current owner screening policy'),
            dict(label='Street crime — 200m high-density contours',value=q['street_crime']+' · '+('; '.join(k+' '+str(v)+'m' for k,v in q['nearby'].get('distances_m',{}).items()) or ('No high-density contour within 200m' if q['nearby'].get('status')=='CHECKED' else 'Nearby coverage unknown'))+' · '+str(q['nearby'].get('location_scope','')),source=q['nearby'].get('source','BOCSAR cached point notes')),
            dict(label='Price-history verification',value=q['price_verification_status']+' · '+('; '.join(str(x.get('earlier_guide') or x.get('summary') or '')+' ('+str(x.get('source',''))+')' for x in q['external_guide_evidence']) or 'No supplementary guide evidence'),source='Local campaign ledger / cited public caches')])
    dossiers=dict(sorted(dossiers.items(),key=lambda pair:buyer_rules.sortkey(pair[1])))
    save(db,entries)
    return dict(date=today(),live_requested=live,counts=dict(Counter(r['disposition'] for r in result)),inputs=result,dossiers=dossiers,
                suburb_level=[] if incremental else suburb_level(index,rows,result),incremental=incremental,inventory_run=rows[0].get('search_run') if incremental and rows else None,free_provider_catalog=free_provider_review.catalog(index.root),building_age_queue=age_queue)


ADDRESS_ONLY_CHECKS=[('nearest station','TfNSW GTFS station list; needs the NSW address point'),
                     ('schools','NSW catchment archive (housing_spatial); needs the NSW address point'),
                     ('flood','hazard_rail flood overlays; needs the NSW address point'),
                     ('bushfire','hazard_rail bushfire prone land; needs the NSW address point'),
                     ('two-way commute from the exact address','TfNSW trip planner via commute_official; needs the NSW address point'),
                     ('own sale history','framework PSI archive and NSW VG mirror; needs street, number and unit'),
                     ('parcel, zoning and title','nsw_official_parcels and cadastre; needs the NSW address point')]


def suburb_level(index,rows,result,owner_scope=None):
    """Priced listings that cannot be keyed to one dwelling (no street address on REA) are not dropped:
    each gets every suburb-level check the framework holds (suburb same-type sales, worth check, BOCSAR crime,
    suburb travel time, negotiation room) and lists each address-based check as not found, with where it was looked for.
    Nothing is stored in the intake database, because the evidence index is keyed to exact dwellings."""
    scope=owner_scope or dict(cap=1_000_000,layout=(3,1,1),minutes=90)
    out=[]
    for raw,r in zip(rows,result):
        if r['key'] or r['disposition']!='unresolved':continue
        f=listing_fields(raw)
        a=f.get('address') if isinstance(f.get('address'),str) else ''
        suburb=market_context.suburb_of(a) if a else ''
        g=price_parse(f.get('price'))
        if not suburb or not g['lower_aud']:continue
        date=str(f.get('observed_on') or today())[:10]
        src=raw.get('_input_file') or 'Owner submission'
        category=CATEGORY.get(str(f.get('type','')).casefold())
        fields={k:dict(value=f[k],date=date,source=src) for k in ('url','type','price','layout') if usable(k,f.get(k))}
        guides=[dict(date=o['seen_at'][:10],low=o.get('price_low'),high=o.get('price_high'),raw=o.get('price_text'))
                for o in raw.get('price_observations') or [] if o.get('seen_at')] or [dict(date=date,low=g['lower_aud'],high=g['upper_aud'],raw=f.get('price'))]
        pseudo=dict(address='Suburb only, '+suburb,category=category,guide=g,fields=fields,notes=[],
                    price_history=dict(guides=guides,sales=[]))
        try:
            m=market_context.build(pseudo,[dict(full_card_text=raw.get('full_card_text') or '',date=date)])
        except Exception as exc:
            m=dict(error='Market context unavailable: '+type(exc).__name__,missing=[])
        if raw.get('first_seen') and m.get('days_on_market',{}).get('basis','').startswith('at least'):
            since=raw['first_seen'][:10]
            m['days_on_market']=dict(days=(datetime.date.fromisoformat(today())-datetime.date.fromisoformat(since)).days,since=since,
                                     basis='at least: first seen by the twice-weekly search')
        m['missing']=[x for x in m.get('missing',[]) if x['field'] not in ('own sale history','nearest station','schools','two-way commute from the exact address')]
        m['missing']+=[dict(field=k,looked=w) for k,w in ADDRESS_ONLY_CHECKS]
        layout=f.get('layout') or [None,None,None]
        travel=(m.get('suburb_travel') or {}).get('minutes_one_way')
        failed=[];missing=[]
        if (g['upper_aud'] or g['lower_aud'])>scope['cap']:failed.append('guide above $'+format(scope['cap'],','))
        for v,n,name in zip(layout,scope['layout'],['bedrooms','bathrooms','parking']):
            if v is None:missing.append(name)
            elif v<n:failed.append(name+' below minimum')
        if travel is None:missing.append('travel time')
        elif travel>scope['minutes']:failed.append('suburb travel over 90 min')
        crime=m.get('crime') or {}
        result_text='OUTSIDE' if failed else 'PENDING' if missing else 'WITHIN ON SUBURB-LEVEL CHECKS'
        out.append(dict(number=r['number'],listing=a,url=f.get('url'),suburb=suburb,category=category,guide=g,layout=layout,
                        reason=r['reason'],owner_scope=dict(result=result_text,failed=failed,missing=missing,
                        note='Exact address unknown: travel time, station, schools, flood, bushfire and title need the address from the agent.'),
                        crime_vs_nsw_pct=crime.get('vs_nsw_pct'),market=m))
    return out


def escape(value):
    if isinstance(value,(list,dict)):value=json.dumps(value,ensure_ascii=False)
    return html.escape(str(value),quote=True)


def render(report,base=None):
    def citation(value):
        label=html.escape(str(value),quote=True)
        if str(value).startswith('https://'):
            return f'<a href="{label}">Source</a>'
        path=ROOT/str(value)
        if base and not Path(str(value)).is_absolute() and path.resolve().is_relative_to(ROOT) and path.is_file():
            return f'<a href="{escape(os.path.relpath(path,base))}">{label}</a>'
        return label
    E=escape
    pieces=['<!doctype html><html lang="en-AU"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Family home review</title><style>body{font:16px/1.5 system-ui;color:#182e38;max-width:1120px;margin:32px auto;padding:0 16px}table{border-collapse:collapse;width:100%}td,th{padding:8px;text-align:left;vertical-align:top;border-bottom:1px solid #ddd}th{background:#edf3f3}details,article{margin:1em 0}small{color:#455a65}a{color:#065b80}summary{cursor:pointer;font-weight:600}li{margin:.4em 0}.scroll{overflow:auto}</style><h1>Family home review</h1>']
    pieces.append(f"<p>{E(report['date'])} · {len(report['inputs'])} submitted · "+' · '.join(f'{v} {E(k)}' for k,v in report['counts'].items())+'</p>')
    pieces.append('<p>'+('Targeted official lookups enabled.' if report['live_requested'] else 'Saved evidence and submitted material. Live lookups disabled for this run.')+' All homes require further verification before purchase.</p>')
    if report.get('building_age_queue'):
        aq=report['building_age_queue']
        pieces.append('<p><b>Building age:</b> existing evidence only. Dedicated age research paused by owner; missing age remains unknown and does not require additional source searches.</p>')
    if report.get('incremental'):
        pieces.append('<p><b>Shared inventory baseline:</b> numeric displayed guide, usable address, 3/1/1, lower guide within $1M and existing crime threshold. Higher price range, exact commute, stricter preferences and safety holds are separately flagged; not purchase clearance.</p>')
    pieces.append('<p>Strict fit uses your dwelling-specific budget, 3/1/1 minimum and planned commute. Age is a preference, not a rejection. Negotiation fit uses the $1 million ceiling. Documented holds apply to both. Missing history and age are verification items.</p>')
    pieces.append('<p>Preferred $800,000 · absolute limit $1,000,000 · priced auctions included · captured '+E(report.get('inventory_run') or report.get('date'))+'</p>')
    import opportunity_review
    pieces.append(opportunity_review.render(report, E))
    pieces.append(free_provider_review.render_catalog(report.get('free_provider_catalog',[]),E))
    histories=[d['price_history'] for d in report['dossiers'].values()]
    known_guides=sum(any(g['low'] is not None for g in h['guides']) for h in histories)
    known_sales=sum(bool(h['latest_sale'] and h['latest_sale']['amount'] and not h['latest_sale_conflict'] and not h['chronology_unresolved']) for h in histories)
    settlements=sum(h['latest_settlement'] is not None for h in histories)
    pieces.append(f'<p><b>Price-history coverage for {len(histories)} distinct homes</b> · {known_guides} with a numeric guide observation · {known_sales} with a usable latest sale amount · {settlements} with a recorded settlement.</p>')
    pieces.append('<label>Filter properties <input type="search" id="lookup" placeholder="Address, suburb or finding"></label>')
    pieces.append('<div class="scroll"><table id="comparison"><tr><th>Property</th><th>Guide</th><th>Latest evidenced sale</th><th>Strict / negotiation fit</th><th>Market and value</th><th>Decision and decisive evidence</th></tr>')
    import buyer_rules
    for r in sorted(report['inputs'],key=lambda row:buyer_rules.sortkey(report['dossiers'].get(row.get('key'),{}))):
        if report.get('incremental') and r['disposition']=='duplicate':continue
        d=report['dossiers'].get(r['key'])
        if not d:
            pieces.append(f"<tr><td>{E(r['input'])}</td><td>—</td><td>—</td><td>Unresolved</td><td>—</td><td>{E(r['reason'])}</td></tr>");continue
        ident=r['duplicate_of'] or r['number']
        issues=d['blockers']+d['strict']['failed']+d['review_flags'][:2]
        pieces.append(f"<tr><td><a href='#home-{ident}'>{E(d['address'])}</a><br><small>{E(r['disposition'])}</small></td><td>{E(d['guide']['raw'] or 'Unknown')}<br><small>{E(d['fields'].get('price',{}).get('date',''))} {'· recheck' if d['guide_stale'] else ''}</small></td><td>{E(label_sale(d['price_history']))}</td><td>{E(d['strict']['result'])} / {E(d['negotiation']['result'])}</td><td>{E(market_context.summary_line(d.get('market') or {}))}</td><td>{E(d['decision'])}<br>{E(' · '.join(issues))}</td></tr>")
    pieces.append('</table></div>')
    sl=report.get('suburb_level') or []
    if sl:
        within=sum(x['owner_scope']['result'].startswith('WITHIN') for x in sl)
        pieces.append(f"<h2 id='suburb-level'>Priced listings without an exact address ({len(sl)})</h2><p>REA shows no street address for these, so the framework cannot key them to one dwelling. They are kept, with every suburb-level check: same-type suburb sales, worth check, crime, suburb travel time and negotiation room. {within} fit $1M, 3/1/1 and 90 minutes on suburb-level checks. Station, schools, flood, bushfire, exact travel time, own sale history and title need the address from the agent.</p>")
        pieces.append("<div class='scroll'><table id='suburb-level-table'><tr><th>Listing</th><th>Guide</th><th>Layout</th><th>Your limits (suburb level)</th><th>Market and value</th><th>Crime vs NSW</th></tr>")
        for x in sl:
            lay='/'.join('?' if v is None else str(v) for v in x['layout'])
            sc=x['owner_scope']
            pieces.append(f"<tr><td>{E(x['listing'])}<br><small>{E(x['category'] or 'type not shown')}</small></td><td>{E(x['guide']['raw'] or '')}</td><td>{E(lay)}</td><td>{E(sc['result'])}<br><small>{E(', '.join(sc['failed']+(['awaiting '+', '.join(sc['missing'])] if sc['missing'] else [])))}</small></td><td>{E(market_context.summary_line(x['market']))}</td><td>{E('' if x['crime_vs_nsw_pct'] is None else format(x['crime_vs_nsw_pct'],'+.0f')+'%')}</td></tr>")
        pieces.append('</table></div>')
        for x in sl:
            pieces.append(f"<details><summary>{E(x['listing'])} · {E(x['guide']['raw'] or '')}</summary>")
            if not x['market'].get('error'):pieces.append(market_context.render(x['market'],E))
            pieces.append('</details>')
    for r in report['inputs']:
        if not r['key'] or r['duplicate_of']:continue
        d=report['dossiers'][r['key']]
        pieces.append(f"<article id='home-{r['number']}'><h2>{E(d['address'])}</h2><p>{E(d['decision'])}. {E(d['availability'])}.</p>")
        for label,fit in [('Strict fit',d['strict']),('Negotiation fit',d['negotiation'])]:
            pieces.append(f"<p><b>{label}</b> {E(fit['result'])}. {E(', '.join(fit['failed']))} "+('Awaiting '+E(', '.join(fit['missing'])) if fit['missing'] else '')+'</p>')
        pieces.append('<p>Preferred purchase price $'+format(d['negotiation']['target_price_aud'],',')+'.</p>')
        pieces.append('<p><a href="'+E(ORDERS+'?'+urlencode({'keyword':d['address'].split(',')[0].split('/')[-1]}))+'">Search NSW building orders</a> · <a href="https://www.caselaw.nsw.gov.au/search/advanced">Search published decisions</a>. Include the strata plan and building aliases. Private complaints and unpublished cases require records.</p>')
        pieces.append('<ul>'+''.join('<li>'+E(b)+'</li>' for b in d['blockers'])+'</ul>')
        pieces.append(render_history(d['price_history'],E,citation))
        from price_movement import render as render_movements
        pieces.append(render_movements(d.get('price_movement_counts'),E))
        pieces.append(free_provider_review.render_evidence(d.get('free_provider_evidence',[]),E,citation))
        from building_age import render as render_age
        pieces.append(render_age(d.get('building_age'),E))
        if d.get('market') and not d['market'].get('error'):pieces.append(market_context.render(d['market'],E))
        pieces.append('<details open><summary>Condition, disputes and due diligence</summary><ul>')
        for check in d['checks']:
            action=E(check['action'])
            if ref:=check.get('guidance'):action+=f' <a href="{E(ref)}">NSW guidance</a>'
            pieces.append(f"<li><b>{E(check['title'])}</b> · {E(check['status'])}. {action}")
            for n in d['notes']:
                if n['check']==check['check']:
                    pieces.append('<br>'+E(n['summary'])+' <small>'+citation(n['source'])+' · '+E(n['date'] or 'undated')+'</small>')
            pieces.append('</li>')
        pieces.append('</ul></details><details><summary>Listing facts and all source observations</summary><ul>')
        for k,f in d['fields'].items():
            pieces.append(f"<li>{E(k)} · {E(f['value'])} <small>{citation(f['source'])} · {E(f['date'] or 'undated')}</small></li>")
        for n in d['notes']:
            pieces.append(f"<li>{E(n['check'])} · {E(n['summary'])} <small>{E(n['severity'])} · {citation(n['source'])} · {E(n['date'] or 'undated')}</small></li>")
        pieces.append('</ul></details></article>')
    return ''.join(pieces)+'''<script type="module">
const search=document.querySelector('#lookup');
search.addEventListener('input',()=>{for(const row of document.querySelectorAll('#comparison tr:not(:first-child)')) row.hidden=!row.textContent.toLowerCase().includes(search.value.trim().toLowerCase())});
</script></html>'''


def atomic(path,text):
    with tempfile.NamedTemporaryFile(mode='w',encoding='utf8',dir=path.parent,delete=False) as f:
        f.write(text)
    os.replace(f.name,path)


def publish(report,root):
    folder=root/'reports'/'housing_reviews'/uuid.uuid4().hex
    folder.mkdir(parents=True)
    atomic(folder/'review.json', json.dumps(report,indent=2,ensure_ascii=False))
    latest=root/'reports/housing_review_current.html'
    central=root.resolve()==ROOT.resolve() and (root/'data/search_twice_weekly/listing_history.sqlite').exists()
    if central:
        import property_monitor
        report,linked=property_monitor.archive_for_publish(root,folder/'review.json',require_link=bool(report.get('incremental')))
    else:linked=False
    if central and linked and report.get('incremental'):
        import property_incremental
        property_incremental.store_enrichment_outcomes(report,folder.name)
        import property_size
        property_size.sync_listing_sizes(report)
        import active_property_evidence
        active_property_evidence.sync(report)
    atomic(folder/'index.html',render(report,folder))
    if linked or not central or not latest.exists():
        atomic(latest,render(report,latest.parent))
    if central:
        property_monitor.sync(root,review_path=folder/'review.json',refresh_phone=linked)
        if linked and report.get('incremental'):
            with property_monitor.conn(root) as c:
                property_monitor.state(c,'published_review_id',folder.name)

    return folder/'index.html'


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('items',nargs='*',help='Quoted NSW address or individual listing URL')
    p.add_argument('--input',type=Path,action='append',default=[],help='Saved JSON, CSV or pasted text')
    p.add_argument('--all',action='store_true',help='Review every previously submitted resolved dwelling')
    p.add_argument('--observed-on',help='Original date for undated pasted listing facts, YYYY-MM-DD')
    p.add_argument('--incremental',action='store_true',help='Verified filtered inventory; reuse prior independent checks and campaign history')
    p.add_argument('--offline',action='store_true',help='Use local dated evidence only')
    p.add_argument('--document',action='append',type=Path,help='Local PDF, TXT or Markdown for this one dwelling')
    p.add_argument('--scope',choices=['dwelling','building','scheme'],default='dwelling')
    p.add_argument('--document-date',help='Date on document, YYYY-MM-DD')
    p.add_argument('--live-limit',type=int,default=15,help='Dwellings that get live official lookups (default 15)')
    args=p.parse_args(argv)
    rows=[r for arg in args.items for r in text_rows(arg)]
    for path in args.input:rows.extend(read_input(path))
    if args.observed_on:
        for row in rows:
            if not row.get('observed_on'):row['observed_on']=valid_date(args.observed_on)
    if not rows and not args.all:p.error('Supply an address, listing link or --input file')
    if args.document and (not args.document_date or valid_date(args.document_date)>today()):p.error('Use the actual document date with --document-date')
    lock=(ROOT/'data/.weekly_refresh.lock').open('a')
    try:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        raise SystemExit('A housing refresh is already active. Retry after it completes.')
    db=connect(ROOT/'data/housing_intake.sqlite')
    try:
        index=EvidenceIndex(ROOT)
        if args.all:
            recorded={}
            for value, in db.execute('SELECT payload FROM observations ORDER BY rowid'):
                entry=json.loads(value)
                if entry['kind']=='fact':
                    a=entry['record']['address']
                    recorded.setdefault(index.key(a),dict(address=a))
            rows.extend(recorded.values())
            if not rows:p.error('No previously submitted dwellings')
        report=reconcile(index,rows,db,not args.offline,args.document,args.scope,args.document_date,live_limit=args.live_limit,incremental=args.incremental)
        output=publish(report,ROOT)
    finally:
        db.close()
        lock.close()
    print(json.dumps(dict(submitted=len(rows),counts=report['counts'],report=str(output)),ensure_ascii=False))
    return report


if __name__=='__main__':
    main()
