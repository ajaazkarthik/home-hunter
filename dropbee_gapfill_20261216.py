"""Owner-approved one-off (Karthik, 16 Dec 2026 "Fill the 34 homes"): replace the 34 undated DropBee
suburb-card rows in monitor_home_frozen_history with the dated timeline from each home's own DropBee page,
read once in his signed-in Brave (scratch text under ~/workspace/dropbee_gapfill/pages, no raw archive here).

Reuses dropbee_guided_timeline.parse_timeline(). Where the strict parser refuses a DropBee display quirk,
lenient() keeps every displayed event and records the quirk instead of guessing:
  - "Relisted | Relisted | $X" (label in place of "Price")            -> Relisted at $X
  - a Drop/Rise repeating the previous price (echo of the relist change) -> dropped, kept in provider_quirks
  - a Drop/Rise straight after Withdrawn, with no Relisted event        -> Relisted, provider_label kept
  - Withdrawn as the first event (earlier campaign hidden)              -> kept; first_listed_date left empty
  - Listed on the same day and price as Relisted                       -> counted once
The old was/now suburb-card values stay in replaced_suburb_card. Frozen freeze rule is unchanged otherwise.
Usage: dropbee_gapfill_20261216.py PARSED_JSON [--apply]
"""
import json, re, sys, datetime as dt, sqlite3, pathlib
from dropbee_guided_timeline import parse_timeline, change_amount, EVENTS
from dropbee_personal_resume import amount
ROOT = pathlib.Path(__file__).resolve().parent
DB = ROOT / 'data/search_twice_weekly/listing_history.sqlite'
W = pathlib.Path('/Users/priya/workspace/dropbee_gapfill')
NOTE = ('Provider-reported observed events from the home\'s own DropBee page, read once 16 Dec 2026 on owner request; '
        'not independent original ad verification. Relists kept separate; current REA guide unchanged.')

def blocks(text):
    lines = [x.strip() for x in text.splitlines()]
    s = lines.index('Price history'); e = lines.index('About this home', s + 1)
    idx = [i for i in range(s + 1, e) if re.fullmatch(r'\d{2}/\d{2}/\d{4}', lines[i])]
    for i, j in zip(idx, idx[1:] + [e]):
        yield dt.datetime.strptime(lines[i], '%d/%m/%Y').date().isoformat(), lines[i + 1], lines[i + 2:j]

def lenient(text):
    out, quirks = [], []; prev = None; last = None
    for d, label, b in blocks(text):
        ev = EVENTS.get(label.casefold())
        if not ev: raise ValueError('unknown event ' + label)
        price = None
        if ev != 'Withdrawn':
            k = b.index('Price') if 'Price' in b else b.index('Relisted') if (ev == 'Relisted' and 'Relisted' in b) else None
            price = amount(b[k + 1]) if k is not None and k + 1 < len(b) else None
            if price is None: raise ValueError('no price on ' + d)
        rec = dict(date=d, event=ev, price=price)
        if ev == 'Listed' and out and out[-1]['event'] == 'Relisted' and out[-1]['date'] == d and out[-1]['price'] == price:
            quirks.append(f'{d}: Listed shown on the same day and price as Relisted; not counted twice')
            continue
        if ev == 'Withdrawn' and not out:
            quirks.append(f'{d}: Withdrawn is the first event shown; the earlier campaign\'s listing date and price are not on the page')
        if ev in ('Drop', 'Rise'):
            if prev is None and last is not None:          # movement shown right after Withdrawn
                rec.update(event='Relisted', provider_label=ev, relist_change=price - last,
                           relist_change_pct=round(abs(price - last) / last * 100, 6))
                quirks.append(f'{d}: {ev} shown after Withdrawn with no Relisted event; recorded as Relisted')
            elif price == prev:
                quirks.append(f'{d}: {ev} shown at unchanged price ${price:,} (repeats earlier change); not counted')
                continue
            else:
                if (price < prev) != (ev == 'Drop'): raise ValueError('direction mismatch ' + d)
                rec.update(change=price - prev, pct=round(abs(price - prev) / prev * 100, 6))
        elif ev == 'Relisted' and last is not None:
            rec.update(relist_change=price - last, relist_change_pct=round(abs(price - last) / last * 100, 6))
        if out and d < out[-1]['date']: raise ValueError('unsorted')
        out.append(rec); prev = price
        if price is not None: last = price
    ok_start = out and (out[0]['event'] in ('Listed', 'Relisted') or
                        (out[0]['event'] == 'Withdrawn' and len(out) > 1 and out[1]['event'] == 'Relisted'))
    if not ok_start: raise ValueError('incomplete first event')
    return out, quirks

def slug(a): return re.sub(r'[^a-z0-9]+', '-', a.lower()).strip('-')

def main():
    parsed = json.load(open(sys.argv[1])); apply = '--apply' in sys.argv
    c = sqlite3.connect(DB); rows = []
    frozen = {k: json.loads(p) for k, p in c.execute('select dwelling_key,payload from monitor_home_frozen_history')}
    for k, r in parsed.items():
        old = frozen.get(k)
        if old is None or old.get('price_history'): print('SKIP not a gap row', k); continue
        txt = (W / 'pages' / (slug(r['address']) + '.txt')).read_text()
        try: ev = parse_timeline(txt, r['address']); quirks = []; how = 'strict'
        except ValueError:
            ev, quirks = lenient(txt); how = 'lenient'
        if how == 'strict':
            assert lenient(txt)[0] == ev, 'lenient parser disagrees with strict on ' + k
        if any(e['date'] > '2026-12-16' for e in ev): raise ValueError('future event ' + k)
        first = ev[0]; a = next(e['price'] for e in ev if e['price'] is not None); lastp = next(e['price'] for e in reversed(ev) if e['price'] is not None)
        p = dict(basis='dated individual property page timeline', earlier_observed_price=a,
                 first_listed_date=first['date'] if first['event'] == 'Listed' else None,
                 first_listed_price=a if first['event'] == 'Listed' else None, note=NOTE, price_history=ev,
                 provider_current_price=lastp, reduction_aud=a - lastp, reduction_pct=100 * (a - lastp) / a,
                 reported_movement_badge=None, days_on_market=r.get('dom'), reported_availability=r.get('status'),
                 source_url=r['url'], observed_on='2026-12-16', parser=how, provider_quirks=quirks,
                 owner_approval='Karthik 16 Dec 2026: Fill the 34 homes (one-off exception to the DropBee freeze)',
                 replaced_suburb_card=old)
        rows.append((k, p))
        print(how.upper().ljust(8), r['address'], '|', ' ; '.join(f"{e['date']} {e['event']} {e['price']}" for e in ev), '| DOM', r.get('dom'), '|', quirks or '')
    print(len(rows), 'rows ready')
    if apply:
        with c:
            for k, p in rows:
                c.execute('update monitor_home_frozen_history set payload=? where dwelling_key=?',
                          (json.dumps(p, ensure_ascii=False, sort_keys=True, separators=(',', ':')), k))
        print('APPLIED', len(rows))

if __name__ == '__main__':
    main()
