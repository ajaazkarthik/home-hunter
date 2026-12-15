import sqlite3
"""Market, value and negotiation context for each housing_review dossier.

Added 13 Dec 2026 so `hunter.py review` answers the owner's per-home questions in one dossier:
days on market, every guide change, the home's own past sales, same-type suburb sales, a rough
"worth the price" check, year built, strata and rates, seller-pressure wording, nearest station,
schools and negotiation room. It only reads evidence the framework already holds:
- price_history (guides ledger and PSI sale matches) on the dossier,
- the NSW Valuer General PSI mirror in data/valuer_general (search-area subset built by
  twice_weekly/sales.py into data/search_twice_weekly/vg_sales.sqlite),
- sold-vs-guide gaps from rea_sold_vs_asking.py (data/sold_vs_asking_latest.json),
- the listing description captured from the signed-in Brave tab (full_card_text),
- station and school notes written by official_checks / housing_spatial.
Not a valuation and no purchase clearance. Every missing fact says where it was looked for.
"""
import datetime
import re

from housing_sources import today

_SALES = None
_AREA = None


def suburb_travel(suburb):
    """Public-transport minutes from the suburb centre to Parramatta (twice_weekly area step, TfNSW trip planner).
    Used only where no exact NSW address point exists, and always labelled suburb level."""
    global _AREA
    if _AREA is None:
        try:
            import json
            from pathlib import Path
            doc = json.loads((Path(__file__).resolve().parent / 'data/search_twice_weekly/search_area.json').read_text())
            _AREA = {s['suburb'].casefold(): dict(s, anchor=doc.get('anchor'), journey_date=doc.get('journey_date'))
                     for s in doc.get('suburbs', []) if s.get('suburb')}
        except Exception:
            _AREA = {}
    s = _AREA.get((suburb or '').casefold())
    if not s or s.get('pt_minutes') is None:
        return None
    return dict(minutes_one_way=round(s['pt_minutes']), legs=s.get('pt_legs'), within_90=bool(s.get('within_90')),
                basis='suburb centre to Parramatta by public transport, one way (search area step), not the exact address',
                journey_date=s.get('journey_date'))


def _sales_con():
    global _SALES
    if _SALES is None:
        try:
            from twice_weekly import sales
            _SALES = (sales, sales.con()) if sales.DB.exists() else False
        except Exception:
            _SALES = False
    return _SALES


def suburb_of(address):
    tail = address.split(',')[-1].strip()
    return re.sub(r'\s+(?:NSW\s*)?\d{4}$|\s+NSW$', '', tail, flags=re.I).strip()


def _latest_note(dossier, check):
    notes = [n for n in dossier['notes'] if n['check'] == check and n['severity'] not in ('unavailable',)]
    return sorted(notes, key=lambda n: n['date'] or '')[-1] if notes else None


def build(dossier, facts):
    from twice_weekly import enrich
    texts = [f.get('full_card_text') or '' for f in sorted(facts, key=lambda r: r['date'])]
    text = next((t for t in reversed(texts) if len(t) > 400), texts[-1] if texts else '')
    block = enrich.description_block(text) if 'Was this helpful?' in text else text
    hist = dossier.get('price_history') or {}
    guides = [g for g in hist.get('guides', []) if g.get('date')]
    kind = 'house' if dossier.get('category') == 'house' else 'townhouse'
    strata_unit = bool(re.match(r'\s*\w+\s*/', dossier['address']))
    if kind == 'house' and strata_unit:
        kind = 'townhouse'   # REA calls some strata lots "House"; a unit number means strata, so compare with strata sales
    suburb = suburb_of(dossier['address'])
    missing = []
    out = dict(kind=kind, suburb=suburb, strata_unit=strata_unit)

    # Days on market: REA "Date listed" first, else the earliest guide the framework recorded.
    listed = next((d for d in (enrich.listed_date(t) for t in texts) if d), None)
    first_guide = guides[0]['date'] if guides else None
    since, basis = (listed, 'REA date listed') if listed else (first_guide, 'at least: first guide recorded by the framework') if first_guide else (None, None)
    if since:
        out['days_on_market'] = dict(days=(datetime.date.fromisoformat(today()) - datetime.date.fromisoformat(since[:10])).days,
                                     since=since[:10], basis=basis)
    else:
        missing.append(('days on market', 'REA listing page "Date listed" and the framework guide ledger'))

    # Guide changes since first advertised.
    numeric = [g for g in guides if g.get('low')]
    changes = []
    for a, b in zip(numeric, numeric[1:]):
        if (a['low'], a.get('high')) != (b['low'], b.get('high')):
            changes.append(dict(date=b['date'], before=a['raw'], after=b['raw'], low_change=b['low'] - a['low']))
    drop = round((numeric[0]['low'] - numeric[-1]['low']) / numeric[0]['low'] * 100, 1) if len(numeric) > 1 and numeric[-1]['low'] < numeric[0]['low'] else 0
    out['guide_changes'] = dict(first=numeric[0]['raw'] if numeric else None, first_date=numeric[0]['date'] if numeric else None,
                                latest=numeric[-1]['raw'] if numeric else None, changes=changes, drop_pct=drop)

    if dossier.get('campaigns'):
        out['campaign_history']=dossier['campaigns']
        # Each campaign's raw guide history is retained, including withheld prices.
        for camp in out['campaign_history']:
            obs=camp['observations'];events=[]
            for a,b in zip(obs,obs[1:]):
                if (a['price_low'],a['price_high'])!=(b['price_low'],b['price_high']):
                    events.append(dict(date=b['seen_at'],before=a['price_text'],after=b['price_text'],low_change=b['price_low']-a['price_low'] if a['price_low'] is not None and b['price_low'] is not None else None,high_change=b['price_high']-a['price_high'] if a['price_high'] is not None and b['price_high'] is not None else None))
            camp['events']=events
        if len(out['campaign_history'])==1:
            camp=out['campaign_history'][0];obs=camp['observations'];numeric=[x for x in obs if x['price_low'] is not None]
            if obs and not listed:
                since=obs[0]['seen_at'][:10];out['days_on_market']=dict(days=(datetime.date.fromisoformat(today())-datetime.date.fromisoformat(since)).days,since=since,basis='at least: first observed listing campaign')
            if numeric:
                drop=round(max(0,(numeric[0]['price_low']-numeric[-1]['price_low'])/numeric[0]['price_low']*100),1)
                out['guide_changes']=dict(first=numeric[0]['price_text'],first_date=numeric[0]['seen_at'],latest=obs[-1]['price_text'],changes=camp['events'],drop_pct=drop)
        else:
            out['campaign_history_note']='Multiple active campaigns for one address; review each separately. Dwelling-level negotiation may be ambiguous.'
    # Own past sales: framework PSI matches, plus street-level VG mirror matches.
    own = [dict(contract=s['date'], price=s['amount'], source=', '.join(s.get('references', [])[:1]) or s.get('source', ''))
           for s in hist.get('sales', []) if s.get('amount')]
    sc = _sales_con()
    if sc:
        sales, c = sc
        known = {(o['contract'][:7], o['price']) for o in own}
        from property_incremental import own_sales,suburb_value
        for s in own_sales(dossier['address']):
            if (s['contract'][:7], s['price']) not in known:
                own.append(dict(contract=s['contract'], price=s['price'], source='NSW VG PSI mirror (street, number, unit match)'))
        own.sort(key=lambda o: o['contract'])
        value=suburb_value(suburb,kind)
        comps=value['comps'];trend=value['trend']
        out['value_cache']=dict(source_version=value['source_version'],as_of=value['as_of'])
        out['suburb_sales'] = comps
        out['suburb_trend'] = trend
    else:
        comps = trend = None
        missing.append(('suburb sales', 'data/search_twice_weekly/vg_sales.sqlite (build with twice_weekly/sales.py)'))
    out['own_sales'] = own
    if not own:
        missing.append(('own sale history', 'framework PSI archive and NSW VG mirror by street, number and unit'))

    # Rough worth check: advertised guide vs same-type recent sales in the suburb.
    g = dossier.get('guide') or {}
    lo, hi = g.get('lower_aud'), g.get('upper_aud')
    ref = (lo + hi) / 2 if lo and hi else lo
    if ref and comps and comps.get('median'):
        med, p25, p75 = comps['median'], comps.get('p25'), comps.get('p75')
        pos = (ref / med - 1) * 100
        if p25 and ref < p25:
            verdict = 'Guide is below most recent same-type sales: looks good value, check why (condition, size, title)'
        elif p75 and ref > p75:
            verdict = 'Guide is above most recent same-type sales: needs a reason (size, newer, land)'
        else:
            verdict = 'Guide sits within the usual range of recent same-type sales'
        if not comps.get('fair_comparison'):
            verdict += '. Weak comparison: ' + comps['note']
        if own and ref < own[-1]['price'] * 0.9:
            verdict += f". The guide is {(1 - ref / own[-1]['price']) * 100:.0f}% below its own last sale (${own[-1]['price']:,}, {own[-1]['contract'][:7]}): likely a low auction guide or a condition problem"
        out['worth'] = dict(verdict=verdict, guide_vs_median_pct=round(pos, 1), median=med, p25=p25, p75=p75,
                            months=comps['months'], count=comps['count'],
                            last_sale_growth_pct=round((ref / own[-1]['price'] - 1) * 100, 1) if own else None)
    else:
        missing.append(('worth the price', 'needs a numeric guide and suburb same-type VG sales'))

    # Year built.
    year = dossier['fields'].get('year', {}).get('value')
    yb = enrich.year_built(block) if block else None
    age=dossier.get('building_age') or {}
    if age.get('status')=='CONFLICT':
        missing.append(('year built','Conflicting reported years: '+str(age.get('years'))+'; review age checklist'))
    elif age.get('year'):
        out['year_built']=dict(year=age['year'],basis='confirmed current-dwelling evidence' if age['status']=='CONFIRMED' else 'cached reported year, not certified')
    elif year and str(year).isdigit():
        out['year_built'] = dict(year=int(year), basis='listing facts')
    elif yb:
        out['year_built'] = yb
    else:
        missing.append(('year built', 'REA listing description and framework listing facts'))
    # NSW strata plan register (cache only, filled by framework_bridge.py strata): registration date, not a build year.
    try:
        from twice_weekly import strata_register
        sp = strata_register.market_field(dossier['address'], kind)
    except Exception:
        sp = None
    proxy=age.get('strata_age_proxy')
    if proxy:
        out['strata_age_proxy']=proxy
        out['strata_plan']=dict(status='MATCHED',plan=proxy['plan'],registered=proxy['registered'],flag=proxy.get('flag'),lots=(next((x.get('observation',{}).get('detail',{}).get('lots') for x in age.get('checklist',[]) if x['source']=='strata' and x.get('observation')),None)))
    elif sp:
        out['strata_plan'] = sp

    # Outgoings and wording.
    import listing_detail_cache as ldc
    fees=ldc.for_dossier(dossier)
    out['outgoing_evidence']=fees
    out['outgoings']={k:ldc.display(fees[k]) if fees[k]['status'] in ('REPORTED','PERIOD_UNKNOWN') else None for k in ldc.FIELDS}
    if dossier.get('campaigns'):
        import official_outgoings
        out['official_outgoing_estimates']=official_outgoings.estimate(dict(dossier,market=out),fees)
    if not dossier.get('campaigns'):
        # Ad-hoc manual reviews retain their original text-derived figures, without pretending
        # that a campaign has been archived or overwriting canonical inventory evidence.
        out['outgoings']={k:enrich.money_after(p,block) for k,p in [('strata',r'strata|body corporate|owners corp\w*'),('council_rates',r'council(?: rates)?'),('water_rates',r'water(?: rates)?')]}
        out.pop('outgoing_evidence',None)
    for field,label in [('strata','strata levies'),('council_rates','council rates'),('water_rates','water rates')]:
        if (field!='strata' or kind=='townhouse') and fees[field]['status'] not in ('REPORTED','PERIOD_UNKNOWN'):
            missing.append((label,'Cached listing fee evidence: '+fees[field]['status'].replace('_',' ').lower()))
    if fees['description_captures'] and not block:
        # Use the archived description for other existing framework text checks, without re-browsing.
        block=ldc.latest_description(dossier)
    import buyer_rules
    # Check each matching current campaign, even when a shorter card was already parsed.
    descriptions = [ldc.latest_description(dict(dossier,campaigns=[camp])) for camp in dossier.get('campaigns',[]) if fees.get('description_captures')]
    out['works'] = buyer_rules.signals(block,*descriptions,*(camp.get('advertised_price') for camp in dossier.get('campaigns',[])))
    out['listing_text'] = len(block)
    out['urgency_words'] = enrich.hits(block, enrich.URGENT) if block else []
    out['condition_words'] = enrich.hits(block, enrich.CONDITION) if block else []
    if not block:
        missing.append(('listing description', 'REA listing page not yet read in the signed-in Brave tab'))

    # Station and schools from framework notes.
    st = _latest_note(dossier, 'station')
    if st and isinstance(st['summary'], dict) and st['summary'].get('station'):
        out['station'] = st['summary']
    else:
        missing.append(('nearest station', 'TfNSW GTFS station list with the NSW address point'))
    sch = _latest_note(dossier, 'school_catchment') or _latest_note(dossier, 'schools')
    if sch:
        out['schools'] = sch['summary']
    else:
        missing.append(('schools', 'NSW catchment archive (housing_spatial) with the NSW address point'))

    # School evidence: cached school IDs and suburb options only. No network calls.
    import school_metrics
    if school:=school_metrics.for_address(dossier['address'],out.get('schools')):
        out['school_performance']=school
    # Land, floor and strata-lot areas use permanent evidence, not a suburb estimate.
    import property_size
    out['property_size']=property_size.for_dossier(dict(dossier,market=out))
    # Cached government market benchmarks only, for live active campaigns.
    if dossier.get('campaigns'):
        import independent_market as im
        import official_site_context as osc_active
        if osc_active.active(dossier):
            try:
                out['independent_market']=im.fields(dict(dossier,market=out))
                out['independent_market_rows']=im.report_rows(out['independent_market'])
            except (OSError,ValueError,KeyError,sqlite3.Error) as exc:
                out['independent_market_error']=type(exc).__name__

    import official_site_context as osc
    site=osc.for_dossier(dossier)
    if site:
        out['official_site_context']=site
        out['official_site_rows']=osc.report_rows(site)
    import official_extra_context as oec
    extra=oec.for_dossier(dossier)
    if extra:
        out['official_extra_context']=extra
        out['official_extra_rows']=oec.report_rows(extra)
        out.setdefault('official_site_rows',[]).extend(out['official_extra_rows'])

    # Travel time: the exact two-way trip comes from official_checks; without an address point, say so and give the suburb figure.
    if not dossier['fields'].get('commute'):
        missing.append(('two-way commute from the exact address', 'TfNSW trip planner via commute_official; needs the NSW address point'))
        if st := suburb_travel(suburb):
            out['suburb_travel'] = st

    # Suburb crime vs NSW average: framework note first, else BOCSAR all-suburb rates (twice_weekly/crime.py).
    if True: # Always use the shared current BOCSAR suburb snapshot.
        try:
            from twice_weekly import crime
            from twice_weekly.common import DATA, load
            doc = load(DATA / 'suburb_crime_rates.json', {})
            rec = crime.lookup(doc, suburb) if doc else None
        except Exception:
            rec = None
        if rec:
            out['crime'] = dict(rate_per_100k=rec['rate_per_100k'], vs_nsw_pct=rec['vs_nsw_pct'], above_nsw_average=rec['above_nsw_average'],
                                period=doc.get('period'), source='BOCSAR suburb recorded crime, all offences, per 100k (ABS 2021 population)',
                                small_population_warning=rec.get('small_population_warning'))
        else:
            missing.append(('crime vs NSW average', 'framework crime file and BOCSAR suburb data'))
    # Negotiation room from sold-vs-guide gaps and this home's signals.
    days = out.get('days_on_market', {}).get('days', 0)
    det = dict(urgency_words=out['urgency_words'], condition_words=out['condition_words'])
    own_n = [dict(price=o['price'], contract=o['contract']) for o in own]
    out['negotiation'] = enrich.negotiation(kind, lo, hi, comps or {}, dict(drop_pct=drop, days_seen=days), det, own_n)
    out['missing'] = [dict(field=f, looked=w) for f, w in missing]
    return out


def summary_line(m):
    parts = []
    if d := m.get('days_on_market'):
        parts.append(f"{d['days']} days on market")
    if (gc := m.get('guide_changes')) and gc['drop_pct']:
        parts.append(f"guide down {gc['drop_pct']}%")
    if w := m.get('worth'):
        parts.append(f"guide {w['guide_vs_median_pct']:+.0f}% vs suburb median")
    if s := m.get('station'):
        parts.append(f"{s['station']} {s['straight_km']} km")
    if (size:=m.get('property_size')) and size['land']['m2'] is not None:
        parts.append(f"land {size['land']['m2']:g} m²")
    if y := m.get('year_built'):
        parts.append(f"built {y.get('year') or y.get('basis')}")
    if t := m.get('suburb_travel'):
        parts.append(f"suburb ~{t['minutes_one_way']} min to Parramatta")
    if (n := m.get('negotiation')) and n.get('available'):
        parts.append(f"target ${n['target_price']:,}")
    return ' · '.join(parts)


def render(m, E):
    rows = []
    def li(label, value):
        rows.append(f'<li><b>{E(label)}</b> · {value}</li>')
    if size:=m.get('property_size'):
        li('Size availability',E(size.get('size_availability',size['status']).replace('_',' ').title()))
        li('REA size check',E(size.get('rea_size_review_status','NOT_CHECKED').replace('_',' ').title()))
        for field,label in [('land','Land area'),('floor','Internal / reported floor area'),('strata_lot','Strata lot area'),('advertised_area','Unclassified advertised area'),('historical_area','Historical sale area')]:
            q=size[field]
            li(label,E(f"{q['m2']:g} m² — {q['basis']}"+(' — conflicting evidence: verify' if q['status']=='CONFLICT_REVIEW' else '')+' · '+str(q['reference'])) if q['m2'] is not None else 'Not available')
    if independent:=m.get('independent_market_rows'):
        for row in independent:
            li(row['label'], E(row['value']+(' · '+row['source'] if row.get('source') else '')))
    if site:=m.get('official_site_rows'):
        for row in site:
            li(row['label'],E(row['value']+' · '+row['date']+(' · '+row['source'] if row.get('source') else '')))
        li('Planning and terrain scope', E('Public mapped point evidence only. Not a survey, title, road-level comparison or planning certificate. Other overlays and SEPP controls may apply.'))
    if d := m.get('days_on_market'):
        li('Days on market', E(f"{d['days']} days since {d['since']} ({d['basis']})"))
    gc = m.get('guide_changes') or {}
    if gc.get('first'):
        text = f"First {gc['first']} on {gc['first_date']}, latest {gc['latest']}"
        if gc['changes']:
            text += '. Changes: ' + '; '.join(f"{c['date']} {c['before']} → {c['after']}" for c in gc['changes'])
        li('Guide changes', E(text + (f". Down {gc['drop_pct']}% overall" if gc['drop_pct'] else '. No drop recorded')))
    for camp in m.get('campaign_history',[]):
        li('REA campaign '+camp['listing_id'], E(camp['lane'] or 'Unknown'))
        li('Complete observed campaign guide history', E('; '.join(o['seen_at']+' '+str(o['price_text']) for o in camp['observations'])))
        li('Observed campaign price changes', E('; '.join(e['date']+' '+str(e['before'])+' → '+str(e['after']) for e in camp['events']) or 'None recorded'))
    if m.get('own_sales'):
        li('Own past sales', E('; '.join(f"${o['price']:,} ({o['contract'][:7]})" for o in m['own_sales'])))
    if s := m.get('suburb_sales'):
        if s.get('median'):
            li(f"Recent {m['kind']} sales in {m['suburb']}", E(f"{s['count']} in {s['months']} months, median ${s['median']:,}" +
               (f", middle half ${s['p25']:,}–${s['p75']:,}" if s.get('p25') else '') + f" ({s['note']})"))
            if s.get('latest'):
                li('Latest of those', E('; '.join(f"{x['address']} ${x['price']:,} {x['contract']}" for x in s['latest'][:4])))
    if t := m.get('suburb_trend'):
        if t.get('change_pct') is not None:
            li('Suburb 12-month change', E(f"{t['change_pct']:+.1f}% (median ${t['median_last_12m']:,} vs ${t['median_prior_12m']:,})"))
    if w := m.get('worth'):
        li('Worth the price?', E(f"{w['verdict']}. Guide {w['guide_vs_median_pct']:+.1f}% vs median" +
           (f"; {w['last_sale_growth_pct']:+.1f}% on its last sale" if w.get('last_sale_growth_pct') is not None else '')))
    if y := m.get('year_built'):
        li('Year built', E(f"{y.get('year') or ''} ({y.get('basis')})"))
    if (sp := m.get('strata_plan')) and sp.get('status') == 'MATCHED':
        li('Strata plan', E(f"{sp['plan']} registered {sp.get('registered')}, {sp.get('lots')} lots (NSW strata register; "
                            f"registration date, not a certified build year)" + (f". {sp['flag']}" if sp.get('flag') else '')))
    elif sp and sp.get('status') == 'NO_MATCH':
        li('Strata plan', E('None found at this street address in the NSW strata register (could be Torrens or community '
                            'title, or the register uses another address)'))
    elif sp and sp.get('status') == 'AMBIGUOUS':
        li('Strata plan', E('Several plans at this address in the NSW strata register: ' +
                            '; '.join(f"{p['plan']} registered {p['registered']}" for p in (sp.get('plans') or [])[:4])))
    if fees:=m.get('outgoing_evidence'):
        import listing_detail_cache as ldc
        for field,label in [('strata','Strata levy'),('council_rates','Council rates'),('water_rates','Water rates')]:
            q=fees[field]
            li(label,E(ldc.display(q)+((' · '+str(q.get('captured_at',''))[:10]) if q.get('captured_at') else '')))
        if fees.get('annual_total_aud') is not None:
            li('Known annual rates and levy total', E(f"AUD {fees['annual_total_aud']:,.2f} — excludes other ownership costs"))
        li('Listing description archive',E('; '.join(x['coverage'].replace('_',' ').title()+' '+x['captured_at'][:10] for x in fees['description_captures']) or 'Not captured'))
    if est:=m.get('official_outgoing_estimates'):
        w=est['water'];co=est['council']
        li('Sydney Water tariff scenario (not a bill)', E(f"{'EXPIRED REFERENCE — ' if w['status']=='EXPIRED_TARIFF_REFERENCE' else ''}AUD {w['metered_without_stormwater']:.2f}–{w['metered_with_stormwater']:.2f} per 92-day quarter, metered water + wastewater, possible stormwater. Excludes usage; provider and connections unverified. {w['financial_year']}"))
        if co['status']=='EXPIRED_RATE_YEAR_REFERENCE':
            li('Official council calculation', E('Expired rate-year reference; refresh required'))
        elif co.get('ordinary_annual_aud') is not None:
            li('Calculated ordinary council rate only', E(f"AUD {co['ordinary_annual_aud']:,.2f}/year; {co['council']}; excludes waste and other charges; category must be confirmed."))
        elif co.get('ordinary_minimum_scenario_aud') is not None:
            li('Council category minimum (not actual rate)', E(f"AUD {co['ordinary_minimum_scenario_aud']:,.2f}/year; {co['council']}; individual rate not established."))
        else:li('Official council calculation', E(co['status'].replace('_',' ').title()))
        if co['status']!='EXPIRED_RATE_YEAR_REFERENCE' and co.get('standard_service_scenario_aud') is not None:
            li('Council standard-service scenario (not notice)',E(f"AUD {co['standard_service_scenario_aud']:,.2f}/year; {co['standard_service_note']}"))
        li('Independent strata levy', E('Not established — individual notice or levy certificate required'))
    o = {k: v for k, v in (m.get('outgoings') or {}).items() if v}
    if o and not m.get('outgoing_evidence'):
        li('Outgoings in listing', E(', '.join(f"{k.replace('_', ' ')} {v}" for k, v in o.items())))
    if s := m.get('station'):
        li('Nearest station', E(f"{s['station']}, {s['straight_km']} km" + (f", {s['walk_minutes']} min walk" if s.get('walk_minutes') else '')))
    if m.get('schools'):
        li('Schools', E(m['schools']))
    if m.get('school_performance'):
        import school_metrics
        li('Public primary', E(school_metrics.stage_text(m['school_performance'],'primary')))
        li('Public secondary', E(school_metrics.stage_text(m['school_performance'],'secondary')))
        li('School comparison basis', E(m['school_performance']['academic_note']))
        li('Verify enrolment catchment', '<a href="https://schoolfinder.education.nsw.gov.au/">NSW School Finder</a>')

    if t := m.get('suburb_travel'):
        li('Travel to Parramatta (suburb level)', E(f"About {t['minutes_one_way']} min one way from the suburb centre ({t['basis']})"))
    if c := m.get('crime'):
        li('Suburb crime', E(f"{c['rate_per_100k']:,.0f} per 100k, {c['vs_nsw_pct']:+.0f}% vs NSW average ({c['period']}; {c['source']})"))
    if m.get('urgency_words'):
        li('Seller-pressure wording', E(', '.join(w['word'] for w in m['urgency_words'])))
    n = m.get('negotiation') or {}
    if n.get('available'):
        li('Negotiation room', E(f"About {n['room_pct']}% off ${n['reference_price']:,}: model target ${n['target_price']:,}, model opening estimate ${n['opening_offer']:,}. " +
           ' '.join(n['reasons']) + ' ' + n['note']))
    elif n:
        li('Negotiation room', E(n.get('why', '')))
    for x in m.get('missing', []):
        li('Not found: ' + x['field'], E('looked in ' + x['looked']))
    return '<details open><summary>Market, value and negotiation</summary><ul>' + ''.join(rows) + '</ul></details>'
