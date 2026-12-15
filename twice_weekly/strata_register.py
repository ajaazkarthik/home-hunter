#!/usr/bin/env python3
"""NSW strata plan register lookup for townhouses, villas and units (added 13 Dec 2026).

Source: the NSW Strata Hub strata plan layer that backs the official NSW Strata Search
(NSW Spatial Services public ArcGIS service, no sign-in):
  https://portal.spatial.nsw.gov.au/server/rest/services/StrataHub/MapServer/0
Fields used: planlabel (SP number), registrationdate, address, suburb, lottotal.

This replaces the 18 Nov 2026 route (one-off browser reads of the Strata Search page, matched with the
openlandfabric parcel id). The registration date is when the strata plan was registered, which for a
new townhouse complex is usually within a year of completion. It is NOT a certified build year and is
always labelled "strata plan registered". A scheme can be re-registered later (renewal or a new plan
over an old building), so a registration date much later than the SP number suggests is flagged.

Cache: data/search_twice_weekly/strata_register.json, one record per building (street number + street
+ suburb, unit dropped). A match is kept for 365 days (registration never changes); a miss is retried
after config.json fact_cache_days. Pure cache reads (cached()) never touch the network, so the review
step stays offline.
"""
import argparse, datetime, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
CACHE = ROOT / 'data/search_twice_weekly/strata_register.json'
LAYER = 'https://portal.spatial.nsw.gov.au/server/rest/services/StrataHub/MapServer/0/query'
HIT_DAYS = 365
STRATA_WORDS = re.compile(r'townhouse|villa|unit|apartment|duplex|terrace|semi', re.I)
# SP number -> typical registration year (median per 5,000 plans across 196 matched west-Sydney plans,
# 13 Dec 2026). Used only to flag a registration date far from what the plan number suggests.
SP_YEAR = [(10000, 1974), (15000, 1976), (25000, 1984), (35000, 1988), (40000, 1990), (45000, 1993),
           (50000, 1994), (55000, 1995), (60000, 1998), (65000, 1999), (70000, 2002), (75000, 2004),
           (80000, 2006), (85000, 2010), (90000, 2013), (95000, 2016), (100000, 2018), (105000, 2020),
           (110000, 2024), (10 ** 9, 2026)]


def _load(path, default):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def _save(path, doc):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    tmp.replace(path)


def fact_days():
    try:
        return int(_load(ROOT / 'config.json', {}).get('fact_cache_days', 30))
    except (TypeError, ValueError):
        return 30


def parts(address):
    """'5/66 Barry Street, Cambridge Park NSW 2747' -> ('66', None, 'BARRY STREET', 'CAMBRIDGE PARK')."""
    bits = [b.strip() for b in address.split(',')]
    if len(bits) < 2:
        return None
    street = bits[0].split('/')[-1].strip()
    suburb = re.sub(r'\s+(?:NSW\s*)?\d{4}$|\s+NSW$', '', bits[1], flags=re.I).strip().upper()
    m = re.match(r'(\d+[A-Za-z]?)(?:\s*-\s*(\d+[A-Za-z]?))?\s+(.+)', street)
    if not m or not suburb:
        return None
    n1, n2, name = m.groups()
    return n1.upper(), (n2 or '').upper() or None, ' '.join(name.upper().split()), suburb


def key(address):
    p = parts(address)
    return ' '.join(x for x in (p[0], p[2], p[3]) if x) if p else None


def is_strata(address, kind=''):
    street = address.split(',')[0]
    return '/' in street or bool(STRATA_WORDS.search(kind or ''))


def expected_year(plan):
    n = int(re.sub(r'\D', '', plan) or 0)
    for top, year in SP_YEAR:
        if n < top:
            return year
    return SP_YEAR[-1][1]


def _query(where):
    q = {'where': where, 'outFields': 'planlabel,registrationdate,address,suburb,lottotal',
         'returnGeometry': 'false', 'f': 'json'}
    req = urllib.request.Request(LAYER + '?' + urllib.parse.urlencode(q),
                                 headers={'User-Agent': 'NSWFirstHomeHunter/1.0 (private buyer research)'})
    with urllib.request.urlopen(req, timeout=25) as f:
        d = json.loads(f.read(2_000_000))
    if 'error' in d:
        raise RuntimeError('STRATA_LAYER_ERROR ' + str(d['error'])[:150])
    return [x['attributes'] for x in d.get('features', [])]


def lookup(address):
    """Live lookup. Returns a record with status MATCHED, AMBIGUOUS or NO_MATCH."""
    p = parts(address)
    today = datetime.date.today().isoformat()
    base = dict(address=address, checked_on=today, source=LAYER.rsplit('/query', 1)[0])
    if not p:
        return dict(base, status='NO_MATCH', reason='address not parsed')
    n1, n2, name, suburb = p
    esc = lambda s: s.replace("'", "''")
    nums = [n1] + ([n2] if n2 else [])
    ors = []
    for n in nums:
        ors += [f"address LIKE '{esc(n)} {esc(name)}%'", f"address LIKE '{esc(n)}-%{esc(name)}%'",
                f"address LIKE '%-{esc(n)} {esc(name)}%'"]
    rows = _query(f"suburb='{esc(suburb)}' AND (" + ' OR '.join(ors) + ')')
    # keep only the exact street name (LIKE 'STREET%' would also catch 'STREET WEST' and the like)
    pat = re.compile(r'^\d+[A-Z]?(?:-\d+[A-Z]?)?\s+' + re.escape(name) + r'\s+' + re.escape(suburb) + r'$')
    rows = [r for r in rows if pat.match(' '.join((r.get('address') or '').upper().split()))] or rows
    if not rows:
        return dict(base, status='NO_MATCH')
    plans = []
    for r in rows:
        reg = r.get('registrationdate')
        date = datetime.datetime.fromtimestamp(reg / 1000, datetime.timezone.utc).date().isoformat() if reg else None
        plans.append(dict(plan=r['planlabel'], registered=date, lots=r.get('lottotal'), register_address=r.get('address')))
    plans.sort(key=lambda x: x['registered'] or '')
    if len({x['plan'] for x in plans}) > 1:
        return dict(base, status='AMBIGUOUS', plans=plans)
    rec = dict(base, status='MATCHED', **plans[0])
    if rec['registered'] and abs(int(rec['registered'][:4]) - expected_year(rec['plan'])) >= 4:
        rec['flag'] = f"registered {rec['registered'][:4]} but plan number suggests about {expected_year(rec['plan'])}: possible re-registration, check before relying on it"
    return rec


def fresh(rec, today=None):
    today = today or datetime.date.today()
    try:
        age = (today - datetime.date.fromisoformat(rec['checked_on'])).days
    except (KeyError, TypeError, ValueError):
        return False
    return 0 <= age <= (HIT_DAYS if rec.get('status') == 'MATCHED' else fact_days())


def cached(address, cache=None):
    """Cache read only (no network): the stored record for this building, or None."""
    k = key(address)
    if not k:
        return None
    cache = _load(CACHE, {}) if cache is None else cache
    return (cache.get('records') or {}).get(k)


def refresh(addresses, pause=0.4, max_failures=3, log=print):
    cache = _load(CACHE, {'records': {}})
    recs = cache.setdefault('records', {})
    todo, seen = [], set()
    for a in addresses:
        k = key(a)
        if not k or k in seen:
            continue
        seen.add(k)
        if not (k in recs and fresh(recs[k])):
            todo.append((k, a))
    log(f"STRATA start: {len(todo)} buildings to look up, {len(seen) - len(todo)} cached")
    failures = done = 0
    for k, a in todo:
        try:
            recs[k] = lookup(a)
            failures = 0
            done += 1
        except Exception as exc:                      # one bad address never stops the batch
            failures += 1
            log(f"STRATA {a}: no answer ({type(exc).__name__})")
            if failures >= max_failures:
                log(f"STRATA stopped after {failures} failures in a row; the rest wait for the next run")
                break
        time.sleep(pause)
    cache['updated'] = datetime.datetime.now().isoformat(timespec='seconds')
    cache['source'] = LAYER.rsplit('/query', 1)[0]
    _save(CACHE, cache)
    counts = {}
    for k in seen:
        s = (recs.get(k) or {}).get('status', 'NOT_CHECKED')
        counts[s] = counts.get(s, 0) + 1
    log(f"STRATA done: {done} looked up; buildings by result {counts}")
    return counts


def market_field(address, kind='', cache=None):
    """Dossier field for market_context: None for non-strata homes or when nothing is cached."""
    if not is_strata(address, kind):
        return None
    rec = cached(address, cache)
    if not rec:
        return None
    if rec.get('status') != 'MATCHED':
        return dict(status=rec.get('status'), checked_on=rec.get('checked_on'), plans=rec.get('plans'))
    return {k: rec.get(k) for k in ('status', 'plan', 'registered', 'lots', 'register_address', 'checked_on', 'flag', 'source') if rec.get(k)}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('addresses', nargs='*', help='addresses to look up (default: all strata homes in the latest intake)')
    a = ap.parse_args()
    if a.addresses:
        refresh(a.addresses)
        for x in a.addresses:
            print(x, json.dumps(cached(x)))
    else:
        from twice_weekly.framework_bridge import run_strata
        run_strata()
