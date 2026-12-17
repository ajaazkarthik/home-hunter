#!/usr/bin/env python3
"""Suburb crime rate vs the NSW average, from official data.

Rate = BOCSAR recorded criminal incidents (all offence categories, latest 12 months in
SuburbData.csv) per 100,000 residents (ABS 2021 Census usual residents for the suburb).
NSW average = all incidents across every NSW suburb in the same file / NSW 2021 residents
(sum of all NSW SAL populations). Exclusion rule (owner, 12 Dec 2026): suburb rate above the
NSW average = exclude; equal or below = keep.
Caveats recorded in the output: 2021 population understates fast-growing suburbs (rate looks
higher), business and transport hubs attract visitors (rate looks higher), small suburbs swing.
Also stores a violent and property subtotal (assault, robbery, sexual offences, break and enter,
motor vehicle theft, steal from dwelling or vehicle, malicious damage) for context only.
Refreshed when the BOCSAR file changes (HEAD Last-Modified). Usage: crime.py [--refresh]
"""
import argparse, csv, io, sys, urllib.request, zipfile
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, SRC, norm, save, load, stamp, UA
from twice_weekly import area

URL = 'https://bocsarblob.blob.core.windows.net/bocsar-open-data/SuburbData.zip'
ZIP = SRC / 'bocsar_SuburbData.zip'
OUT = DATA / 'suburb_crime_rates.json'
CORE = {'Domestic violence related assault', 'Non-domestic violence related assault', 'Robbery with a firearm',
        'Robbery with a weapon not a firearm', 'Robbery without a weapon', 'Sexual assault',
        'Break and enter dwelling', 'Motor vehicle theft', 'Steal from dwelling', 'Steal from motor vehicle',
        'Malicious damage to property'}

def fetch_if_new():
    head = urllib.request.Request(URL, headers={'User-Agent': UA}, method='HEAD')
    with urllib.request.urlopen(head, timeout=30) as r:
        lm = r.headers.get('Last-Modified', '')
    old = load(OUT, {})
    if ZIP.exists() and old.get('source_last_modified') == lm:
        return lm, False
    tmp = ZIP.with_suffix('.part')
    with urllib.request.urlopen(urllib.request.Request(URL, headers={'User-Agent': UA}), timeout=180) as r:
        tmp.write_bytes(r.read())
    zipfile.ZipFile(tmp).testzip()
    tmp.replace(ZIP)
    return lm, True

def build(refresh=False):
    lm, changed = fetch_if_new()
    old = load(OUT, {})
    if old and not changed and not refresh:
        return old
    pop = area.population()
    nsw_pop = sum(v[2] for v in pop.values())
    with zipfile.ZipFile(ZIP) as z:
        # BOCSAR renames the CSV each quarter (SuburbData.csv, then SuburbData26Q3.csv in the Nov 2026 release),
        # so take the one SuburbData*.csv inside instead of a fixed name (fix 16 Dec 2026).
        names = [n for n in z.namelist() if n.lower().endswith('.csv') and n.rsplit('/', 1)[-1].lower().startswith('suburbdata')]
        if len(names) != 1:
            raise SystemExit(f'BOCSAR_FORMAT_CHANGED: expected one SuburbData*.csv in {ZIP.name}, found {z.namelist()}')
        print('BOCSAR file', names[0], 'Last-Modified', lm, flush=True)
        reader = csv.DictReader(io.TextIOWrapper(z.open(names[0]), encoding='utf-8-sig', newline=''))
        months = [f for f in reader.fieldnames if f[-4:].isdigit() and len(f) == 8][-12:]
        tot, core = {}, {}
        for row in reader:
            n = norm(row['Suburb'])
            if not n:
                continue
            v = sum(int(row[m]) for m in months if (row[m] or '').strip().isdigit())
            tot[n] = tot.get(n, 0) + v
            if row['Subcategory'] in CORE:
                core[n] = core.get(n, 0) + v
    nsw_inc = sum(tot.values())
    nsw_rate = nsw_inc / nsw_pop * 1e5
    nsw_core = sum(core.values()) / nsw_pop * 1e5
    rows = {}
    for n, inc in tot.items():
        p = pop.get(n)
        if not p or p[2] <= 0:
            continue
        rate = inc / p[2] * 1e5
        rows[n] = {'suburb': p[1], 'population_2021': p[2], 'incidents_12m': inc,
                   'rate_per_100k': round(rate, 1), 'violent_property_rate_per_100k': round(core.get(n, 0) / p[2] * 1e5, 1),
                   'vs_nsw_pct': round((rate / nsw_rate - 1) * 100, 1),
                   'above_nsw_average': rate > nsw_rate,
                   'small_population_warning': p[2] < 2000}
    doc = {'built_at': stamp(), 'source': URL, 'source_last_modified': lm,
           'period': f'{months[0]} to {months[-1]}', 'population_source': area.ABS_URL,
           'nsw_population_2021': nsw_pop, 'nsw_incidents_12m': nsw_inc,
           'nsw_rate_per_100k': round(nsw_rate, 1), 'nsw_violent_property_rate_per_100k': round(nsw_core, 1),
           'rule': 'exclude a home when its suburb all-offence rate is above the NSW average; equal or below stays',
           'caveats': ['2021 Census population: fast-growing suburbs look worse than they are',
                       'shopping, nightlife and transport hubs count visitor incidents against residents',
                       'suburbs under 2,000 residents swing a lot year to year',
                       'recorded incidents reflect reporting and policing, not only risk'],
           'suburbs': rows}
    save(OUT, doc)
    return doc

def lookup(doc, suburb):
    return doc['suburbs'].get(norm(suburb))

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--refresh', action='store_true')
    d = build(ap.parse_args().refresh)
    print('CRIME period', d['period'], 'NSW rate', d['nsw_rate_per_100k'], 'suburbs', len(d['suburbs']))
    for s in ('Parramatta', 'Blacktown', 'West Ryde', 'Kellyville', 'Mount Druitt', 'Schofields'):
        r = lookup(d, s)
        print(s, r and (r['rate_per_100k'], r['vs_nsw_pct'], r['above_nsw_average']))


def over_limit(rec, nsw_rate, multiple):
    """True when the suburb's rate is above the owner's limit (multiple x the NSW average)."""
    return bool(rec and rec.get('rate_per_100k') is not None and rec['rate_per_100k'] > multiple * nsw_rate)
