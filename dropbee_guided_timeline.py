"""Validate and import a single owner-guided property timeline from visible text.
No web access, no bulk retrieval. Exact identity and real property URL required.
"""
import datetime as dt, hashlib, json, pathlib, re, sqlite3
from urllib.parse import urlsplit
from listing_facts import address_key
from dropbee_personal_resume import amount
from decimal import Decimal
from free_provider_review import GUIDED_PRICE_STATUS, owner_price_history
from price_movement import persist_current
ROOT=pathlib.Path(__file__).resolve().parent
def change_amount(s):
    m=re.fullmatch(r'\$([\d,.]+)([KM])?',s.strip(),re.I)
    if not m:return None
    n=Decimal(m[1].replace(',',''))*{'K':1000,'M':1000000,None:1}[m[2].upper() if m[2] else None]
    return int(n) if n==int(n) and 0<n<=50000000 else None
EVENTS={'listed':'Listed','drop':'Drop','rise':'Rise','withdrawn':'Withdrawn','relisted':'Relisted'}
def parse_timeline(text,address):
    lines=[x.strip() for x in text.splitlines()]
    starts=[i for i,x in enumerate(lines) if x=='Price history']
    if len(starts)!=1:raise ValueError('missing or ambiguous price history')
    start=starts[0]
    if not any(address_key(x)==address_key(address) for x in lines[:start]):raise ValueError('wrong property identity')
    # Detect a rental only within the exact property's dated price-history section,
    # before any advertisement, related-property section or description.
    boundaries=[i for i in range(start+1,len(lines)) if lines[i] in ('About this home','Advertisement') or lines[i].startswith('More price drops')]
    probe_end=min(boundaries,default=len(lines))
    for i in range(start+1,probe_end-1):
        if lines[i]=='Price' and re.fullmatch(r'\$[\d,.]+[KM]?\s*(?:/\s*(?:w|wk|week|mo|month)|per\s+(?:week|month)|pw|pcm)',lines[i+1],re.I):
            raise ValueError('rental timeline, not sale asking prices')
    try:end=lines.index('About this home',start+1)
    except ValueError:raise ValueError('timeline boundary not found')
    dates=[]
    for i in range(start+1,end):
        if re.fullmatch(r'\d{2}/\d{2}/\d{4}',lines[i]):dates.append(i)
    if not dates:raise ValueError('no dated events')
    out=[];prev=None;last_numeric=None
    for i,j in zip(dates,dates[1:]+[end]):
        d=dt.datetime.strptime(lines[i],'%d/%m/%Y').date().isoformat()
        if i+1>=j or lines[i+1].casefold() not in EVENTS:raise ValueError('unknown event')
        event=EVENTS[lines[i+1].casefold()];block=lines[i+2:j]
        if out and d<out[-1]['date']:raise ValueError('unsorted dates')
        price=None
        if event!='Withdrawn':
            if 'Price' not in block:raise ValueError('missing price')
            k=block.index('Price')
            price=amount(block[k+1]) if k+1<len(block) else None
            if price is None:raise ValueError('invalid price')
        record=dict(date=d,event=event,price=price)
        if event in ('Drop','Rise'):
            if prev is None or ((price<prev)!=(event=='Drop')) or price==prev:raise ValueError('inconsistent movement')
            delta=price-prev;record.update(change=delta,pct=round(abs(delta)/prev*100,6))
            label=event
            if label not in block:raise ValueError('missing movement amount')
            k=block.index(label)
            m=re.fullmatch(r'([+-])(\$[\d,.]+[KM]?)/([\d.]+)%',block[k+1] if k+1<len(block) else '',re.I)
            if not m or m[1]!=('-' if delta<0 else '+') or change_amount(m[2]) is None or abs(change_amount(m[2])-abs(delta))>max(1000,abs(delta)*.01) or abs(float(m[3])-record['pct'])>.2:raise ValueError('displayed change mismatch')
        if event=='Relisted' and last_numeric is not None:
            record['relist_change']=price-last_numeric
            record['relist_change_pct']=round(abs(price-last_numeric)/last_numeric*100,6)
        out.append(record)
        prev=price
        if price is not None:last_numeric=price
    if out[0]['event'] not in ('Listed','Relisted'):raise ValueError('incomplete first event')
    return out
def persist(c,address,url,events,observed_on,badge=None):
    u=urlsplit(url)
    if u.scheme!='https' or u.hostname not in ('www.dropbee.au','dropbee.au') or not u.path.startswith('/p/'):raise ValueError('invalid property source')
    k=address_key(address);run=c.execute("select value from monitor_state where name='current_search_run'").fetchone()[0]
    r=c.execute("select address,status from monitor_active_research_scope where run_at=? and dwelling_key=?",(run,k)).fetchone()
    if not r or r[1]!='OBSERVED_FOR_SALE_UNCONFIRMED':raise ValueError('not in active scope')
    old=owner_price_history(c).get(k,{})
    oldevents=old.get('summary',{}).get('price_history',[])
    if oldevents and len(oldevents)>len(events):raise ValueError('refusing to replace richer timeline')
    first=events[0];last=next(x for x in reversed(events) if x['price'] is not None)
    a,b=first['price'],last['price']
    summary=dict(first_listed_price=a if first['event']=='Listed' else None,first_listed_date=first['date'] if first['event']=='Listed' else None,earlier_observed_price=a,provider_current_price=b,reduction_aud=a-b,reduction_pct=100*(a-b)/a,basis='dated individual property page timeline',price_history=events,reported_movement_badge=badge,note='Provider-reported observed events; not independent original ad verification. Relists kept separate; current REA guide unchanged.')
    review=c.execute("select value from monitor_state where name='inventory_review_id'").fetchone()[0]
    g=c.execute('select guide_low,guide_high from monitor_dossiers where review_id=? and dwelling_key=?',(review,k)).fetchone()
    lo,hi=g if g else (None,None)
    p=dict(provider='DropBee',address=r[0],matched_address=r[0],observed_on=observed_on,source=url,status=GUIDED_PRICE_STATUS,summary=summary,provenance='Owner-directed personal native Brave individual property page check, exact address and displayed dated events validated; no raw page archive.',match_state=r[1],inventory_run=run,latest_rea_guide_low=lo,latest_rea_guide_high=hi,rea_comparison='NO_CURRENT_REA_NUMERIC_GUIDE' if lo is None or hi is None else 'WITHIN_LATEST_REA_GUIDE' if lo<=b<=hi else 'DIFFERS_FROM_LATEST_REA_GUIDE')
    raw=json.dumps(p,ensure_ascii=False,sort_keys=True);sig=hashlib.sha256((k+raw).encode()).hexdigest()
    c.execute('insert or ignore into monitor_supplementary_provider_evidence values(?,?,?,?,?,?,?)',(sig,k,'DropBee',observed_on,url,GUIDED_PRICE_STATUS,raw))
    c.execute('insert or replace into monitor_active_field_coverage values(?,?,?,?,?)',(run,k,'dropbee_reported_price_history',GUIDED_PRICE_STATUS,raw))
    return k,p
