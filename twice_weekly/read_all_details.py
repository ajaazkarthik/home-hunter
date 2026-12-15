#!/usr/bin/env python3
"""Catch-up read of listing descriptions for every priced home that passes the crime rule.

Same route and pacing as enrich.read_details (signed-in Brave, one tab, 4-8 s between pages, stops on
block words). Use when the per-run cap has left many homes unread. --count only prints how many are pending."""
import argparse, sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, load
from twice_weekly import enrich, crime as crime_mod, prices

def pending():
    cards = load(DATA / 'search_latest.json')['cards']
    crime_doc = load(DATA / 'suburb_crime_rates.json')
    keep = []
    for c in cards:
        cr = crime_mod.lookup(crime_doc, c['suburb'])
        if crime_mod.over_limit(cr, crime_doc['nsw_rate_per_100k'], enrich.LIMIT) or enrich.price_gate(c):
            continue
        keep.append(c)
    caps = enrich.CAPS
    # homes inside the house/townhouse caps first, cheapest first
    # street addresses first (the framework can only review an exact address), then inside caps, cheapest first
    import re
    keep.sort(key=lambda c: (bool(re.search(r'^\s*(lot\b|address available)|available on request', c['address'], re.I)),
                             (prices.parse(c['price_text'])[0] or 9e9) > caps[enrich.kind_of(c)],
                             prices.parse(c['price_text'])[0] or 9e9))
    return keep

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--cap', type=int, default=2000)
    ap.add_argument('--count', action='store_true')
    a = ap.parse_args()
    keep = pending()
    todo = [c for c in keep if not (enrich.DETAILS / f"{c['listing_id']}.json").exists()
            or 'description' not in load(enrich.DETAILS / f"{c['listing_id']}.json", {})]
    print('priced homes passing crime', len(keep), 'descriptions to read', len(todo), flush=True)
    if not a.count:
        done, status = enrich.read_details(keep, a.cap)
        print('READ_ALL_DONE', done, status, flush=True)
