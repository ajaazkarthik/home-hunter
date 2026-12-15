#!/usr/bin/env python3
"""Feed the twice-weekly REA search into the framework that already exists, instead of replacing it.

Added 13 Dec 2026 after the owner's feedback: the search must run through his framework (hunter.py review /
housing_review), not a thinner new enrichment.

  checks   For every priced home within $1M that passes the crime rule and has a street address:
           housing_sources.official_checks (nsw_official_parcels address point + cadastre, hazard_rail flood and
           bushfire overlays, commute_official two-way TfNSW trip to central Parramatta) and hazard_rail.rail
           (nearest Sydney Trains / NSW TrainLink station, straight-line km and walking route). Cached 7 days.
  batch    Write data/search_twice_weekly/rea_search_batch_<date>.json in hunter.py review's input format.
  review   Store the checks as framework notes (intake DB backed up first), write the batch, then run the
           canonical `hunter.py review --input <batch> --live-limit 2000`: condition_checks, crime, owner policy and
           negotiation screens, price_history, sale_archive, housing_spatial schools, and market_context (days on
           market, guide changes, VG suburb sales, worth check, year built, outgoings, station, negotiation room).
           Publishes reports/housing_reviews/<id>/ and reports/housing_review_current.html like any review.
  proplo   Houses only (no unit or townhouse addresses: Proplo gave house-level figures for them, 13 Dec test), one
           guarded LightPanda lookup at a time through personal_provider_lookup, skipping any address with a Proplo
           result or failed attempt inside fact_cache_days. Off until the owner sets config.json proplo_auto=true.
           Results are dated cross-checks in data/free_valuation_observations.json that the review shows per home.

No REA access here."""
import argparse, datetime, fcntl, json, re, shutil, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, ROOT, load, save, stamp as now
from twice_weekly import enrich
from twice_weekly.read_all_details import pending

CHECKS = DATA / 'framework_checks.json'
REVIEW = DATA / 'framework_review_latest.json'
LOG = DATA / 'framework_progress.log'
BATCH_NAME = 'data/search_twice_weekly/rea_search_batch_{date}.json'
NO_STREET = re.compile(r'^\s*(lot\b|address available)|available on request', re.I)
_lock = threading.Lock()


def log(msg):
    line = f"{datetime.datetime.now():%H:%M:%S} {msg}"
    print(line, flush=True)
    with _lock, LOG.open('a') as f:
        f.write(line + '\n')


def lookup_address(addr):
    """Address string the official address layer can match: first number of a range (88-90 -> 88)."""
    return re.sub(r'^((?:\w+\s*/\s*)?\d+[A-Za-z]?)\s*-\s*\d+[A-Za-z]?\b', r'\1', addr.strip())


def homes(max_age_days=None):
    from property_incremental import plan
    keep, counts = plan(max_age_days=max_age_days)
    return keep, []

def run_checks(limit=None, workers=3, max_age_days=None):
    from housing_sources import official_checks
    import hazard_rail
    cache = load(CHECKS, {})
    keep, skipped = homes(max_age_days=max_age_days)
    from property_incremental import record_attempt
    from listing_facts import address_key
    todo = list({address_key(c['address']): c for c in keep if c['_needs_checks']}.values())
    if limit:
        todo = todo[:limit]
    log(f"CHECKS incremental: {len(keep)} eligible listings; {len(todo)} new or due addresses")
    if not todo:
        return cache
    stations, sources = hazard_rail.station_feed() if any('station' in c['_required_fields'] for c in todo) else ([],[])

    def one(c):
        try:
            notes = official_checks(c['address'],fields=c['_required_fields'],cached_point=c['_cached_point'])
        except Exception as exc:                       # one bad address never stops the batch
            notes = [dict(check=field,summary='Official lookup failed: '+type(exc).__name__,
                          source='housing_sources.official_checks',date=now()[:10],severity='unavailable') for field in c['_required_fields']]
        return c, notes

    done = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for c, notes in pool.map(one, todo):
            point = next((n['summary'] for n in notes if n['check'] == 'parcel' and isinstance(n['summary'], dict)
                          and n['summary'].get('lat')), None)
            rail = {'status': 'UNKNOWN — no exact address point'}
            station = next((n['summary'] for n in notes if n['check'] == 'station' and isinstance(n['summary'], dict)), None)
            if station:                                 # official_checks now includes the station (13 Dec)
                rail = station
            elif point and 'station' in c['_required_fields']:
                rail = hazard_rail.rail({'lat': point['lat'], 'lon': point['lon']}, stations)
                time.sleep(1.1)                         # public walking-route service: one request a second
            old=cache.get(c['address'],{});merged=list(old.get('notes',[]))
            merged.extend(n for n in notes if n not in merged)
            if not station and old.get('rail'):rail=old['rail']
            cache[c['address']] = dict(date=now()[:10], listing_id=c['listing_id'], lookup=c['address'], notes=merged, rail=rail)
            save(CHECKS,cache)
            record_attempt(c['address'],merged)
            done += 1
            states = {n['check']: n['severity'] for n in notes}
            log(f"CHECK {done}/{len(todo)} {c['address']} | parcel {states.get('parcel','-')} flood {states.get('flood','-')} "
                f"bushfire {states.get('bushfire','-')} commute {states.get('commute','-')} | station {rail.get('station','-')} "
                f"{rail.get('straight_km','')} km | {(time.time()-t0)/done:.1f} s each")
            if done % 20 == 0:
                save(CHECKS, cache)
    save(CHECKS, cache)
    log(f"CHECKS done: {done} in {(time.time()-t0)/60:.1f} min")
    return cache


HOUSE_TYPES = re.compile(r'\bhouse\b', re.I)
NOT_HOUSE = re.compile(r'townhouse|villa|unit|apartment|duplex|terrace|semi', re.I)


def postcodes():
    rows = load(ROOT / 'data/suburb_discovery_universe.json', {}).get('rows', [])
    return {r['suburb'].lower(): r['postcode'] for r in rows if r.get('suburb') and r.get('postcode')}


def proplo_todo(keep, recent_keys, pc):
    """Houses with an exact street address, a known postcode and no Proplo result or attempt in the reuse window."""
    from listing_facts import address_key
    out = []
    for c in keep:
        kind = f"{c.get('property_type') or ''} {c.get('url_type') or ''}"
        street, _, suburb = lookup_address(c['address']).partition(',')
        suburb = suburb.strip()
        if not HOUSE_TYPES.search(kind) or NOT_HOUSE.search(kind) or '/' in street or not suburb:
            continue
        if (c.get('price_high') or c.get('price_low') or 0) > 1_000_000:   # owner limit: guide top within $1M
            continue
        if address_key(f"{street}, {suburb}") in recent_keys or suburb.lower() not in pc:
            continue
        out.append((street.strip(), suburb, pc[suburb.lower()]))
    return out


def run_proplo(force=False, limit=None, pause=2.0, max_failures=3):
    cfg = load(ROOT / 'config.json', {})
    if not (cfg.get('proplo_auto') or force):
        log('PROPLO switched off (config.json proplo_auto is false); no lookups made')
        return []
    from listing_facts import address_key
    import personal_provider_lookup as pl
    days = int(cfg.get('fact_cache_days', 30))
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    obs = load(ROOT / 'data/free_valuation_observations.json', {})
    recent = {address_key(r['address'].rsplit(' NSW', 1)[0]) for r in obs.get('records', []) + obs.get('attempts', [])
              if r.get('address') and str(r.get('as_of', ''))[:10] >= cutoff}
    keep, _ = homes()
    todo = proplo_todo([c for c in keep if c['_work_lane']=='NEW_DWELLING'], recent, postcodes())
    if limit:
        todo = todo[:limit]
    log(f"PROPLO start: {len(todo)} houses to look up ({len(recent)} addresses already have a result in {days} days)")
    done, failures, got = 0, 0, []
    t0 = time.time()
    for street, suburb, postcode in todo:
        try:
            item = pl.lookup(street, suburb, postcode)
            pl.save(item)
            got.append(item)
            failures = 0
            log(f"PROPLO {done + 1}/{len(todo)} {street}, {suburb}: ${item['mid']:,} (${item['low']:,}-${item['high']:,})")
        except Exception as exc:                       # one bad address never stops the batch
            failures += 1
            pl.save_attempt(f"{street}, {suburb} NSW {postcode}", 'FAILED_' + type(exc).__name__)
            log(f"PROPLO {done + 1}/{len(todo)} {street}, {suburb}: no result ({type(exc).__name__})")
            if failures >= max_failures:
                log(f"PROPLO stopped after {failures} failures in a row; the rest wait for the next run")
                break
        done += 1
        time.sleep(pause)
    log(f"PROPLO done: {len(got)} estimates, {done - len(got)} without, {(time.time() - t0) / 60:.1f} min")
    return got


def run_strata():
    """NSW strata plan register for every strata home with a street address (townhouse, villa, unit or a
    unit number). Cached: matches kept a year, misses retried after fact_cache_days."""
    from twice_weekly import strata_register
    keep, _ = homes()
    addrs = [c['address'] for c in keep
             if c['_work_lane']!='IDENTITY_REVIEW' and strata_register.is_strata(c['address'], c.get('property_type') or c.get('url_type') or '')]
    import building_age as age
    with age.connect() as c:
        addrs=[a for a in addrs if not strata_register.cached(a) and not any(o['source']=='strata' and o['status'] in ('EVIDENCE','NO_MATCH','NOT_APPLICABLE','BLOCKED') for o in age.records(c,a))]
    return strata_register.refresh(addrs, log=log) if addrs else {} 


def rows_for(keep, run_date):
    """hunter.py review input rows. full_card_text is the agent's description only (plus REA's date listed),
    so condition_checks scans the listing and not page menus or other listings."""
    rows = []
    for c in keep:
        det = load(enrich.DETAILS / f"{c['listing_id']}.json", {})
        yb = det.get('year_built') or {}
        row = dict(address=c['address'], url=c['url'], type=c.get('property_type') or c.get('url_type') or '',
                   price=c['price_text'], beds=c.get('beds'), bathrooms=c.get('baths'), parking=c.get('cars'),
                   availability=c.get('banner') if re.search(r'\b(?:under offer|under contract|sold|withdrawn)\b',str(c.get('banner') or ''),re.I) else 'Observed in REA sale search; availability not independently verified',
                   observed_on=run_date, _input_file=BATCH_NAME.format(date=run_date.replace('-', '')))
        text = det.get('description') or det.get('description_excerpt')
        if not det.get('description'):
            import listing_detail_cache as ldc
            archived=ldc.latest_description(dict(address=c['address'],campaigns=[dict(listing_id=c['listing_id'])]))
            if archived:text=archived
        if text:
            row['full_card_text'] = (f"DATE LISTED: {det['date_listed']}\n" if det.get('date_listed') else '') + text
        if yb.get('year') and yb.get('basis') == 'stated in listing':
            row['year'] = yb['year']
        rows.append(row)
    return rows


def history_rows(listing_ids):
    """First seen and every price the twice-weekly search recorded, per listing (data/search_twice_weekly/listing_history.sqlite)."""
    import sqlite3
    db = DATA / 'listing_history.sqlite'
    out = {}
    if not db.exists():
        return out
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    for lid in listing_ids:
        first = c.execute('SELECT first_seen FROM listings WHERE listing_id=?', (lid,)).fetchone()
        obs = [dict(r) for r in c.execute('SELECT seen_at, price_text, price_low, price_high FROM observations WHERE listing_id=? '
                                          'ORDER BY seen_at', (lid,))]
        out[lid] = dict(first_seen=first['first_seen'] if first else None, price_observations=obs)
    return out


def write_batch():
    """Strictly eligible listings only; preserve original capture and exact campaign ID."""
    keep, _ = homes()
    latest = load(DATA / 'search_latest.json')
    run_date = str(latest['run_at'])[:10]
    path = ROOT / BATCH_NAME.format(date=run_date.replace('-', ''))
    rows=rows_for(keep,run_date)
    for c,row in zip(keep,rows):
        row.update(listing_id=c['listing_id'], search_run=latest['run_at'], work_lane=c['_work_lane'], land_m2=c.get('land_m2'), floor_m2=c.get('floor_m2'))
    save(path,rows)
    log(f"BATCH {len(rows)} eligible listing IDs -> {path.name}")
    return path

def store_checks():
    """Store the pre-run official checks (incl. station) as framework notes so hunter.py review skips them today."""
    import housing_review as hr
    cache = load(CHECKS, {})
    keep, _ = homes()
    intake = ROOT / 'data/housing_intake.sqlite'
    backup = ROOT / 'backups' / f"housing_intake.sqlite.bak_{datetime.date.today():%Y%m%d}_twice_weekly"
    if intake.exists() and not backup.exists():
        shutil.copy2(intake, backup)
        log(f"backed up framework intake database to {backup.name}")
    db = hr.connect(intake)
    try:
        notes = []
        for c in keep:
            hit = cache.get(c['address'], {})
            recs = list(hit.get('notes', []))
            rail = hit.get('rail') or {}
            if recs and not any(n['check'] == 'station' for n in recs):
                recs.append(dict(check='station', summary=rail, source='TfNSW GTFS stations; OSM walking route',
                                 date=hit['date'], severity='evidence' if rail.get('station') else 'unavailable'))
            notes += [dict(kind='note', address=c['address'], record=n) for n in recs]
        hr.save(db, notes)
    finally:
        db.close()
    log(f"stored {len(notes)} official check notes")


def run_review(live_limit=2000):
    """The canonical framework run: hunter.py review --input <batch> (housing_review.main).
    Live official checks and the school/crime spatial match run for every home; ones already checked today are skipped."""
    import housing_review as hr
    store_checks()
    batch = write_batch()
    log(f"REVIEW start: hunter.py review --input {batch.name} --live-limit {live_limit}")
    t0 = time.time()
    report = hr.main(['--input', str(batch), '--incremental', '--live-limit', str(live_limit)])
    log(f"REVIEW done in {(time.time()-t0)/60:.1f} min: {report['counts']}")
    REVIEW.write_text(json.dumps(dict(batch=str(batch.relative_to(ROOT)), date=report['date'], counts=report['counts']), ensure_ascii=False))
    return report


def coverage(review_json=None):
    """Field-by-field check of the latest framework review against the owner's 12 and 13 Dec request."""
    folder = Path(review_json).parent if review_json else max((ROOT / 'reports/housing_reviews').glob('*/review.json'), key=lambda p: p.stat().st_mtime).parent
    rep = json.loads((folder / 'review.json').read_text())
    ds = list(rep['dossiers'].values())
    def notes(d, check, ok=('evidence', 'hold', 'review')):
        return [n for n in d['notes'] if n['check'] == check and n['severity'] in ok]
    m = lambda d: d.get('market') or {}
    def commute_ok(d):
        c = d['fields'].get('commute', {}).get('value')
        return bool(c) and d.get('category') in ('house','townhouse') and max(c) <= (60 if d['category']=='townhouse' else 90)
    tests = {
        'price shown on REA': lambda d: bool(d['guide'].get('lower_aud')),
        'price history (guide ledger)': lambda d: any(g.get('low') for g in d['price_history']['guides']),
        'own past sales': lambda d: bool(m(d).get('own_sales')),
        'days on market': lambda d: bool(m(d).get('days_on_market')),
        'days on market from REA date listed': lambda d: (m(d).get('days_on_market') or {}).get('basis') == 'REA date listed',
        'guide changes recorded': lambda d: bool((m(d).get('guide_changes') or {}).get('changes')),
        'guide down 10% or more': lambda d: (m(d).get('guide_changes') or {}).get('drop_pct', 0) >= 10,
        'suburb same-type sales': lambda d: bool((m(d).get('suburb_sales') or {}).get('median')),
        'worth-the-price check': lambda d: bool(m(d).get('worth')),
        'crime vs NSW average': lambda d: bool(notes(d, 'crime')) or bool(m(d).get('crime')),
        'schools': lambda d: bool(m(d).get('schools')),
        'listing text for structure/mould wording': lambda d: any(n['check'] in ('structure', 'moisture') for n in d['notes']) or bool(m(d).get('condition_words') is not None and m(d).get('listing_text')),
        'nearest station': lambda d: bool(m(d).get('station')),
        'year built': lambda d: bool(m(d).get('year_built')),
        'flood checked': lambda d: bool(notes(d, 'flood')),
        'bushfire checked': lambda d: bool(notes(d, 'bushfire')),
        'two-way commute': lambda d: bool(d['fields'].get('commute')),
        'commute within dwelling limit each way': commute_ok,
        'strata levy (strata homes)': lambda d: bool((m(d).get('outgoings') or {}).get('strata')),
        'council rates': lambda d: bool((m(d).get('outgoings') or {}).get('council_rates')),
        'seller-pressure wording': lambda d: bool(m(d).get('urgency_words')),
        'negotiation estimate': lambda d: bool((m(d).get('negotiation') or {}).get('available')),
    }
    out = dict(review=str(folder.relative_to(ROOT)), homes=len(ds), decisions={}, fields={})
    def scope(d):
        return d['strict']['result']=='WITHIN SCREEN' and not d['blockers'] and not d['decision'].startswith('Inactive') and not (d.get('opportunity') or {}).get('works')
    out['owner_scope_pass'] = sum(scope(d) for d in ds)
    # Homes with a street address but no exact commute (mostly no NSW address point): kept in the review, never in the
    # owner_scope_pass count, which needs the exact two-way trip. Show how many fit everything else on suburb-level travel.
    def other_limits(d):
        g = d['guide']; lay = d['fields'].get('layout', {}).get('value') or [None] * 3
        return (bool(g.get('lower_aud')) and (g.get('upper_aud') or g['lower_aud']) <= 1_000_000
                and all(v is not None and v >= n for v, n in zip(lay, (3, 1, 1)))
                and not d['blockers'] and not d['decision'].startswith('Inactive'))
    no_trip = [d for d in ds if not d['fields'].get('commute')]
    no_point = [d for d in no_trip if not any(n['check'] == 'parcel' and isinstance(n['summary'], dict)
                and str(n['summary'].get('verification', '')).startswith('ADDRESS_POINT_MATCHED') for n in d['notes'])]
    out['no_exact_commute'] = dict(homes=len(no_trip), no_nsw_address_point=len(no_point), in_owner_scope_pass=sum(scope(d) for d in no_trip),
                                   fit_other_limits=sum(other_limits(d) for d in no_trip),
                                   fit_other_limits_and_suburb_travel_by_type=sum(other_limits(d) and d.get('category') in ('house','townhouse') and ((m(d).get('suburb_travel') or {}).get('minutes_one_way') or 999) <= (60 if d.get('category')=='townhouse' else 90) for d in no_trip),
                                   decisions={k: sum(d['decision'] == k for d in no_trip) for k in sorted({d['decision'] for d in no_trip})})
    sl = rep.get('suburb_level') or []
    out['suburb_level'] = dict(homes=len(sl), by_result={k: sum(x['owner_scope']['result'] == k for x in sl) for k in sorted({x['owner_scope']['result'] for x in sl})},
                               suburb_sales=sum(bool((x['market'].get('suburb_sales') or {}).get('median')) for x in sl),
                               worth=sum(bool(x['market'].get('worth')) for x in sl), crime=sum(x['crime_vs_nsw_pct'] is not None for x in sl),
                               suburb_travel=sum(bool(x['market'].get('suburb_travel')) for x in sl),
                               negotiation=sum(bool((x['market'].get('negotiation') or {}).get('available')) for x in sl),
                               layout_known=sum(all(v is not None for v in x['layout']) for x in sl))
    out['strict'] = {}; out['negotiation'] = {}
    for d in ds:
        out['strict'][d['strict']['result']] = out['strict'].get(d['strict']['result'], 0) + 1
        out['negotiation'][d['negotiation']['result']] = out['negotiation'].get(d['negotiation']['result'], 0) + 1
    for d in ds:
        out['decisions'][d['decision']] = out['decisions'].get(d['decision'], 0) + 1
    for name, fn in tests.items():
        n = 0
        for d in ds:
            try:
                n += bool(fn(d))
            except Exception:
                pass
        out['fields'][name] = n
    misses = {}
    for d in ds:
        for x in m(d).get('missing', []):
            misses.setdefault(x['field'], [0, x['looked']])[0] += 1
    out['not_found'] = {k: dict(homes=v[0], looked=v[1]) for k, v in misses.items()}
    (DATA / 'framework_coverage_latest.json').write_text(json.dumps(out, indent=1, ensure_ascii=False))
    print(json.dumps(out, indent=1, ensure_ascii=False))
    return out


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('step', choices=['checks', 'batch', 'review', 'count', 'coverage', 'proplo', 'strata', 'age'])
    ap.add_argument('--limit', type=int)
    ap.add_argument('--workers', type=int, default=3)
    ap.add_argument('--force', action='store_true', help='proplo: run even while config.json proplo_auto is false')
    a = ap.parse_args()
    if a.step == 'count':
        k, s = homes()
        print('homes with street address', len(k), 'without', len(s),
              'checked', sum(1 for c in k if c['address'] in load(CHECKS, {})))
    elif a.step == 'checks':
        run_checks(a.limit, a.workers)
    elif a.step == 'batch':
        write_batch()
    elif a.step == 'coverage':
        coverage()
    elif a.step == 'proplo':
        run_proplo(a.force, a.limit)
    elif a.step == 'strata':
        run_strata()
    elif a.step == 'age':
        from building_age import main as age_main
        store_checks()
        age_main(['plan','--input',str(write_batch())])
        raise SystemExit(age_main(['audit']))
    else:
        run_review()
