"""Assemble a dated guide and subject-sale ledger from existing private evidence."""
import csv
import json
import re
from collections import defaultdict
from listing_facts import link_key, price_parse


def money(value):
    return 'Withheld / unknown' if value is None else f'${value:,}'


def sale(amount,date,kind,source,**details):
    return dict(amount=amount,date=str(date or ''),kind=kind,source=source,**details)


def add_archive_sources(index):
    guides=defaultdict(list); sales=defaultdict(list)
    def guide(address,label,date,source,quality='Observed guide',campaign=''):
        if label:
            guides[index.key(address)].append(dict(raw=str(label),date=date,source=source,quality=quality,campaign=campaign))
    def data(name):
        return json.loads((index.root/name).read_text())
    source='data/rea_saved_properties_20261124.json'
    d=data(source)
    for r in d['properties']:
        if not any(re.match(r'^sold\b',v,re.I) for v in r.get('listing_status_text',[])):
            guide(r['address'],r['advertised_price'],d['snapshot_at'][:10],source,campaign=str(r.get('property_id') or ''))
    source='reports/REA_Saved_Property_Price_Audit_20261130.csv'
    with (index.root/source).open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['status_30_nov'] in ('Other / not marked sold or under offer','Under offer/contract'):
                guide(r['address'],r['current_price_text'],'2026-11-30',source)
    for path in sorted((index.data/'reviewed_value_drops').glob('*.json')):
        d=json.loads(path.read_text())
        for r in d.get('rows',[]):
            lo,hi=r.get('guide_low'),r.get('guide_high')
            if lo and hi and r.get('address'):
                guide(r['address'],money(lo) if lo==hi else money(lo)+'–'+money(hi),d.get('checked_on','')[:10],str(path.relative_to(index.root)), 'Dated listing review')
    source='data/rea_sold_price_history_20261208.json'
    for r in data(source)['properties']:
        a=r['address']
        for g in r.get('historical_guide_observations',[]):
            when=str(g.get('date') or '')
            exact=when if re.fullmatch(r'\d{4}-\d{2}-\d{2}',when) else ''
            guide(a,g.get('text'),exact,g.get('source') or source,
                  'Recovered guide · '+r['guide_evidence_quality']+(' · '+when if when and not exact else ''))
        events=sales[index.key(a)]
        events.append(sale(r['sold_price_aud'],r['sale_date'],'Reported sale',source,
                           detail=r['sale_evidence_quality']+' · '+str(r.get('notes') or ''),url=r.get('listing_reference')))
        before=r.get('prior_dec7_sold_price_aud')
        if before and before!=r['sold_price_aud']:
            events.append(sale(before,r['sale_date'],'Earlier conflicting report',source,detail='7 December saved capture'))
    for name,group in [('data/additional_sale_history_20261117.json','rows'),('data/attached_dwelling_evidence.json','rows'),
                       ('data/cross_source_evidence_20261117.json','properties')]:
        for r in data(name)[group]:
            for e in r.get('sales',[]) + ([r['last_sale']] if r.get('last_sale') else []):
                if isinstance(e,dict) and e.get('amount') and e.get('date'):
                    sales[index.key(r['address'])].append(sale(int(e['amount']),e['date'],'Reported sale',e.get('url') or e.get('source') or name))
    name='data/owner_eight_homes_market_crime_external_20261122.json'
    for e in data(name)['older_subject_sale_profile']:
        if e.get('sold_price') and e.get('sold_date'):
            sales[index.key(e['address'])].append(sale(e['sold_price'],e['sold_date'],'Reported sale',e.get('source') or name))
    name='data/rea_sold_negotiation_signals_20261208.json'
    signals=data(name)
    for r in signals['saved_leads']:
        for g in r.get('prior_guides', [r.get('prior_guide')]):
            if g is not None:
                guide(r['address'],re.sub(r'(?<![$\d])(\d{5,7})(?!\d)',r'$\1',str(g)),'',name,'Earlier guide · original date unverified')
    # Case-specific later guide research retains its original qualifications and chronology.
    for r in signals['cases']:
        for k,v in r.items():
            if k in ('domain_first_guide','additional_historical_guide','guide_earlier','guide_later','additional_guide') or re.fullmatch(r'guide_\d{4}_\d{2}_\d{2}',k):
                for label in str(v).split(';'):
                    date=k[6:].replace('_','-') if k.startswith('guide_20') else ''
                    guide(r['address'],re.sub(r'(?<![$\d])(\d{5,7})(?!\d)',r'$\1',label.strip()),date,name,k.replace('_',' '))
    for r in data('data/reviewed_subject_price_history.json'):
        for e in r.get('sales',[]):
            sales[index.key(r['address'])].append(sale(e['amount'],e['date'],'Reported sale',r['source']))
        for e in r.get('guides',[]):
            guide(r['address'],e['label'],e.get('date',''),r['source'],e.get('quality','Dated research'))
    return guides,sales


def history(index,key,facts,archive):
    recorded=index.historical_guides.get(key,[])
    guides=list(recorded)
    sales=list(index.historical_sales.get(key,[]))+archive['sales']
    for r in facts:
        if r.get('price') and not re.match(r'^sold\b',str(r.get('availability','')),re.I):
            campaign=link_key(r.get('url')).split('/')[-1]
            quality='Observed guide'
            if 'collection_snapshot_202612' in r['source'] or r.get('prior_link_only'):
                campaign=''  # A saved card's prior reference is not a refreshed campaign link.
            guides.append(dict(raw=str(r['price']),date=r['date'],source=r['source'],quality=quality,campaign=campaign if campaign.isdigit() else ''))
        if r.get('sale_observation'):
            event=dict(r['sale_observation'])
            event['observed_on']=r['date']
            if event['source']=='Submitted listing':
                event['source']=r['source']
            sales.append(event)
    for n in index.notes[key]:
        if n['check']=='sale' and isinstance(n['summary'],dict):
            e=n['summary']
            if e.get('settlement') and e.get('price') and e.get('title_ref'):
                sales.append(sale(e['price'],e['settlement'],'Recorded settlement',n['source'],contract=e.get('contract'),lot=e['title_ref']))
    grouped={}
    for g in guides:
        p=price_parse(g['raw'])
        if not p['amounts_aud'] and not re.search(r'contact|auction|withheld|offer|enquir',g['raw'],re.I):continue
        ident=(g['date'],p['lower_aud'],p['upper_aud'],p['status'],g['raw'] if not p['amounts_aud'] else '')
        event=grouped.setdefault(ident,dict(date=g['date'],raw=g['raw'],low=p['lower_aud'],high=p['upper_aud'],
                              bounded=p['upper_limit_known_from_ad'],sources=[],qualifications=[],campaigns=[]))
        for dest,val in [('sources',g['source']),('qualifications',g['quality']),('campaigns',g['campaign'])]:
            if val and val not in event[dest]:event[dest].append(val)
    guides=sorted(grouped.values(),key=lambda g:g['date'])
    dated=[g for g in guides if g['date'] and g['low'] is not None and g['bounded'] and
           (not any('PROVISIONAL' in q or 'HISTORICAL_ONLY' in q for q in g['qualifications']))]
    change=None
    if dated:
        first=[g for g in dated if g['date']==dated[0]['date']]
        last=[g for g in dated if g['date']==dated[-1]['date']]
        if len(first)==len(last)==1 and first[0]['date']!=last[0]['date']:
            a,b=first[0],last[0]
            change=dict(start=a['date'],end=b['date'],low=b['low']-a['low'],high=b['high']-a['high'])
    # Corroboration of the same transaction is displayed once with all source references.
    merged={}
    for e in sales:
        ident=(e['date'],e['amount'],'settled' if e['kind']=='Recorded settlement' else 'reported')
        group=merged.setdefault(ident,{**e,'references':[],'observations':[]})
        if e['source'] not in group['references']:group['references'].append(e['source'])
        for note in (e.get('detail'),e.get('url')):
            if note and note not in group['observations']:group['observations'].append(note)
        for field in ('contract','lot','basis','dealing'):
            if e.get(field):group.setdefault(field,e[field])
        if e.get('observed_on','')>group.get('observed_on',''):group['observed_on']=e['observed_on']
    sales=list(merged.values())
    sales.sort(key=lambda e:(e['date'],e['kind']=='Recorded settlement'),reverse=True)
    settled=next((s for s in sales if s['kind']=='Recorded settlement'),None)
    latest=sales[0] if sales else None
    # A newer sold card with a withheld price must not silently inherit an older amount.
    undated=[s for s in sales if not s['date'] and s.get('observed_on') and latest
             and s['observed_on']>latest['date'] and s['kind']=='Reported sale']
    chronology_unresolved=bool(undated)
    if chronology_unresolved:latest=max(undated,key=lambda e:e['observed_on'])
    conflict=bool(latest and len({s['amount'] for s in sales if s['date']==latest['date'] and s['amount'] is not None})>1)
    difference=None
    current=next((r for r in reversed(sorted(facts,key=lambda r:r['date'])) if r.get('price')),None)
    if current and latest and latest['amount'] and latest['date'] and not conflict and not chronology_unresolved and current['date']>latest['date']:
        p=price_parse(current['price'])
        if p['upper_limit_known_from_ad']:
            difference=dict(low=p['lower_aud']-latest['amount'],high=p['upper_aud']-latest['amount'],
                            guide_date=current['date'],sale_date=latest['date'])
    profile_notes=[n for n in index.notes[key] if n['check']=='last_sale' and 'unverified' in str(n['summary']).lower()]
    return dict(unverified_sale_notes=profile_notes,archive_as_of=getattr(index,'mirror_date',''),chronology_unresolved=chronology_unresolved,guide_minus_sale=difference,guides=guides,sales=sales,latest_sale=latest,latest_settlement=settled,latest_sale_conflict=conflict,
                change=change,archive_status=archive['status'],campaign_ids=sorted({c for g in guides for c in g['campaigns']}))


def label_sale(h):
    latest=h['latest_sale']
    if not latest:return 'Unknown'
    if h['chronology_unresolved']:return 'Undated sale report · chronology unresolved'
    if h['latest_sale_conflict']:return 'Conflicting prices · '+latest['date']
    if any('CURRENTLY_WITHHELD' in str(s.get('detail','')) for s in h['sales'] if s['date']==latest['date']):
        return f"Previously reported {money(latest['amount'])} · currently withheld · {latest['date']}"
    return f"{money(latest['amount'])} · {latest['date'] or 'date unknown'} · {latest['kind']}"


def render_history(h,esc,cite):
    items=['<details open><summary>Asking-price history and last sale</summary>','<p><b>Latest evidenced sale</b> '+esc(label_sale(h))+'</p>']
    if diff:=h['guide_minus_sale']:
        items.append(f"<p>Guide on {esc(diff['guide_date'])} minus the sale on {esc(diff['sale_date'])}: "
                     f"{diff['low']:+,} AUD"+(f" to {diff['high']:+,} AUD" if diff['low']!=diff['high'] else '')+
                     ". This compares an asking price with a past transaction.</p>")
    if change:=h['change']:
        items.append('<p>Change between dated advertised guides, '+esc(change['start'])+' to '+esc(change['end'])+
                     f". Lower end {change['low']:+,} AUD and upper end {change['high']:+,} AUD.</p>")
    if len(h['campaign_ids'])>1:items.append('<p>Multiple listing IDs observed. Review relistings separately.</p>')
    items.append('<p>Guide dates are observations. Campaign start, continuity and final guide require separate evidence.</p><ul>')
    for g in h['guides']:
        items.append('<li>'+esc(g['date'] or 'Original date unknown')+' · '+esc(g['raw'])+' <small>'+
                     esc(' / '.join(g['qualifications']))+' · '+' · '.join(cite(s) for s in g['sources'])+'</small></li>')
    if not h['guides']:items.append('<li>No guide observation available.</li>')
    items.append('</ul><b>Subject sale records</b><ul>')
    for s in h['sales']:
        extra=' · '.join(str(s[k]) for k in ('lot','basis','detail') if s.get(k))
        if s.get('contract'):extra+=' · Contract '+str(s['contract'])
        items.append('<li>'+esc(s['date'] or 'Date unknown')+' · '+esc(money(s['amount']))+' · '+esc(s['kind'])+' <small>'+esc(extra)+' · '+' · '.join(cite(ref) for ref in s['references'])+'</small></li>')
    for n in h['unverified_sale_notes']:
        items.append('<li>Unverified transfer observation · '+esc(n['summary'])+' · '+cite(n['source'])+'</li>')
    if not h['sales']:items.append('<li>Last sale unknown in checked evidence.</li>')
    return ''.join(items)+'</ul><p>'+esc(h['archive_status'])+'. Mirror release: '+esc(h['archive_as_of'] or 'date unknown')+'. The locally cached, independently republished NSW sales data cover a limited period and may omit recent settlements.</p></details>'


def observed_reduction_percent(dossier):
    """First vs last stored guide in each listing campaign, never a sold price."""
    from datetime import datetime
    def pct(a,b): return round(100*(a-b)/a,2)
    campaigns=[]
    for camp in dossier.get('campaigns',[]):
        obs=camp.get('observations',[])
        q={'listing_id':camp['listing_id'],'status':'INSUFFICIENT_HISTORY'}
        def valid(x):
            lo,hi=x.get('price_low'),x.get('price_high')
            return isinstance(lo,int) and isinstance(hi,int) and 0<lo<=hi
        if len(obs)>=2 and valid(obs[0]) and valid(obs[-1]):
            a,b=obs[0],obs[-1]
            if datetime.fromisoformat(b['seen_at'].replace('Z','+00:00'))>datetime.fromisoformat(a['seen_at'].replace('Z','+00:00')):
                lo=pct(a['price_low'],b['price_low']);hi=pct(a['price_high'],b['price_high'])
                mid=pct(a['price_low']+a['price_high'],b['price_low']+b['price_high'])
                status='REDUCED' if lo>=0 and hi>=0 and max(lo,hi)>0 else 'MIXED_RANGE_CHANGE' if lo*hi<0 else 'INCREASED' if min(lo,hi)<0 else 'NO_RECORDED_CHANGE'
                q.update(status=status,lower_reduction_pct=lo,upper_reduction_pct=hi,midpoint_reduction_pct=mid,first_seen=a['seen_at'],latest_seen=b['seen_at'],first_source=a.get('source'),latest_source=b.get('source'))
        campaigns.append(q)
    status=campaigns[0]['status'] if len(campaigns)==1 else 'MULTIPLE_CAMPAIGNS' if campaigns else 'INSUFFICIENT_HISTORY'
    return {'status':status,'campaigns':campaigns,'basis':'First and latest locally observed asking guide within same campaign; positive is reduction, negative increase. No claim of original asking price or unchanged full history.'}
