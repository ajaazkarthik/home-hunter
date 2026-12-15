"""Local price-movement counts plus separately dated owner-provided historical backfill.
No external access. No inference of vendor distress or price changes across campaigns.
"""
import collections, datetime, json, sqlite3
from pathlib import Path
from listing_facts import address_key
CUTOFF='2026-11-24'
ROOT=Path(__file__).resolve().parent
FIELD='price_movement_counts'
def day(s):
    try:return datetime.datetime.fromisoformat(str(s).replace('Z','+00:00')).date().isoformat()
    except (ValueError,TypeError):return ''
def valid(lo,hi):
    return type(lo) is int and type(hi) is int and 0<lo<=hi
def local_campaign(obs):
    groups=collections.defaultdict(list)
    for x in obs:
        t=x.get('seen_at')
        if day(t)>=CUTOFF:
            try: stamp=datetime.datetime.fromisoformat(t.replace('Z','+00:00')); stamp=stamp if stamp.tzinfo else stamp.replace(tzinfo=datetime.timezone.utc);groups[stamp].append(x)
            except (TypeError,ValueError):continue
    events=[]; previous=None; first=None; latest=None; conflicts=0
    for t, rows in sorted(groups.items()):
        values={(x.get('price_low'),x.get('price_high')) for x in rows}
        if len(values)!=1:
            conflicts+=1;previous=None;continue
        lo,hi=next(iter(values))
        if not valid(lo,hi):
            if previous is not None:events.append(dict(date=t.isoformat(),type='PRICE_WITHHELD'))
            previous=None;continue
        now=dict(date=t.isoformat(),low=lo,high=hi,source=rows[0].get('source'))
        first=first or now;latest=now
        if previous:
            dl=lo-previous['low'];dh=hi-previous['high']
            if dl or dh:
                typ='CUT' if dl<=0 and dh<=0 else 'RISE' if dl>=0 and dh>=0 else 'MIXED_RANGE'
                events.append(dict(date=now['date'],type=typ,before=[previous['low'],previous['high']],after=[lo,hi],source=now['source']))
        previous=now
    cnt=collections.Counter(x['type'] for x in events)
    return dict(first_local_guide=first,latest_numeric_local_guide=latest,cut_count=cnt['CUT'],rise_count=cnt['RISE'],mixed_range_count=cnt['MIXED_RANGE'],withheld_count=cnt['PRICE_WITHHELD'],conflicting_timestamps=conflicts,events=events,observation_times=len(groups))
def history_before_cutoff(summary):
    if not summary:return dict(status='NO_BACKFILL',cut_count=None,rise_count=None,events=[])
    ev=summary.get('price_history') or []
    if not ev:return dict(status='UNDATED_WAS_NOW_ONLY',reported_start_price=summary.get('first_listed_price'),cut_count=None,rise_count=None,events=[])
    before=[];seen=set()
    for x in ev:
        d=day(x.get('date'));typ=str(x.get('event')).lower()
        if not d or d>=CUTOFF:continue
        sig=(d,typ,x.get('price'))
        if sig in seen:continue
        seen.add(sig);before.append(x)
    before.sort(key=lambda x:x['date'])
    n=collections.Counter(str(x.get('event')).lower() for x in before)
    first=next((x for x in before if str(x.get('event')).lower()=='listed'),None)
    return dict(status='DATED_PROVIDER_EVENTS_UNVERIFIED' if before else 'NO_DATED_PRE_CUTOFF_EVENTS',reported_start_price=first.get('price') if first else None,reported_start_date=first.get('date') if first else None,cut_count=n['drop'],rise_count=n['rise'],withdrawn_count=n['withdrawn'],relisted_count=n['relisted'],events=before)
def provider_timeline_counts(summary):
    ev=(summary or {}).get('price_history') or []
    if not ev:
        return dict(status='UNKNOWN_WITHOUT_DATED_TIMELINE',cut_count=None,rise_count=None,withdrawn_count=None,relisted_count=None,reported_movement_badge=(summary or {}).get('reported_movement_badge'))
    unique={(day(x.get('date')),str(x.get('event')).lower(),x.get('price')) for x in ev if day(x.get('date'))}
    n=collections.Counter(e[1] for e in unique)
    return dict(status='PROVIDER_REPORTED_DATED_EVENTS',cut_count=n['drop'],rise_count=n['rise'],withdrawn_count=n['withdrawn'],relisted_count=n['relisted'],reported_movement_badge=(summary or {}).get('reported_movement_badge'),scope='All dated provider events; may overlap REA and span relists. Do not add to REA counts.')
def assess(d,summary=None):
    if summary is None:
        from free_provider_review import STRUCTURED_PRICE_STATUSES
        hit=next((p for p in d.get('free_provider_evidence',[]) if p.get('status') in STRUCTURED_PRICE_STATUSES and isinstance(p.get('summary'),dict)),{})
        summary=hit.get('summary')
    camps={}
    for q in d.get('campaigns',[]):
        lid=str(q['listing_id'])
        if lid not in camps:camps[lid]=local_campaign(q.get('observations',[]))
    totals={f:sum(q[f] for q in camps.values()) for f in ('cut_count','rise_count','mixed_range_count','withheld_count','conflicting_timestamps')}
    hist=history_before_cutoff(summary)
    provider=provider_timeline_counts(summary)
    n=provider.get('cut_count')
    repeated=totals['cut_count']>=2 or (n is not None and n>=2)
    signal=dict(status='REPEATED_CUTS_OBSERVED' if repeated else 'CUT_OBSERVED' if totals['cut_count'] or (n or 0) else 'NO_CUT_OBSERVED_NOT_PROOF_OF_NONE',local_cut_count=totals['cut_count'],provider_cut_count=n,provider_count_status=provider['status'],basis='Source-specific observed counts, never added together; repeated cuts may suggest negotiating flexibility, not verified urgency.')
    return dict(cutoff=CUTOFF,local_counts=totals,campaigns=camps,pre_cutoff_provider=hist,provider_timeline_counts=provider,negotiation_reduction_signal=signal,latest_rea_guide=d.get('guide'),source_scope='Local observations from 24 November 2026; provider events strictly earlier, unverified. No inferred change between sources or different campaigns. Counts are observed minimums; no observation is not no change.',pressure_signal='REPEATED_LOCAL_CUTS' if totals['cut_count']>=2 else 'LOCAL_CUT_OBSERVED' if totals['cut_count']==1 else 'NO_LOCAL_CUT_OBSERVED',campaign_count=len(camps))
def render(p,E):
    if not p:return ''
    l=p['local_counts'];h=p['pre_cutoff_provider'];allp=p.get('provider_timeline_counts',{})
    return '<p><b>Observed asking-price movements since 24 Nov 2026:</b> '+E(str(l['cut_count']))+' cuts, '+E(str(l['rise_count']))+' rises, '+E(str(l['mixed_range_count']))+' mixed-range changes. '+E(str(p['campaign_count']))+' separately tracked campaigns. <b>Earlier provider backfill (unverified):</b> '+E(str(h.get('cut_count')) if h.get('cut_count') is not None else 'unknown')+' cuts, '+E(str(h.get('rise_count')) if h.get('rise_count') is not None else 'unknown')+' rises. <b>Provider full dated timeline (may overlap local history):</b> '+E(str(allp.get('cut_count')) if allp.get('cut_count') is not None else 'unknown')+' cuts, '+E(str(allp.get('rise_count')) if allp.get('rise_count') is not None else 'unknown')+' rises. Repeated reductions may indicate willingness to negotiate, not proof of vendor distress.</p>'
def build_current(c):
    from free_provider_review import owner_price_history
    owner=owner_price_history(c)
    run=c.execute("select value from monitor_state where name='current_search_run'").fetchone()[0]
    review=c.execute("select value from monitor_state where name='inventory_review_id'").fetchone()[0]
    scope=list(c.execute('select dwelling_key,address,status,payload from monitor_active_research_scope where run_at=?',(run,)))
    allobs=collections.defaultdict(list)
    for lid,t,s,lo,hi in c.execute('select listing_id,seen_at,source,price_low,price_high from observations'):
        allobs[str(lid)].append(dict(seen_at=t,source=s,price_low=lo,price_high=hi))
    guides={k:dict(lower_aud=lo,upper_aud=hi) for k,lo,hi in c.execute('select dwelling_key,guide_low,guide_high from monitor_dossiers where review_id=?',(review,))}
    out={}
    for k,a,status,raw in scope:
        d=dict(address=a,guide=guides.get(k),campaigns=[dict(listing_id=lid,observations=allobs[str(lid)]) for lid in json.loads(raw).get('campaigns',[])])
        p=assess(d,owner.get(k,{}).get('summary'))
        out[k]=(a,status,p)
    return run,out
def persist_current(c):
    run,rows=build_current(c)
    for k,(a,status,p) in rows.items():
        c.execute('insert or replace into monitor_active_field_coverage values(?,?,?,?,?)',(run,k,FIELD,p['pressure_signal'],json.dumps(p,ensure_ascii=False)))
    return run,rows
