#!/usr/bin/env python3
"""Seed listing_history.sqlite with older REA card captures already on disk, so price changes can be
measured from before the twice-weekly search started. Read-only on the old files; safe to re-run."""
import glob, json, sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from twice_weekly.common import ROOT
from twice_weekly import rea_search, prices

def seed():
    con = rea_search.db()
    added = 0
    files = sorted(glob.glob(str(ROOT / 'data' / 'rea_*.json')))
    for f in files:
        try:
            d = json.load(open(f))
        except Exception:
            continue
        if not isinstance(d, dict) or not isinstance(d.get('properties'), list):
            continue
        sm = d.get('summary') if isinstance(d.get('summary'), dict) else {}
        cap = next((x.get(k) for x in (d, sm) for k in ('capture_date', 'captured_at', 'captured_on', 'snapshot_at', 'created_at')
                    if isinstance(x.get(k), str) and x.get(k)[:2] == '20'), None)
        if not cap:
            continue
        src = 'seed:' + f.rsplit('/', 1)[-1]
        for p in d['properties']:
            pid = str(p.get('property_id') or '').strip()
            ptxt = p.get('price_text') or p.get('advertised_price')
            if not pid.isdigit() or not ptxt:
                continue
            lo, hi = prices.parse(ptxt)
            con.execute('''INSERT OR IGNORE INTO listings VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
                        (pid, p.get('url') or p.get('canonical_url'), p.get('address'), p.get('suburb'), p.get('property_type_on_card') or p.get('property_type'),
                         p.get('bedrooms'), p.get('bathrooms'), p.get('car_spaces') or p.get('parking'), cap, cap, src))
            cur = con.execute('INSERT OR IGNORE INTO observations VALUES(?,?,?,?,?,?,?,?)',
                              (pid, cap, src, ptxt, lo, hi, ' '.join(p.get('status_text') or []), None))
            added += cur.rowcount
            con.execute('UPDATE listings SET first_seen=min(first_seen, ?) WHERE listing_id=?', (cap, pid))
    con.commit()
    n = con.execute('SELECT count(*), count(DISTINCT listing_id) FROM observations').fetchone()
    return added, n

if __name__ == '__main__':
    a, n = seed()
    print('SEED added', a, 'observations total', n[0], 'listings', n[1])
