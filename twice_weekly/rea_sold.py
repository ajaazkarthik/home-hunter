#!/usr/bin/env python3
"""Sold check of the Monday/Thursday search (owner, 16 Dec 2026: "Add the sold step", then: for the homes the
search missed, "search that as house alone individually and see whether it is sold. If it is completely removed,
then you say that it's not listed. But if it is there and it is sold, mark it as sold.").

Which homes: only homes that LEFT the search. A home that showed a price in an earlier twice-weekly run (from 12 Dec)
and is not in the current run. Homes still in the search are not opened. Homes last seen with no price shown are
out of scope (REA's price-only filter hides them and the owner drops no-price listings).

How: each such home's own REA listing page (by its listing ID URL) is opened once in the owner's signed-in Brave,
same native copy as rea_search.py (no Playwright, headless, CDP or Chrome), one page at a time, 6 to 10 s apart,
at most MAX_PAGES per run. REA keeps a sold listing at the same URL and shows "Sold on <date>" with the price or
"price withheld". The page decides:
  SOLD                 page shows Sold on <date> and one price          -> sold mark + sale evidence
  SOLD_PRICE_WITHHELD  page shows Sold on <date> and no single price    -> sold mark (date only) + evidence
  STILL_LISTED         page still for sale (often no price now, or under offer/contract) -> checked again next run
  NOT_LISTED           listing removed from REA (withdrawn, leased or sold off market; not confirmed)
                       -> checked again on the next two runs (agents post sold results late), then left as not listed
  UNCLEAR              page could not be read as one of the above; raw copy kept, checked again next run
A home is marked sold ONLY when its own listing page says Sold and the page address matches the full street address.
Leaving the search never marks a sale.

Writes (framework DB data/search_twice_weekly/listing_history.sqlite):
  monitor_left_search_checks       latest result per listing ID that left the search (status, price, dates, checks)
  monitor_tracked_home_sold        the sold mark (read by the buyer site: /estimates and under-offer pages)
  monitor_liquidity_sale_evidence  one row per sale, market_liquidity_agent.import_sales shape, so the existing
                                   market_liquidity_agent / recent_sales_agent / recommendation outcomes use it
  monitor_rea_sold_runs            one receipt per run; also data/search_twice_weekly/sold_latest.json
Raw page copies: snapshots/sold_check_<time>.txt.gz.
A block, CAPTCHA or sign-in wall stops the step (RULES.md 3.8). The runner treats the step as optional.
Usage: rea_sold.py [--max-pages N] [--dry-run] [--only LISTING_ID ...] [--classify FILE ADDRESS]
"""
import argparse, datetime as dt, gzip, json, random, re, signal, sqlite3, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, now, stamp, save
from twice_weekly import brave_page, prices
from twice_weekly.rea_search import BLOCK_WORDS
from listing_facts import address_key

DB = DATA / 'listing_history.sqlite'
SNAP = DATA / 'snapshots'
PROGRESS = DATA / 'progress.log'
MAX_PAGES = 70
PAUSE = (4, 6)                    # was (6, 10); back off again if REA shows checks
TRACK_FROM = '2026-12-12'      # first twice-weekly run; older seed rows are not checked
STOP_DAYS = 75                 # a home gone longer than this is not checked again
NOT_LISTED_RECHECKS = 0          # a 404 listing page stays gone: one check is enough (Dec 16 speed-up)

SCHEMA = """
CREATE TABLE IF NOT EXISTS monitor_left_search_checks(listing_id TEXT PRIMARY KEY, dwelling_key TEXT NOT NULL,
  address TEXT NOT NULL, url TEXT NOT NULL, last_seen_in_search TEXT, last_state TEXT, status TEXT NOT NULL,
  sold_price INT, price_text TEXT, sold_date TEXT, page_note TEXT, first_checked TEXT, last_checked TEXT,
  checks INT NOT NULL DEFAULT 0, not_listed_checks INT NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS monitor_tracked_home_sold(dwelling_key TEXT NOT NULL, listing_id TEXT, address TEXT NOT NULL,
  status TEXT NOT NULL, sold_price INT, price_text TEXT, sold_date TEXT NOT NULL, source_url TEXT, match_basis TEXT,
  last_seen_for_sale TEXT, last_state TEXT, last_guide_low INT, last_guide_high INT, evidence_id TEXT, recorded_at TEXT NOT NULL,
  PRIMARY KEY(dwelling_key, sold_date));
CREATE TABLE IF NOT EXISTS monitor_rea_sold_runs(run_at TEXT PRIMARY KEY, status TEXT, pages INT, cards INT,
  tracked INT, matched_new INT, payload TEXT NOT NULL);
"""
MONTHS = {m: i for i, m in enumerate(('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'), 1)}
FINAL = ('SOLD', 'SOLD_PRICE_WITHHELD')


def parse_day(s):
    m = re.search(r'(\d{1,2})\s+([A-Za-z]{3})[a-z]*\s+(\d{4})', s or '')
    if not m or m.group(2).lower() not in MONTHS:
        return None
    try:
        return dt.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    except ValueError:
        return None


def street_on_page(head, address):
    want = address_key(address)
    for x in head:
        if re.match(r'^\d', x) and ',' in x:
            parts = [p.strip() for p in x.split(',')]
            if want and address_key(', '.join(parts[:2])) == want:
                return True
    return False


def classify(text, address):
    """Read one copied listing page. Returns dict(status, price, price_text, sold_date, note)."""
    lines = [x.strip() for x in (text or '').split('\n') if x.strip()]
    head = lines[:60]
    joined = ' | '.join(head)
    low = (text or '').lower()
    if any(w in low for w in BLOCK_WORDS) and len(lines) < 80:
        return dict(status='BLOCKED', note='block or check page')
    crumb = next((x for x in head[:8] if x in ('Buy', 'Sold', 'Rent')), None)
    on_page = street_on_page(head, address)
    m = re.search(r'Sold on (\d{1,2} [A-Za-z]{3,9} \d{4})', joined)
    if crumb == 'Sold' and m:
        if not on_page:
            return dict(status='UNCLEAR', note='sold page, but its address does not match ours')
        i = next(k for k, x in enumerate(head) if x.startswith('Sold on'))
        ptext = head[i - 1] if i else ''
        lo, hi = prices.parse(ptext) if ptext.startswith('$') else (None, None)
        price = lo if lo and lo == hi else None
        return dict(status='SOLD' if price else 'SOLD_PRICE_WITHHELD', price=price,
                    price_text=ptext if (ptext.startswith('$') or 'withheld' in ptext.lower() or 'contact' in ptext.lower()) else 'Price withheld',
                    sold_date=str(parse_day(m.group(1)) or ''), note='own REA listing page shows Sold')
    if crumb == 'Buy' and on_page:
        st = next((x for x in head if x.lower() in ('under offer', 'under contract', 'deposit taken')), '')
        shown = next((x for x in head if x.startswith('$') or x.lower() in ('price on request', 'contact agent', 'auction')), '')
        return dict(status='STILL_LISTED', note='still for sale' + (', ' + st.lower() if st else '')
                    + (', price now shown as ' + shown if shown else ''))
    if re.search(r"(off the market|error code is 404|no longer available|page not found|can.t find|couldn.t find|isn.t available|been removed|off market)", low) \
            or (crumb is None and not on_page):
        gone = 'error code is 404' in low or 'off the market' in low
        return dict(status='NOT_LISTED', note='REA listing page is gone (404, "off the market")' if gone
                    else 'listing removed from REA: ' + ' '.join(head[1:3])[:80])
    return dict(status='UNCLEAR', note=('crumb %s, address on page %s: ' % (crumb, on_page)) + joined[:120])


def candidates(c, today, only=None):
    """Homes that left the search: priced in an earlier twice-weekly run, not in the current run."""
    run_at = dict(c.execute('select name,value from monitor_state')).get('current_search_run')
    if not run_at:
        raise SystemExit('No current search run in monitor_state')
    try:
        prev = {r[0]: r for r in c.execute('select listing_id,status,last_checked,not_listed_checks,checks from monitor_left_search_checks')}
    except sqlite3.OperationalError:
        prev = {}
    out = []
    for lid, url, addr, first, last in c.execute('select listing_id,url,address,first_seen,last_seen from listings where last_seen>=? and last_seen<>?',
                                                  (TRACK_FROM, run_at)).fetchall():
        lid = str(lid)
        if only and lid not in only:
            continue
        if not url or not re.match(r'^\d', addr or ''):
            continue
        obs = c.execute('select seen_at,price_low,price_high,banner from observations where listing_id=? order by seen_at', (lid,)).fetchall()
        if not obs or obs[-1][1] is None:
            continue                       # last seen with no price shown: out of scope
        if (today - dt.date.fromisoformat(last[:10])).days > STOP_DAYS:
            continue
        p = prev.get(lid)
        if p and not only:
            if p[1] in FINAL:
                continue
            if p[1] == 'NOT_LISTED' and p[3] > NOT_LISTED_RECHECKS:
                continue
            if p[2] and p[2] >= run_at:
                continue                   # already checked after this search run
        priced = [o for o in obs if o[1]]
        out.append(dict(listing_id=lid, url=url.split('?')[0], address=addr, key=address_key(addr), last_seen=last,
                        first=(first or last)[:10],
                        state='Under offer' if 'under offer' in (obs[-1][3] or '').lower() else 'For sale',
                        guide=(priced[-1][1], priced[-1][2] or priced[-1][1], priced[-1][0][:10]),
                        checked=p[2] if p else '', prev=p[1] if p else None))
    out.sort(key=lambda h: (h['checked'] != '', h['checked'], h['last_seen']))   # never checked first, then oldest check
    return run_at, out


def evidence_row(home, r, observed):
    g = home['guide']
    qualified = bool(g and g[0] and g[2] < r['sold_date'])
    url = home['url']
    kind = 'townhouse' if re.search(r'townhouse|villa|terrace|duplex|semi', url) else 'house'
    return {'address': home['address'], 'kind': kind, 'sold_date': r['sold_date'], 'observed_on': observed,
            'price': r.get('price'), 'listing_id': home['listing_id'], 'source': url,
            'guide_low': g[0] if qualified else None, 'guide_high': g[1] if qualified else None,
            'guide_date': g[2] if qualified else '', 'guide_qualified': qualified,
            'guide_source': 'twice-weekly REA search card before sale' if qualified else None,
            'price_source': 'REA listing page marked Sold' if r.get('price') else None,
            'price_text': r.get('price_text'),
            'scope': 'Own REA listing page (same listing ID and street address) marked Sold; registration not implied'}


def store(c, home, r, run_at, observed):
    import market_liquidity_agent as m
    new = None
    # the page is this listing ID's own page, so the sale belongs to this campaign even when the sold (exchange) date
    # falls before we first saw the card: agents often leave the card up for days after exchange (10 Calotis Cres)
    if r['status'] in FINAL and r.get('sold_date'):
        ev = evidence_row(home, r, observed)
        eid = m.digest(ev)
        c.execute('insert or ignore into monitor_liquidity_sale_evidence values(?,?,?,?)', (eid, home['key'], ev['sold_date'], m.canonical(ev)))
        n = c.execute('insert or ignore into monitor_tracked_home_sold values(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                      (home['key'], home['listing_id'], home['address'], r['status'], r.get('price'), r.get('price_text'), r['sold_date'],
                       home['url'], 'own REA listing page, same listing ID and street address', home['last_seen'], home['state'],
                       home['guide'][0], home['guide'][1], eid, run_at)).rowcount
        if n:
            new = dict(address=home['address'], sold_date=r['sold_date'], price=r.get('price'), price_text=r.get('price_text'), was=home['state'])
    elif r['status'] in FINAL:
        r = dict(r, status='UNCLEAR', note='sold page without a readable sold date')
    c.execute('''insert into monitor_left_search_checks values(?,?,?,?,?,?,?,?,?,?,?,?,?,1,?)
      on conflict(listing_id) do update set status=excluded.status, sold_price=excluded.sold_price, price_text=excluded.price_text,
      sold_date=excluded.sold_date, page_note=excluded.page_note, last_checked=excluded.last_checked,
      last_seen_in_search=excluded.last_seen_in_search, last_state=excluded.last_state, checks=checks+1,
      not_listed_checks=not_listed_checks+excluded.not_listed_checks''',
              (home['listing_id'], home['key'], home['address'], home['url'], home['last_seen'], home['state'], r['status'],
               r.get('price'), r.get('price_text'), r.get('sold_date'), r.get('note'), run_at, run_at,
               1 if r['status'] == 'NOT_LISTED' else 0))
    return new, r['status'], r


class TimeCap(Exception):
    pass


def _on_term(signum, frame):
    raise TimeCap()


def run(max_pages=MAX_PAGES, dry=False, only=None):
    signal.signal(signal.SIGTERM, _on_term)
    today = now().date()
    con = sqlite3.connect(f'file:{DB}?mode=ro', uri=True, timeout=60) if dry else sqlite3.connect(DB, timeout=60)
    if not dry:
        con.executescript(SCHEMA + __import__('market_liquidity_agent').SCHEMA)
    run_at = stamp()
    search_run, homes = candidates(con, today, set(only) if only else None)
    prog = None if dry else PROGRESS.open('a')

    def progress(msg):
        line = f"{now():%H:%M:%S} {msg}"
        print(line, flush=True)
        if prog:
            prog.write(line + '\n'); prog.flush()

    progress(f'SOLD check start: {len(homes)} homes left the search since an earlier run '
             f'({sum(h["state"] == "Under offer" for h in homes)} were under offer); page cap {max_pages}')
    if dry:
        for h in homes[:120]:
            progress(f'SOLD plan {h["listing_id"]} {h["address"]} | left after {h["last_seen"][:10]} | {h["state"]} | last check {h["checked"] or "-"}')
        con.close()
        return dict(status='DRY_RUN', tracked=len(homes))
    status, note, pages, counts, new, results = 'OK', '', 0, {}, [], []
    t0 = time.time()
    if homes:
        SNAP.mkdir(parents=True, exist_ok=True)
        raw = gzip.open(SNAP / f"sold_check_{now():%Y%m%d_%H%M}.txt.gz", 'wt')
        front = brave_page.front_app()
        tab = 0
        try:
            for i, h in enumerate(homes):
                if pages >= max_pages:
                    status, note = 'PAGE_CAP', f'stopped at {max_pages} pages; {len(homes) - i} homes wait for the next run'
                    break
                if i:
                    time.sleep(random.uniform(*PAUSE))
                tab, text, html = brave_page.read(h['url'], tab, quick=True)
                r = classify(text, h['address'])
                if r['status'] == 'UNCLEAR' and len(text) < 1500:
                    time.sleep(3)
                    tab, text, html = brave_page.read(h['url'], tab, quick=True)
                    r = classify(text, h['address'])
                pages += 1
                raw.write(f'\n===== {h["url"]} {h["address"]}\n{text}\n'); raw.flush()
                if r['status'] == 'BLOCKED':
                    status, note = 'BLOCKED', f'REA showed a block or check page at home {i + 1}; step stopped'
                    break
                got, st, r = store(con, h, r, run_at, str(today))
                con.commit()
                counts[st] = counts.get(st, 0) + 1
                if got:
                    new.append(got)
                results.append(dict(listing_id=h['listing_id'], address=h['address'], was=h['state'], status=st, price=r.get('price'),
                                    price_text=r.get('price_text'), sold_date=r.get('sold_date'), note=r.get('note')))
                progress(f'SOLD check {i + 1}/{len(homes)} {h["address"]}: {st}'
                         + (f' {r.get("price_text")} on {r.get("sold_date")}' if st in FINAL else f' ({(r.get("note") or "")[:70]})'))
        except TimeCap:
            status, note = 'TIME_CAP', f'stopped by the runner time cap after {pages} pages; results so far are kept'
        except RuntimeError as e:
            status, note = 'BRAVE_READ_FAILED', str(e)[:300]
        finally:
            signal.signal(signal.SIGTERM, signal.SIG_IGN)
            raw.close()
            brave_page.close(tab, front)
            progress(f'SOLD timing pages {pages} in {time.time() - t0:.0f}s')
    else:
        status = 'NOTHING_TO_CHECK'
    doc = dict(run_at=run_at, search_run=search_run, status=status, note=note, pages=pages, homes_to_check=len(homes),
               counts=counts, newly_sold=len(new), newly_sold_with_price=sum(1 for x in new if x['price']), sold=new, results=results,
               rule='Marked sold only when the home\'s own REA listing page says Sold and shows the same street address. '
                    'Not listed = removed from REA, sale not confirmed. Leaving the search never marks a sale.')
    con.execute('insert or replace into monitor_rea_sold_runs values(?,?,?,?,?,?,?)',
                (run_at, status, pages, pages, len(homes), len(new), json.dumps(doc, ensure_ascii=False)))
    con.commit()
    con.close()
    if not only:
        save(DATA / 'sold_latest.json', doc)
    progress(f'SOLD_DONE {status} pages {pages} {json.dumps(counts)} newly sold {len(new)} {note}')
    return doc


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-pages', type=int, default=MAX_PAGES)
    ap.add_argument('--dry-run', action='store_true', help='list the homes to check; Brave untouched, nothing written')
    ap.add_argument('--only', nargs='*', help='check only these listing IDs (sample check)')
    ap.add_argument('--classify', nargs=2, metavar=('FILE', 'ADDRESS'), help='classify a saved page copy')
    a = ap.parse_args()
    if a.classify:
        print(json.dumps(classify(Path(a.classify[0]).read_text(), a.classify[1])))
        sys.exit(0)
    d = run(a.max_pages, a.dry_run, a.only)
    sys.exit(0 if d['status'] in ('OK', 'DRY_RUN', 'NOTHING_TO_CHECK', 'PAGE_CAP') else 2)
