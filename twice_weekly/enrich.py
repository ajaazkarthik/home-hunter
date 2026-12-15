#!/usr/bin/env python3
"""Turn the latest search export into one dossier per home.

Per home: guide price and our price history, the home's own past registered sales, recent suburb sales and
12-month trend, suburb crime vs NSW average (exclusion rule), nearest public schools with ICSEA, condition
and urgency words from the listing description, price drops, framework cap check and a negotiation estimate.
Listing descriptions are read one page at a time in the signed-in Brave (same route as the search), capped
per run; homes not read yet say so and are read on a later run."""
import argparse, datetime, json, math, random, re, sqlite3, sys, time
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, ROOT, SEARCH, norm, load, save, stamp, now
from twice_weekly import brave_page, crime as crime_mod, sales, prices, rea_search

DETAILS = DATA / 'details'
LIMIT = SEARCH['crime_limit_multiple_of_nsw']
GEO = DATA / 'geocode_cache.json'
OUT = DATA / 'dossiers_latest.json'
CFG = json.loads((ROOT / 'config.json').read_text())
CAPS = {'house': CFG['dwelling_caps_aud']['House'], 'townhouse': CFG['dwelling_caps_aud']['Townhouse']}

# Condition categories reuse the framework's own checks (condition_checks.CHECKS); renovation and
# location words are added here because the listing text is the only evidence a search result has.
import condition_checks, hazard_rail
CONDITION = {k: (v[0], v[1]) for k, v in condition_checks.CHECKS.items()}
CONDITION['structure'] = (CONDITION['structure'][0], CONDITION['structure'][1] + r'|\bcrack(?:s|ed|ing)?\b')
CONDITION['renovation'] = ('Renovation or as-is sale', r'renovator|\brenovate\b|handyman|needs? (?:some )?work|\btlc\b|\bas[ -]is\b|original condition|knock ?down|\bkdr\b|\bfibro\b|granny flat')
from buyer_rules import WORKS, LIMIT
CONDITION['construction'] = ('Construction, land or major work', WORKS.pattern)
CONDITION['location'] = ('Flood, fire or easement words', r'(?<!light )(?<!lights )(?<!sun )(?<!sunshine )\bflood(?![ -]?li(?:gh)?t|(?:ed|ing|s)?\b[^.;]{0,40}\b(?:light|sun\w*)\b)|bush ?fire|easement')
URGENT = [r'must (?:be )?sell', r'must be sold', r'urgent', r'motivated', r'relocat', r'deceased estate', r'mortgagee',
          r'executor', r'price (?:reduced|reduction|drop)', r'reduced', r'bring all offers', r'all offers',
          r'offers? (?:over|above|considered|invited)', r'priced to sell', r'quick sale', r'keen to sell',
          r'vendor (?:has )?(?:bought|purchased)', r'below (?:market|valuation)', r'sold before auction', r'flexible settlement']

def kind_of(card):
    t = (card.get('property_type') or card.get('url_type') or '').lower()
    return 'townhouse' if any(w in t for w in ('townhouse', 'villa', 'unit', 'terrace')) else 'house'

# ---------- listing description pages ----------
def description_block(text):
    start = text.find('Was this helpful?')
    start = start + 17 if start >= 0 else 0
    end = text.find('Read more', start)
    if end < 0:
        end = text.find('Property features', start)
    return text[start:end if end > 0 else start + 6000].strip()

def hits(block, patterns):
    """patterns: list of regexes, or {key: (label, regex)}. One hit per pattern, with its sentence context."""
    items = patterns.items() if isinstance(patterns, dict) else [(p, (None, p)) for p in patterns]
    out = []
    low = block.lower()
    for key, (label, p) in items:
        m = re.search(p, low, re.I)
        if m:
            a, b = max(0, m.start() - 70), min(len(block), m.end() + 70)
            out.append({'word': m.group(0), 'category': label, 'context': ' '.join(block[a:b].split())})
    return out

def money_after(label, block):
    m = re.search('(?:' + label + r')[^$\n]{0,25}\$\s?([\d,]+(?:\.\d+)?)\s*(per\s+\w+|p/?q|pq|/q|quarterly|pa|p/?a|annually)?', block, re.I)
    if not m:
        return None
    return f"${m.group(1)} {m.group(2) or ''}".strip()

def listed_date(text):
    m = re.search(r'DATE LISTED:?\s*(\d{1,2} [A-Za-z]{3,9} \d{4})', text, re.I)
    if not m:
        return None
    for f in ('%d %b %Y', '%d %B %Y'):
        try:
            return datetime.datetime.strptime(m.group(1).title(), f).date().isoformat()
        except ValueError:
            pass
    return None

YEAR_PATTERNS = [
    (r'\b(?:built|constructed|completed|erected|designed and built)\s+(?:in\s+|circa\s+|around\s+|c\.?\s*)?((?:18|19|20)\d{2})\b', 'year'),
    (r'\b((?:19|20)\d{2})[ -](?:built|constructed)\b', 'year'),
    (r'\bbuilt\s+(?:only\s+)?(\d{1,2})\s+years?\s+ago\b', 'age'),
    (r'\bonly\s+(\d{1,2})\s+years?\s+(?:old|young)\b', 'age'),
    (r'\b(\d{1,2})\s+years?\s+(?:old|young)\b', 'age'),
    (r'\b(brand[ -]new|near[ -]new|newly built|newly constructed|as new)\b', 'new'),
]

def year_built(block):
    """Year built from the agent's description only. Returns {'year', 'basis', 'context'} or None."""
    low = block.lower()
    this_year = now().year
    for pat, basis in YEAR_PATTERNS:
        m = re.search(pat, low)
        if not m:
            continue
        a, b = max(0, m.start() - 60), min(len(block), m.end() + 60)
        ctx = ' '.join(block[a:b].split())
        if basis == 'year':
            y = int(m.group(1))
            if 1880 <= y <= this_year + 1:
                return {'year': y, 'basis': 'stated in listing', 'context': ctx}
        elif basis == 'age':
            n = int(m.group(1))
            if n <= 60:
                return {'year': this_year - n, 'basis': f'listing says {n} years old (approx.)', 'context': ctx}
        else:
            return {'year': None, 'basis': f'listing says "{m.group(1)}"', 'context': ctx}
    return None

def parse_detail(text):
    block = description_block(text)
    land = re.search(r'(\d[\d,]*)\s?(?:m²|m2|sqm|square metres)', text)
    yb = year_built(block)
    return {'description_chars': len(block), 'condition_words': hits(block, CONDITION), 'urgency_words': hits(block, URGENT),
            'strata': money_after(r'strata|body corporate|owners corp\w*', block),
            'council_rates': money_after(r'council(?: rates)?', block), 'water_rates': money_after(r'water(?: rates)?', block),
            'land_size_text': land.group(0) if land else None,
            'auction_text': (re.search(r'Auction [A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}[^\n]*', text) or [None])[0],
            'under_offer': 'under offer' in text.lower() or 'under contract' in text.lower(),
            'date_listed': listed_date(text),
            'year_built': yb,
            'description': block[:12000],
            'description_excerpt': block[:900]}

def read_details(cards, cap, pace=(4, 8)):
    DETAILS.mkdir(parents=True, exist_ok=True)
    def needs(c):   # read once; pages read before 13 Dec kept only a 900-character excerpt, so read those again
        f = DETAILS / f"{c['listing_id']}.json"
        return not f.exists() or 'description' not in load(f, {})
    todo = [c for c in cards if needs(c)][:cap]
    if not todo:
        return 0, 'OK'
    front, tab, done, status = brave_page.front_app(), 0, 0, 'OK'
    try:
        for c in todo:
            tab, text, _ = brave_page.read(c['url'], tab, quick=True)
            if len(text) < 500 or 'was this helpful' not in text.lower():
                time.sleep(2)   # description not on the quick copy: read again with the full wait
                tab, text, _ = brave_page.read(c['url'], tab)
            low = text.lower()
            if any(w in low for w in rea_search.BLOCK_WORDS) and 'inspection' not in low:
                status = 'BLOCKED'
                break
            if len(text) < 500:
                continue
            import listing_detail_cache as ldc
            if not ldc.capture_visible(c['address'],c['listing_id'],c['url'],text):
                print('DETAIL identity not verified:',c['address'],flush=True)
                continue
            d = parse_detail(text)
            d.update({'listing_id': c['listing_id'], 'url': c['url'], 'read_at': stamp()})
            save(DETAILS / f"{c['listing_id']}.json", d)
            (DETAILS / f"{c['listing_id']}.txt").write_text(text[:60000])   # page text, so later parsing needs no re-read
            done += 1
            line = f"{now():%H:%M:%S} DETAIL {done}/{len(todo)} {c['address']}"
            print(line, flush=True)
            with (DATA / 'progress.log').open('a') as pf:
                pf.write(line + '\n')
            time.sleep(random.uniform(*pace))
    finally:
        brave_page.close(tab, front)
    return done, status

# ---------- schools ----------
def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))

def school_index():
    d = load(ROOT / 'data' / 'school_master.json', {})
    out = []
    for s in d.get('schools', []):
        try:
            p = (float(s['latitude']), float(s['longitude']))
        except (TypeError, ValueError):
            continue
        n = s['school']
        level = 'secondary' if re.search(r'High School|Secondary|College', n) else 'primary' if re.search(r'Public School|Primary', n) else 'central' if 'Central School' in n else None
        if level and not re.search(r'School for Specific Purposes|\bSSP\b|Hospital School|Environmental Education|Distance Education|Intensive English', n):
            out.append({**s, 'level': level, 'pt': p})
    return out, d.get('fetched_at'), (d.get('schools') or [{}])[0].get('data_date')

def nearest(point, idx, level):
    best = sorted((km(point, s['pt']), s) for s in idx if s['level'] in (level, 'central'))[:1]
    if not best:
        return None
    dist, s = best[0]
    return {'school': s['school'], 'km': round(dist, 1), 'ICSEA': s['ICSEA'] or 'not published', 'suburb': s['suburb']}

def hazards(card, loc, cache, budget):
    key = card['listing_id']
    if key in cache:
        return cache[key], budget
    if not loc or loc.get('how') != 'NSW address point' or budget <= 0:
        return None, budget
    h = hazard_rail.hazard({'address': card['address'], 'lat': loc['lat'], 'lon': loc['lon']})
    out = {k: {'status': h[k].get('status'), 'features': h[k].get('features', [])} for k in ('flood', 'bushfire')}
    if not any(str(v['status']).startswith('UNKNOWN') for v in out.values()):
        cache[key] = out
    return out, budget - 1

def geocode(card, cache, area_point, budget):
    key = card['listing_id']
    if key in cache:
        return cache[key], budget
    if budget > 0 and not re.match(r'\s*(lot|address available)', card['address'], re.I):
        try:
            import nsw_official_parcels as nop
            addr = re.sub(r'^\s*\w+\s*/\s*', '', card['address'])   # building point for strata homes
            addr = re.sub(r'^(\d+[A-Za-z]?)\s*-\s*\d+[A-Za-z]?', r'\1', addr)   # 88-90 Boronia Street -> 88
            r = nop.query(addr)
            budget -= 1
            if r.get('lat'):
                cache[key] = {'lat': r['lat'], 'lon': r['lon'], 'how': 'NSW address point'}
                return cache[key], budget
        except Exception:
            budget -= 1
    return ({'lat': area_point[0], 'lon': area_point[1], 'how': 'suburb centre (address not matched)'} if area_point else None), budget

# ---------- price history ----------
def history(con, lid):
    rows = con.execute('SELECT seen_at, source, price_text, price_low, price_high FROM observations WHERE listing_id=? ORDER BY seen_at',
                       (lid,)).fetchall()
    obs = [{'seen_at': r[0][:10], 'source': 'twice-weekly search' if r[1] == 'twice_weekly_search' else 'earlier REA capture',
            'price_text': r[2], 'low': r[3], 'high': r[4]} for r in rows]
    def mid(o):
        return (o['low'] + o['high']) / 2 if o['low'] else None
    mids = [mid(o) for o in obs if mid(o)]
    first = obs[0]['seen_at'] if obs else None
    drop = None
    if len(mids) >= 2 and mids[-1] < max(mids[:-1]):
        drop = round((1 - mids[-1] / max(mids[:-1])) * 100, 1)
    changes, last = [], None
    for o in obs:
        if o['price_text'] != last:
            changes.append(o)
            last = o['price_text']
    days = (now().date() - datetime.date.fromisoformat(first)).days if first else 0
    return {'changes': changes, 'first_seen': first, 'days_seen': days, 'drop_pct': drop}

# ---------- negotiation ----------
def negotiation(kind, lo, hi, comps, hist, det, own):
    sva = load(ROOT / 'data' / 'sold_vs_asking_latest.json', {}).get('stats_by_type', {}).get(kind, {})
    base = -(sva.get('median_pct_vs_guide_high') or (-4.0 if kind == 'house' else -2.5))
    stretch = -(sva.get('p25') or (-5.7 if kind == 'house' else -4.7))
    reasons = [f"Recent {kind}s in your tracked list sold a median {base:.1f}% under the top of their guide (a quarter sold {stretch:.1f}% or more under)."]
    room = base
    ref = hi or lo
    med = comps.get('median') if comps and comps.get('fair_comparison') else None
    if not ref:
        why = 'No price guide is shown, so there is nothing to negotiate from yet. Ask the agent for a guide.'
        if own:
            why += f" It last sold for ${own[-1]['price']:,} in {own[-1]['contract'][:7]}."
        if med:
            why += f" Comparable recent sales in the suburb have a median of ${med:,.0f}."
        return {'available': False, 'why': why}
    if not lo or lo > LIMIT:
        return dict(available=False, why='Current lower guide missing or above $1,000,000.')
    if med and ref > med * 1.05:
        add = min(5.0, (ref / med - 1) * 100 / 2)
        room += add
        reasons.append(f"The guide is {(ref / med - 1) * 100:.0f}% above the recent comparable median of ${med:,.0f} (+{add:.1f} pts).")
    if hist['drop_pct'] and hist['drop_pct'] >= 5:
        add = 3.0 if hist['drop_pct'] >= 15 else 2.0 if hist['drop_pct'] >= 10 else 1.0
        room += add
        reasons.append(f"The asking price has already come down {hist['drop_pct']}% since we first saw it (+{add:.0f} pts).")
    if hist['days_seen'] >= 45:
        add = 3.0 if hist['days_seen'] >= 90 else 1.5
        room += add
        reasons.append(f"On the market at least {hist['days_seen']} days (+{add} pts).")
    if det and det.get('urgency_words'):
        room += 1.0
        reasons.append('The listing uses seller-pressure wording (' + ', '.join(w['word'] for w in det['urgency_words'][:3]) + '); wording alone is weak evidence (+1 pt).')
    if det and det.get('condition_words'):
        room += 2.0
        reasons.append('The listing mentions condition issues (' + ', '.join(w['word'] for w in det['condition_words'][:3]) + '); get quotes and use them in the offer (+2 pts).')
    if own:
        last = own[-1]
        reasons.append(f"It last sold for ${last['price']:,} in {last['contract'][:7]}.")
    room = round(min(room, 12.0), 1)
    target = int(round(ref * (1 - room / 100), -3))
    opening = int(round(ref * (1 - min(room + 3, 15) / 100), -3))
    if max(target, opening) > LIMIT:
        return dict(available=False, why='Model exceeds $1,000,000. No offer suggested.')
    return {'available': True, 'reference_price': int(ref), 'room_pct': room, 'target_price': target,
            'opening_offer': opening, 'reasons': reasons,
            'note': 'Estimate from recent sale-vs-guide gaps and this listing’s signals, not a valuation. Auctions: offers before auction day or after a pass-in.'}

def price_gate(card):
    """Reason to leave a home out before enrichment, or None. Only REA's own displayed price counts."""
    lo, hi = prices.parse(card.get('price_text'))
    if not lo:
        return 'No price shown on REA'
    if lo > SEARCH['max_price']:
        return f"Price starts above ${SEARCH['max_price']:,}"
    return None

# ---------- build ----------
def build(read_cap=60, geo_budget=240, skip_detail=False):  # 240 lookups ~22 min; 13 Dec run: 60 reads 13.6 min + 120 lookups 9 min, enrich cap 50 min
    latest = load(DATA / 'search_latest.json')
    area = load(DATA / 'search_area.json')
    pts = {norm(s['suburb']): s for s in area['suburbs']}
    crime_doc = load(DATA / 'suburb_crime_rates.json')
    con = rea_search.db()
    sales.build()
    sc = sales.con()
    cards = latest['cards']
    # crime first, so the description reads go to homes that pass the crime rule
    for c in cards:
        cr = crime_mod.lookup(crime_doc, c['suburb'])
        c['_crime'] = cr
        c['_excluded'] = crime_mod.over_limit(cr, crime_doc['nsw_rate_per_100k'], LIMIT)
        c['_price_gate'] = price_gate(c)   # Karthik 13 Dec: drop homes with no price on REA before any other work
    keep = sorted([c for c in cards if not c['_excluded'] and not c['_price_gate']], key=lambda c: prices.parse(c['price_text'])[0] or 9e9)
    detail_status = 'SKIPPED'
    read = 0
    if not skip_detail:
        read, detail_status = read_details(keep, read_cap)
    idx, school_fetched, school_date = school_index()
    geo = load(GEO, {})
    hz_cache = load(DATA / 'hazard_cache.json', {})
    hz_budget = 300
    homes, excluded = [], []
    t_loop = time.time()
    for i, c in enumerate(cards, 1):
        if i % 50 == 0:   # keep lookups if the run is stopped, and show progress
            save(GEO, geo)
            save(DATA / 'hazard_cache.json', hz_cache)
            line = (f"{now():%H:%M:%S} ENRICH {i}/{len(cards)} homes | address lookups left {geo_budget}, "
                    f"flood checks left {hz_budget} | {time.time() - t_loop:.0f}s")
            print(line, flush=True)
            with (DATA / 'progress.log').open('a') as pf:
                pf.write(line + '\n')
        kind = kind_of(c)
        lo, hi = prices.parse(c['price_text'])
        a = pts.get(norm(c['suburb']), {})
        det = load(DETAILS / f"{c['listing_id']}.json") if (DETAILS / f"{c['listing_id']}.json").exists() else None
        h = history(con, c['listing_id'])
        if det and det.get('date_listed'):
            dl = (now().date() - datetime.date.fromisoformat(det['date_listed'])).days
            h['date_listed'] = det['date_listed']
            h['days_seen'] = max(h['days_seen'], dl)
        own = sales.own_history(sc, c['address'])
        comp_kind = 'townhouse' if (kind == 'townhouse' or re.match(r'\s*\w+\s*/', c['address'])) else 'house'
        comps = sales.suburb_recent(sc, c['suburb'], comp_kind)
        trend = sales.year_trend(sc, c['suburb'], comp_kind)
        cr = c.pop('_crime')
        exc = c.pop('_excluded')
        gate = c.pop('_price_gate')
        if gate and not exc:
            excluded.append({**c, 'kind': kind, 'price_low': lo, 'price_high': hi, 'commute_min': a.get('pt_minutes'),
                             'crime': cr, 'excluded_reason': gate})
            continue
        c['property_type'] = c.get('property_type') or (c.get('url_type') or '').replace('+', '/').title()
        home = {**c, 'kind': kind, 'price_low': lo, 'price_high': hi, 'commute_min': a.get('pt_minutes'),
                'commute_legs': a.get('pt_legs'), 'crime': cr, 'history': h, 'own_sales': own, 'suburb_sales': comps,
                'suburb_trend': trend, 'detail': det}
        if exc:
            home['excluded_reason'] = (f"Suburb crime {cr['rate_per_100k']:,.0f} per 100k is above the limit of {LIMIT:g}x the NSW average "
                                       f"({LIMIT * crime_doc['nsw_rate_per_100k']:,.0f})")
            excluded.append(home)
            continue
        g = None
        if a:
            g, geo_budget = geocode(c, geo, (a['lat'], a['lon']), geo_budget)
        home['location'] = g
        home['hazards'], hz_budget = hazards(c, g, hz_cache, hz_budget)
        home['schools'] = {'primary': nearest((g['lat'], g['lon']), idx, 'primary'), 'secondary': nearest((g['lat'], g['lon']), idx, 'secondary')} if g else None
        cap = CAPS[kind]
        home['cap'] = cap
        home['over_cap'] = bool((lo or 0) > cap)
        home['negotiation'] = negotiation(kind, lo, hi, comps, h, det, own)
        n = home['negotiation']
        if n.get('available') and home['over_cap']:
            n['cap_note'] = (f"Guide starts above your ${cap:,} {kind} cap; the estimated target ${n['target_price']:,} "
                             + ('reaches the cap.' if n['target_price'] <= cap else 'still sits above it.'))
        flags = []
        if h['drop_pct'] and h['drop_pct'] >= 10:
            flags.append(f"Price down {h['drop_pct']}%")
        if det and det['urgency_words']:
            flags.append('Seller-pressure wording')
        if det and det['condition_words']:
            flags.append('Condition words in listing')
        if home['over_cap']:
            flags.append(f'Above ${cap // 1000}k cap')
        if (hi or 0) > SEARCH['max_price']:
            flags.append('Guide goes above $1m')
        if not lo:
            flags.append('No price shown')
        if not cr:
            flags.append('Crime data not matched')
        for hk, label in (('flood', 'Flood planning area'), ('bushfire', 'Bushfire prone land')):
            if (home['hazards'] or {}).get(hk, {}).get('status', '').startswith('MAPPED'):
                flags.append(label)
        if det and det.get('under_offer'):
            flags.append('Under offer')
        home['flags'] = flags
        homes.append(home)
    save(GEO, geo)
    save(DATA / 'hazard_cache.json', hz_cache)
    homes.sort(key=lambda x: (x['negotiation'].get('target_price') or 9e9))
    doc = {'built_at': stamp(), 'search_run_at': latest['run_at'], 'search_status': latest['status'], 'search_note': latest['note'],
           'filters': SEARCH, 'area': {k: area[k] for k in ('anchor', 'method', 'journey_date', 'candidates', 'within_90', 'built_at')},
           'crime_period': crime_doc.get('period'), 'nsw_crime_rate': crime_doc.get('nsw_rate_per_100k'),
           'crime_limit_multiple': LIMIT, 'crime_limit_rate': round(LIMIT * crime_doc['nsw_rate_per_100k'], 1),
           'search_mode': latest.get('mode'), 'outside_area_dropped': latest.get('outside_area_dropped'),
           'sales_meta': load(sales.META), 'schools_fetched': school_fetched, 'schools_data_date': school_date,
           'detail_reads_this_run': read, 'detail_status': detail_status,
           'details_pending': sum(1 for h in homes if not h['detail']),
           'counts': {'found': len(cards), 'kept': len(homes), 'excluded_crime': len(excluded)},
           'homes': homes, 'excluded': excluded}
    save(OUT, doc)
    print('ENRICH found', len(cards), 'kept', len(homes), 'excluded', len(excluded), 'details read', read, detail_status,
          'pending', doc['details_pending'])
    return doc

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--read-cap', type=int, default=60)
    ap.add_argument('--skip-detail', action='store_true')
    a = ap.parse_args()
    build(a.read_cap, skip_detail=a.skip_detail)
