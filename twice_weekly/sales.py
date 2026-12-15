#!/usr/bin/env python3
"""NSW Valuer General sales for the search area: each home's own past sales and recent suburb sales.

Source: the framework's cached NSW property sales mirror (valuer_sales.py; data republished from NSW
Valuer General bulk sales, official download is behind a Cloudflare check). The mirror is refreshed by
valuer_sales.py when its Last-Modified changes; this module rebuilds its own SQLite of ordinary sales
(single parcel, market price, no part interest or date error) for the area suburbs when the mirror or
the area changes. Sales are registered sales: they lag contracts by weeks to months.
House comparables = non-strata residences on 200-1,500 m2. Townhouse comparables = strata residences
(the VG data cannot separate townhouses from apartments; flagged in every report).
"""
import csv, datetime, hashlib, io, json, re, sqlite3, statistics, sys, zipfile
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, ROOT, norm, load, save, stamp, now

MIRROR = ROOT / 'data' / 'valuer_general' / 'psi_6yr_thirdparty_20261116.zip'
DB = DATA / 'vg_sales.sqlite'
META = DATA / 'vg_sales_meta.json'
TYPES = {'street': 'st', 'avenue': 'ave', 'av': 'ave', 'road': 'rd', 'drive': 'dr', 'place': 'pl', 'close': 'cl',
         'crescent': 'cres', 'cr': 'cres', 'circuit': 'cct', 'court': 'ct', 'parade': 'pde', 'glade': 'gld',
         'way': 'way', 'wy': 'way', 'lane': 'ln', 'terrace': 'tce', 'highway': 'hwy', 'boulevard': 'bvd', 'blvd': 'bvd',
         'grove': 'gr', 'gve': 'gr', 'square': 'sq', 'parkway': 'pkwy', 'esplanade': 'esp', 'loop': 'lp', 'rise': 'rise',
         'chase': 'ch', 'link': 'lk', 'mews': 'mews', 'row': 'row', 'walk': 'wk', 'view': 'vw', 'ridge': 'rdg',
         'gardens': 'gdns', 'green': 'gn', 'avenue,': 'ave'}

def street_key(street):
    w = re.sub(r'[^a-z0-9 ]', ' ', str(street).lower()).split()
    if len(w) >= 2 and w[-1] in TYPES or (len(w) >= 2 and w[-1] in TYPES.values()):
        return ' '.join(w[:-1]), TYPES.get(w[-1], w[-1])
    return ' '.join(w), ''

def split_address(address):
    """'6/25 Grange Avenue, Schofields' -> ('6', '25', ('grange', 'ave'), 'schofields')"""
    m = re.match(r'\s*(?:(?:unit|villa|townhouse|lot)\s*)?(?:(\w+)\s*/\s*)?(\d+[a-zA-Z]?)\s+([^,]+),\s*(.+)$', address, re.I)
    if not m or m.group(0).lower().startswith('lot'):
        return None
    return (m.group(1) or '').upper(), m.group(2).replace(' ', '').upper(), street_key(m.group(3)), norm(m.group(4))

def build(force=False, suburbs=None):
    """All candidate suburbs in the search area (not only those within 90 min), so the DB survives small area changes."""
    if suburbs is None:
        suburbs = [s['suburb'] for s in load(DATA / 'search_area.json')['suburbs']]
    subs = sorted({norm(s) for s in suburbs})
    sig = hashlib.sha256((str(MIRROR.stat().st_mtime) + '|'.join(subs)).encode()).hexdigest()[:16]
    meta = load(META, {})
    if DB.exists() and meta.get('signature') == sig and not force:
        return meta
    want = set(subs)
    tmp = DB.with_suffix('.tmp')
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    con.execute('''CREATE TABLE sales(suburb TEXT, unit TEXT, house TEXT, street_base TEXT, street_type TEXT,
                   street TEXT, contract TEXT, settlement TEXT, price INT, area REAL, strata INT, purpose TEXT, legal TEXT)''')
    n = kept = 0
    rows = []
    with zipfile.ZipFile(MIRROR) as z:
        member = [x for x in z.namelist() if x.endswith('.csv')][0]
        for r in csv.DictReader(io.TextIOWrapper(z.open(member), encoding='utf-8-sig', newline='')):
            n += 1
            sub = norm(r['Property locality'])
            if sub not in want:
                continue
            if any(str(r[k]).lower() in ('true', '1') for k in ('Part interest flag', 'Non-market price flag', 'Date error flag')):
                continue
            if (r['Parcels in sale'] or '1') != '1':
                continue
            try:
                price = int(float(r['Purchase price']))
            except ValueError:
                continue
            if not 100_000 <= price <= 10_000_000:
                continue
            legal = (r['Property legal description'] or '').upper()
            strata = int(bool(r['Strata lot number'].strip()) or '/SP' in legal or legal.startswith('SP'))
            base, typ = street_key(r['Property street name'])
            try:
                area_m2 = float(r['Area (m2)']) if r['Area (m2)'] else None
            except ValueError:
                area_m2 = None
            rows.append((sub, r['Property unit number'].strip().upper(), r['Property house number'].replace(' ', '').upper(), base, typ,
                         r['Property street name'].strip(), r['Contract date'][:10], r['Settlement date'][:10], price,
                         area_m2, strata, r['Primary purpose (normalised)'], legal))
            if len(rows) >= 20000:
                con.executemany('INSERT INTO sales VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', rows); kept += len(rows); rows = []
    con.executemany('INSERT INTO sales VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', rows); kept += len(rows)
    con.execute('CREATE INDEX ix_addr ON sales(suburb, house, street_base)')
    con.execute('CREATE INDEX ix_sub ON sales(suburb, contract)')
    con.commit()
    latest = con.execute('SELECT max(contract) FROM sales').fetchone()[0]
    con.close()
    tmp.replace(DB)
    meta = {'built_at': stamp(), 'signature': sig, 'mirror': str(MIRROR), 'rows_read': n, 'rows_kept': kept,
            'latest_contract': latest, 'suburbs': len(want),
            'source_note': 'NSW Valuer General sales via public mirror (official site blocks automated download)'}
    save(META, meta)
    return meta

def con():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c

def own_history(c, address):
    p = split_address(address)
    if not p:
        return []
    unit, house, (base, typ), sub = p
    rows = c.execute('SELECT * FROM sales WHERE suburb=? AND house=? AND street_base=? ORDER BY contract',
                     (sub, house, base)).fetchall()
    out = []
    for r in rows:
        if typ and r['street_type'] and r['street_type'] != typ:
            continue
        if (r['unit'] or '') != unit:   # a different dwelling at the same street number
            continue
        out.append({'contract': r['contract'], 'settlement': r['settlement'], 'price': r['price'],
                    'strata': bool(r['strata']), 'unit': r['unit'], 'area_m2': r['area']})
    return out

HOUSE_COND = "strata=0 AND purpose LIKE 'Residence%' AND (area IS NULL OR area BETWEEN 200 AND 1500)"
# VG data has no dwelling type. Townhouse-like = strata residence whose lot area is recorded at 120-600 m2;
# most apartment lots have no area or under 120 m2. When too few, fall back to all strata and say so.
TH_COND = "strata=1 AND purpose LIKE 'Residence%' AND area BETWEEN 120 AND 600"
STRATA_COND = "strata=1 AND purpose LIKE 'Residence%'"

def _recent(c, sub, cond, months_list, min_n):
    for m in months_list:
        since = (now().date() - datetime.timedelta(days=30 * m)).isoformat()
        rows = c.execute(f'SELECT * FROM sales WHERE suburb=? AND contract>=? AND {cond} ORDER BY contract DESC', (sub, since)).fetchall()
        if len(rows) >= min_n:
            return m, rows
    return months_list[-1], rows

def suburb_recent(c, suburb, kind, months=6, min_n=8):
    """Recent ordinary residential sales in the suburb for 'house' or 'townhouse'. Widens to 12 then 24 months."""
    sub = norm(suburb)
    fair = True
    if kind == 'house':
        m, rows = _recent(c, sub, HOUSE_COND, (months, 12, 24), min_n)
        note = 'non-strata residences on 200-1,500 m2'
    else:
        m, rows = _recent(c, sub, TH_COND, (months, 12, 24), 5)
        note = 'strata lots of 120-600 m2 (townhouse-like; VG data has no dwelling type)'
        if len(rows) < 5:
            m, rows = _recent(c, sub, STRATA_COND, (months, 12), min_n)
            note = 'too few townhouse-like sales, so this mixes townhouses and apartments: not a fair comparison'
            fair = False
    prices = [r['price'] for r in rows]
    return {'months': m, 'count': len(rows), 'fair_comparison': fair and len(rows) >= 5,
            'median': int(statistics.median(prices)) if prices else None,
            'p25': int(statistics.quantiles(prices, n=4)[0]) if len(prices) >= 4 else None,
            'p75': int(statistics.quantiles(prices, n=4)[2]) if len(prices) >= 4 else None,
            'latest': [{'address': f"{(r['unit'] + '/') if r['unit'] else ''}{r['house']} {r['street']}", 'contract': r['contract'],
                        'price': r['price'], 'area_m2': r['area']} for r in rows[:6]],
            'note': note}

def year_trend(c, suburb, kind):
    """Median of the latest 12 months vs the 12 months before (same kind)."""
    sub = norm(suburb)
    d = now().date()
    a, b, z = (d - datetime.timedelta(days=365)).isoformat(), (d - datetime.timedelta(days=730)).isoformat(), d.isoformat()
    cond = HOUSE_COND if kind == 'house' else TH_COND
    def med(lo, hi):
        p = [r[0] for r in c.execute(f"SELECT price FROM sales WHERE suburb=? AND contract>=? AND contract<? AND {cond}", (sub, lo, hi))]
        return (int(statistics.median(p)) if len(p) >= 8 else None), len(p)
    m1, n1 = med(a, z)
    m0, n0 = med(b, a)
    return {'median_last_12m': m1, 'n_last': n1, 'median_prior_12m': m0, 'n_prior': n0,
            'change_pct': round((m1 / m0 - 1) * 100, 1) if m1 and m0 else None}

if __name__ == '__main__':
    test = [a.split('=', 1)[1].split(',') for a in sys.argv if a.startswith('--test-suburbs=')]
    if test:
        DB = DATA / 'vg_sales_test.sqlite'; META = DATA / 'vg_sales_test_meta.json'
    m = build('--force' in sys.argv, test[0] if test else None)
    print('VG', json.dumps(m))
    c = con()
    print(own_history(c, '79 Sciberras Avenue, Schofields'))
    print(json.dumps(suburb_recent(c, 'Schofields', 'townhouse'))[:600])
    print(year_trend(c, 'Schofields', 'house'))
