#!/usr/bin/env python3
"""Compact data for the phone page (Home shortlist artifact) from one framework review.json.

Homes kept: everything that fits the owner's search limits ($1M, 3/1/1, 90 min, still listed, no hold), in three groups:
  0 exact two-way trip (owner_scope in framework_bridge.coverage)
  1 no NSW address point: other limits met, suburb travel within 90 min (suburb level)
  2 no street address on REA: suburb-level checks only (housing_review.suburb_level)
The saved-policy strict screen is a label only. No listing links or listing-page text are written.
Supplementary provider findings (free_provider_review.evidence: Proplo, Knest, PropRadar, DropBee, Property Rove) are read
from the dossier, or from the stored evidence files when the review predates them. Dated cross-checks only, never clearance.
Usage: python3 twice_weekly/phone_page_data.py [review.json] > out.json
"""
import json, re, sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent


def k(v):
    return round(v / 1000) if v else None


def hazard(d, check, cache=None):
    # Legal and contract holds are displayed separately in holds; they are not point hits.
    import hazard_reconciliation as hz
    from listing_facts import address_key
    return hz.resolve(d,address_key(d['address']),cache or {})[check]['code']


PROVIDER_CODES = {'Proplo': 'PL', 'Knest AI': 'KN', 'PropRadar': 'PR', 'DropBee': 'DB', 'Property Rove': 'RV'}
KNEST_KEYS = ('land_m2', 'backyard_aspect', 'last_sale_display', 'pocket_median_display', 'hazards_display',
              'zoning_display', 'primary_school', 'secondary_school', 'lot_gradient_display_m', 'privacy')


def provider_cols(items, guide_hi, street):
    """pv: newest finding per provider as [code, date, payload]; pvw: Proplo mid vs guide top (%); pvf: 1 = Proplo not usable here."""
    newest = {}
    for e in items or []:
        if e.get('status', '').startswith('FAILED') or e.get('provider') not in PROVIDER_CODES:
            continue
        code = PROVIDER_CODES[e['provider']]
        if code == 'KN' and code in newest and newest[code][1] == e['observed_on'] and 'land_score' not in (e.get('summary') or {}):
            continue                    # keep the full free report over the same-day preview
        if code not in newest or e['observed_on'] >= newest[code][1]:
            s = e.get('summary')
            if code == 'PL':
                s = [k(s.get('low')), k(s.get('mid')), k(s.get('high'))]
            elif code == 'KN' and isinstance(s, dict):
                s = {x: s[x] for x in KNEST_KEYS if s.get(x) not in (None, '')}
            newest[code] = [code, e['observed_on'], s]
    pv = sorted(newest.values()) or None
    pl = newest.get('PL')
    pvw = round((pl[2][1] * 1000 / guide_hi - 1) * 100, 1) if pl and pl[2][1] and guide_hi else None
    # Unit or strata address: Proplo gave house-level figures (5/66 Barry St $1.095m vs its own $600k sale in Jan 2024, tested 13 Dec).
    pvf = (1 if '/' in street else 0) if pl else None
    return dict(pv=pv, pvw=pvw, pvf=pvf)


def strata_col(sp):
    """NSW strata register (market_context strata_plan): [plan, registration year, lots, flag] / 'N' none / 'A' several."""
    if not sp:
        return None
    if sp.get('status') == 'MATCHED':
        return [sp.get('plan'), int(sp['registered'][:4]) if sp.get('registered') else None, sp.get('lots'), 1 if sp.get('flag') else 0]
    return {'NO_MATCH': 'N', 'AMBIGUOUS': 'A'}.get(sp.get('status'))


def main(path=None):
    path = Path(path) if path else max((ROOT / 'reports/housing_reviews').glob('*/review.json'), key=lambda p: p.stat().st_mtime)
    rep = json.loads(path.read_text())
    sys.path.insert(0, str(ROOT))
    from twice_weekly import crime
    import hazard_reconciliation as hz, sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(hz.DB.resolve().as_uri()+'?mode=ro',uri=True)) as hazard_db: hazard_cache=hz.current(hazard_db)
    crime_doc = json.loads((ROOT / 'data/search_twice_weekly/suburb_crime_rates.json').read_text())
    st_idx, sc_idx, sub_idx = {}, {}, {}
    ix = lambda table, v: None if not v else table.setdefault(v, len(table))
    rows = []
    import free_provider_review
    from listing_facts import address_key
    stored = free_provider_review.evidence(SimpleNamespace(root=ROOT, key=address_key))

    def market_cols(m, guide_lo, guide_hi):
        sales = m.get('suburb_sales') or {}
        w = m.get('worth') or {}
        verdict = w.get('verdict', '')
        wc = 'B' if verdict.startswith('Guide is below') else 'A' if verdict.startswith('Guide is above') else 'W' if verdict else None
        own = [[k(o['price']), o['contract'][:7]] for o in m.get('own_sales') or []]
        dom = m.get('days_on_market') or {}
        gc = m.get('guide_changes') or {}
        changes = [[c['date'][:10], k(c['low_change']) if c.get('low_change') else None] for c in gc.get('changes') or []]
        stn = m.get('station') or {}
        yb = m.get('year_built') or {}
        out = m.get('outgoings') or {}
        n = m.get('negotiation') or {}
        cr = m.get('crime') or {}
        text = bool(m.get('listing_text'))
        cond = ''.join(sorted({'S' if re.search(r'crack|struct|subsid|movement|underpin', x.get('word', ''), re.I) else
                               'M' if re.search(r'mould|mold|damp|moist|leak|water', x.get('word', ''), re.I) else 'C'
                               for x in m.get('condition_words') or []})) if text else None
        return dict(sm=k(sales.get('median')), sc=sales.get('count'), smo=sales.get('months'), sf=1 if sales.get('fair_comparison') else 0,
                    wc=wc, wp=w.get('guide_vs_median_pct'), own=own, dom=dom.get('days'), db='L' if dom.get('basis') == 'REA date listed' else 'F' if dom else None,
                    gch=changes, gd=gc.get('drop_pct') or 0,
                    st=ix(st_idx, stn.get('station')), sk=stn.get('straight_km'), sw=stn.get('walk_minutes'),
                    yb=yb.get('year'), ybb=yb.get('basis'), sl=out.get('strata'), cr_=out.get('council_rates'), cond=cond,
                    nt=k(n.get('target_price')) if n.get('available') else None, no=k(n.get('opening_offer')) if n.get('available') else None,
                    nr=n.get('room_pct') if n.get('available') else None,
                    cp=cr.get('vs_nsw_pct'), urg=1 if m.get('urgency_words') else 0, spr=strata_col(m.get('strata_plan')))

    def scope_ok(d):
        g = d['guide']; lay = d['fields'].get('layout', {}).get('value') or [None] * 3
        return (bool(g.get('lower_aud')) and (g.get('upper_aud') or g['lower_aud']) <= 1_000_000
                and all(v is not None and v >= n for v, n in zip(lay, (3, 1, 1)))
                and not d['blockers'] and not d['decision'].startswith('Inactive'))

    from buyer_rules import sortkey
    for key, d in sorted(rep['dossiers'].items(),key=lambda pair:sortkey(pair[1])):
        if not rep.get('incremental') and not scope_ok(d):
            continue
        m = d.get('market') or {}
        c = d['fields'].get('commute', {}).get('value')
        if c:
            if not rep.get('incremental') and max(c) > 90:
                continue
            group = 0
        else:
            t = (m.get('suburb_travel') or {}).get('minutes_one_way')
            if not rep.get('incremental') and (not t or t > 90):
                continue
            group = 1 if t else 3
        lay = d['fields']['layout']['value']
        crime_note = next((n['summary'] for n in d['notes'] if n['check'] == 'crime' and n['severity'] in ('evidence', 'review')), None)
        sch = m.get('schools') if isinstance(m.get('schools'), dict) else {}
        mc = market_cols(m, d['guide']['lower_aud'], d['guide']['upper_aud'])
        mc['size']=m.get('property_size')
        mc['fees']=m.get('outgoing_evidence')
        mc['officialfees']=m.get('official_outgoing_estimates')
        mc['officialsite']=m.get('official_site_rows')
        mc['independentmarket']=m.get('independent_market_rows')
        mc['campaigns']=m.get('campaign_history')
        mc['decision']=d.get('decision')
        mc['holds']=d.get('blockers')
        mc['schoolperf']=m.get('school_performance')
        if mc['schoolperf']:
            from school_metrics import stage_text
            mc['schooltext']=[stage_text(mc['schoolperf'],t) for t in ('primary','secondary')]
        age=d.get('building_age') or {}
        mc['yas']=age.get('age_coverage') or ('REPORTED' if mc.get('yb') else 'UNKNOWN')
        mc['yah']=[str(o.get('detail',{}).get('note','')) for o in age.get('observations',[]) if isinstance(o.get('detail'),dict) and o['detail'].get('age_hint_kind')][:4]
        if age.get('status')=='CONFLICT':
            mc['yb']=None
            mc['ybb']='Conflicting construction evidence: '+str(age.get('years') or [])+'; current dwelling identity may require verification'
        ev = d['free_provider_evidence'] if 'free_provider_evidence' in d else stored.get(key, [])
        mc.update(provider_cols(ev, d['guide']['upper_aud'] or d['guide']['lower_aud'], d['address'].split(',')[0]))
        if mc['cp'] is None:            # framework crime note has no NSW comparison: use the same BOCSAR all-suburb file
            rec = crime.lookup(crime_doc, market_context_suburb(d['address'])) if crime_doc else None
            mc['cp'] = rec['vs_nsw_pct'] if rec else (crime_note or {}).get('vs_nsw_pct') if isinstance(crime_note, dict) else None
        q=d.get('opportunity') or {}
        mc.update(lane=q.get('lane'),score=q.get('score'),auction=q.get('auction'),works=q.get('works'),no_text=q.get('description_missing') or q.get('partial_text'),reason=(m.get('negotiation') or {}).get('why'),warnings=q.get('cautions'),verify=q.get('verification'),inactive=not __import__('official_site_context').active(d))
        rows.append(dict(g=group, a=d['address'], s=ix(sub_idx, market_context_suburb(d['address'])), t=(d.get('category') or '')[:1].upper(),
                         l=lay, lo=k(d['guide']['lower_aud']), hi=k(d['guide']['upper_aud']), x=d['strict']['result'][:1],
                         tr=[round(v,1) for v in c] if c else None, stv=(m.get('suburb_travel') or {}).get('minutes_one_way'),
                         fl=hazard(d, 'flood', hazard_cache), bf=hazard(d, 'bushfire', hazard_cache),
                         sp=ix(sc_idx, ((sch.get('primary') or [{}])[0]).get('school')), ss=ix(sc_idx, ((sch.get('secondary') or [{}])[0]).get('school')),
                         sch=1 if m.get('schools') else 0, **mc))
    for x in rep.get('suburb_level') or []:
        if not x['owner_scope']['result'].startswith('WITHIN'):
            continue
        m = x['market']
        mc = market_cols(m, x['guide']['lower_aud'], x['guide']['upper_aud'])
        mc.update(pv=None, pvw=None, pvf=None)   # providers need an exact street address
        addr = re.sub(r'^address available on request', 'Address on request', x['listing'], flags=re.I)
        rows.append(dict(g=2, a=addr, s=ix(sub_idx, x['suburb']), t=(x.get('category') or '')[:1].upper(), l=x['layout'],
                         lo=k(x['guide']['lower_aud']), hi=k(x['guide']['upper_aud']), x='-', tr=None,
                         stv=(m.get('suburb_travel') or {}).get('minutes_one_way'), fl=None, bf=None, sp=None, ss=None, sch=0, **mc))
    cols = ['g', 'a', 's', 't', 'l', 'lo', 'hi', 'x', 'tr', 'stv', 'cp', 'sm', 'sc', 'smo', 'sf', 'wc', 'wp', 'own', 'dom', 'db',
            'gch', 'gd', 'st', 'sk', 'sw', 'yb', 'fl', 'bf', 'sp', 'ss', 'sch', 'sl', 'cr_', 'cond', 'nt', 'no', 'nr', 'urg',
            'pv', 'pvw', 'pvf', 'spr', 'ybb', 'yas', 'yah', 'schoolperf', 'schooltext', 'campaigns', 'decision', 'holds', 'size', 'fees', 'officialfees', 'officialsite', 'independentmarket','lane','score','auction','works','no_text','reason','warnings','verify','inactive']
    inv = lambda t: [v for v, _ in sorted(t.items(), key=lambda kv: kv[1])]
    doc = dict(inventory_run=rep.get('inventory_run'),review=str(path.parent.name), date=rep['date'], incremental=bool(rep.get('incremental')), unresolved=[dict(address=r['input'],reason=r.get('reason')) for r in rep['inputs'] if not r.get('key')] if rep.get('incremental') else [], cols=cols, rows=[[r.get(c) for c in cols] for r in rows],
               stations=inv(st_idx), schools=inv(sc_idx), suburbs=inv(sub_idx))
    sys.stdout.write(json.dumps(doc, ensure_ascii=True, separators=(',', ':')))


def market_context_suburb(address):
    tail = address.split(',')[-1].strip()
    return re.sub(r'\s+(?:NSW\s*)?\d{4}$|\s+NSW$', '', tail, flags=re.I).strip()


if __name__ == '__main__':
    main(*sys.argv[1:])
