#!/usr/bin/env python3
"""REA Buy search through the owner's signed-in Brave (native copy), all result pages, stored locally.

Filters set in the REA search URL: House + Townhouse, 3+ bedrooms, 1+ bathroom, 1+ car space, up to
$1,000,000, the suburbs in search_area.json that are within 90 minutes of Parramatta (batched), no
surrounding suburbs. Every result card is stored with its REA listing ID, link, address, price text,
layout, type, banner (for example "Price reduced") and inspection or auction line.
Pacing: one page at a time, 4 to 8 seconds apart (plus the load itself), at most MAX_PAGES pages per run. Any block,
CAPTCHA or sign-in wall stops the whole run and is reported (RULES.md section 3.8).
Usage: rea_search.py [--max-pages N] [--batch-size N] [--only-batch K]
"""
import argparse, gzip, html as H, json, math, random, re, signal, sqlite3, sys, time, urllib.parse
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, SEARCH, now, stamp, save, load, norm
from twice_weekly import brave_page, prices

SNAP = DATA / 'snapshots'
DB = DATA / 'listing_history.sqlite'
MAX_PAGES = 160
PAGE_PAUSE = (4, 8)   # seconds between page loads, on top of the ~8 s each load takes
PROGRESS = DATA / 'progress.log'
BLOCK_WORDS = ('access denied', 'verify you are human', 'are you a robot', 'unusual traffic', 'captcha',
               'pardon our interruption', 'request unsuccessful', 'please enable cookies')

def location(s):
    """A suburb row from search_area.json, or a REA region name such as 'Western Sydney'."""
    if isinstance(s, str):
        return f"{s.lower()}, nsw"
    return f"{s['suburb'].lower()}, nsw {s['postcode']}"

def search_url(suburbs, page):
    loc = '%3b+'.join(urllib.parse.quote_plus(location(s)).replace('%2C', ',') for s in suburbs)
    return (f"https://www.realestate.com.au/buy/property-{'-'.join(SEARCH['types'])}-with-{SEARCH['min_beds']}-bedrooms-between-0-"
            f"{SEARCH['max_price']}-in-{loc}/list-{page}?numBaths={SEARCH['min_baths']}&numParkingSpaces={SEARCH['min_cars']}"
            f"&includeSurrounding=false&source=refinement"
            + ("&misc=ex-no-display-price" if SEARCH.get("only_with_price",True) else ""))
            # misc=ex-no-display-price = REA's own "only show properties with a price" filter (owner, 14 Dec 2026).
            # Checked live 14 Dec on Blacktown: 70 -> 50 homes, all 20 removed had no price. The numeric-price admission gate stays independent, even when the collection toggle is off.

def text_of(fragment):
    t = re.sub(r'<[^>]+>', ' ', fragment)
    return ' '.join(H.unescape(t).split())

def parse_cards(html):
    cards = []
    html = re.sub(r'\s(?:style|srcset|sizes)="[^"]*"', '', html)  # the clipboard copy inlines every style
    for art in re.findall(r'<article[^>]*data-testid="ResidentialCard".*?</article>', html, flags=re.S):
        link = re.search(r'href="(https://www\.realestate\.com\.au/property-([a-z+-]+?)-nsw-([a-z0-9+-]+?)-(\d{6,}))"', art)
        if not link:
            continue
        def li(word):
            m = re.search(r'aria-label="(\d+) ' + word, art)
            return int(m.group(1)) if m else None
        price = re.search(r'class="property-price[^"]*">(.*?)</span>', art, flags=re.S)
        addr = re.search(r'residential-card__details-link[^>]*>(.*?)</a>', art, flags=re.S)
        ptype = re.search(r'<span aria-hidden="true">•</span><p[^>]*>(.*?)</p>', art, flags=re.S)
        banner = re.search(r'residential-card__banner-strip[^>]*>(.*?)</div>', art, flags=re.S)
        insp = re.search(r'inspection__long-label">(.*?)</span>', art)
        auction = re.findall(r'<span role="text"[^>]*>(.*?)</span>', art)
        address = text_of(addr.group(1)) if addr else ''
        def area_label(kind):
            for label in re.findall(r'aria-label="([^"]+)"',art):
                label=H.unescape(label)
                if not re.search(r'\b'+kind+r'\s+(?:size|area)\b',label,re.I):continue
                from property_size import parse_area
                if v:=parse_area(label):return v
            return None
        cards.append({
            'listing_id': link.group(4), 'url': link.group(1).split('?')[0],
            'url_type': link.group(2), 'address': address,
            'suburb': address.split(',')[-1].strip() if ',' in address else link.group(3).replace('+', ' ').title(),
            'price_text': text_of(price.group(1)) if price else '',
            'beds': li('bedroom'), 'baths': li('bathroom'), 'cars': li('car space'),
            'property_type': text_of(ptype.group(1)) if ptype else '',
            'land_m2': area_label('land'), 'floor_m2': area_label('floor'),
            'banner': text_of(banner.group(1)) if banner else '',
            'inspection': text_of(insp.group(1)) if insp else '',
            'auction': ' '.join(text_of(a) for a in auction) if auction else '',
        })
    return cards

def total_of(text):
    m = re.search(r'Showing\s+\d+\s*[–-]\s*\d+\s+of\s+([\d,]+)\s+propert', text)
    if m:
        return int(m.group(1).replace(',', ''))
    if re.search(r'No exact matches|(?<![\d,.])0 properties|\bno properties', text, re.I):
        return 0
    return None

def db():
    con = sqlite3.connect(DB)
    con.executescript('''
    CREATE TABLE IF NOT EXISTS listings(listing_id TEXT PRIMARY KEY, url TEXT, address TEXT, suburb TEXT,
      property_type TEXT, beds INT, baths INT, cars INT, first_seen TEXT, last_seen TEXT, source_first TEXT);
    CREATE TABLE IF NOT EXISTS observations(listing_id TEXT, seen_at TEXT, source TEXT, price_text TEXT,
      price_low INT, price_high INT, banner TEXT, auction TEXT, PRIMARY KEY(listing_id, seen_at, source));
    CREATE TABLE IF NOT EXISTS runs(run_at TEXT PRIMARY KEY, status TEXT, pages INT, cards INT, note TEXT);
    ''')
    return con

def record(con, cards, run_at, source='twice_weekly_search'):
    for c in cards:
        lo, hi = prices.parse(c['price_text'])
        c['price_low'], c['price_high'] = lo, hi
        con.execute('''INSERT INTO listings VALUES(?,?,?,?,?,?,?,?,?,?,?)
          ON CONFLICT(listing_id) DO UPDATE SET url=excluded.url,address=excluded.address,suburb=excluded.suburb,
          property_type=excluded.property_type,beds=excluded.beds,baths=excluded.baths,cars=excluded.cars,last_seen=excluded.last_seen''',
                    (c['listing_id'], c['url'], c['address'], c['suburb'], c['property_type'], c['beds'], c['baths'],
                     c['cars'], run_at, run_at, source))
        con.execute('INSERT OR REPLACE INTO observations VALUES(?,?,?,?,?,?,?,?)',
                    (c['listing_id'], run_at, source, c['price_text'], lo, hi, c['banner'], c['auction']))
    con.commit()

class TimeCap(Exception):
    pass

def _on_term(signum, frame):
    raise TimeCap()

def page_audit(total,page,got,html):
    expected = max(0,min(25,total-(page-1)*25))
    ids = {str(x['listing_id']) for x in got}
    # An explicitly marked development card can take a slot. Never guess from the street.
    projects = len(re.findall(r'<article\b[^>]*data-testid="(?:ProjectCard|ResidentialProjectCard|DevelopmentCard)"',html,re.I))
    delta = max(0,expected-len(ids))
    return dict(expected=expected,projects=projects,unique=len(ids),
                missing=max(0,delta-projects),duplicates=len(got)-len(ids))

def run(max_pages=MAX_PAGES, batch_size=None, only_batch=None, mode=None, regions=None):
    """mode 'regions': one search per REA region (owner's choice, 12 Dec 2026, as on 24 Nov), then keep only
    homes in the 90-minute suburbs. mode 'suburbs': the 556 suburbs in batches of batch_size."""
    signal.signal(signal.SIGTERM, _on_term)
    area = load(DATA / 'search_area.json')
    if not area:
        raise SystemExit('search_area.json missing: run twice_weekly/area.py first')
    from search_criteria import discovery_radius
    required_radius=discovery_radius(SEARCH['max_commute_minutes'])
    if area.get('radius_km',80)<required_radius or area.get('coverage_status','COMPLETE_CANDIDATE_CHECK')!='COMPLETE_CANDIDATE_CHECK':
        raise SystemExit('Discovery area not ready for configured radius; run area stage first')
    subs = sorted([s for s in area['suburbs'] if s.get('pt_minutes') is not None and s['pt_minutes']<=SEARCH['max_commute_minutes'] and s.get('distance_raw',s.get('straight_km',0))<=required_radius], key=lambda s: s['pt_minutes'])
    mode = mode or SEARCH.get('mode', 'suburbs')
    batch_size = batch_size or SEARCH.get('batch_size', 40)
    regions = regions if regions is not None else SEARCH.get('regions', [])
    if mode == 'regions' and regions:
        batches = [[r] for r in regions]
    else:
        mode = 'suburbs'
        batches = [subs[i:i + batch_size] for i in range(0, len(subs), batch_size)]
    run_at = stamp()
    SNAP.mkdir(parents=True, exist_ok=True)
    raw = gzip.open(SNAP / f"search_{now():%Y%m%d_%H%M}_pages.txt.gz", 'wt')
    front = brave_page.front_app()
    tab, pages, cards, status, note, log = 0, 0, {}, 'OK', '', []
    prog = PROGRESS.open('a')
    t_start, load_s, pause_s, quick_retries = time.time(), 0.0, 0.0, 0
    def progress(msg):
        line = f"{now():%H:%M:%S} {msg}"
        print(line, flush=True)
        prog.write(line + '\n'); prog.flush()
    def pause():
        nonlocal pause_s
        d = random.uniform(*PAGE_PAUSE); time.sleep(d); pause_s += d
    def partial():
        save(DATA / 'search_partial.json', {'run_at': run_at, 'pages': pages, 'batches_done': bi_done,
                                            'batches': len(batches), 'count': len(cards), 'cards': list(cards.values())})
    bi_done = 0
    progress(f'SEARCH start mode {mode}: ' + (', '.join(regions) if mode == 'regions' else f'{len(subs)} suburbs in {len(batches)} batches of {batch_size}'))
    try:
        for bi, batch in enumerate(batches):
            if only_batch is not None and bi != only_batch:
                continue
            page, total = 1, None
            while True:
                if pages >= max_pages:
                    status, note = 'PAGE_CAP', f'stopped at {max_pages} pages'
                    raise StopIteration
                url = search_url(batch, page)
                t0 = time.time()
                tab, text, html = brave_page.read(url, tab, quick=True)
                t_q = total_of(text)
                want = min(25, t_q - (page - 1) * 25) if t_q else None
                if len(text) < 300 or not want or len(parse_cards(html)) < want:
                    # short or unreadable quick copy: read the same page again with the full wait
                    quick_retries += 1
                    time.sleep(2)
                    tab, text, html = brave_page.read(url, tab)
                load_s += time.time() - t0
                pages += 1
                raw.write(f'\n===== {url}\n{text}\n'); raw.flush()
                low = text.lower()
                if any(w in low for w in BLOCK_WORDS) and 'for sale' not in low:
                    status, note = 'BLOCKED', f'REA showed a block or check page at batch {bi} page {page}; run stopped'
                    raise StopIteration
                t = total_of(text)
                if t is None:
                    status, note = 'UNREADABLE', f'no result count at batch {bi} page {page}; run stopped'
                    raise StopIteration
                total = t
                got = parse_cards(html)
                audit = page_audit(t,page,got,html)
                log.append({'batch':bi,'page':page,'total':total,'cards':len(got),**audit})
                for c in got:
                    c['batch'], c['page'] = bi, page
                    cards.setdefault(c['listing_id'], c)
                if audit['missing'] or audit['duplicates']:
                    status,note='INCOMPLETE',f'Page mismatch after retry at batch {bi} page {page}: {audit}'
                    partial()
                    raise StopIteration
                progress(f'SEARCH batch {bi + 1}/{len(batches)} page {page}/{max(1, math.ceil(total / 25))} '
                         f'homes {total} cards {len(got)} | pages read {pages} unique {len(cards)} | '
                         f'load {time.time() - t0:.1f}s elapsed {time.time() - t_start:.0f}s')
                if page >= math.ceil(total / 25):
                    break
                page += 1
                pause()
            bi_done = bi + 1
            partial()
            if bi + 1 < len(batches):
                pause()
    except StopIteration:
        pass
    except TimeCap:
        status, note = 'TIME_CAP', f'stopped by the runner time cap after {pages} pages; results so far are kept'
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        raw.close()
        brave_page.close(tab, front)
        el = time.time() - t_start
        progress(f'SEARCH timing pages {pages} total {el:.0f}s, page loads {load_s:.0f}s, pauses {pause_s:.0f}s, '
                 f'{(el / pages if pages else 0):.1f}s per page, full-wait re-reads {quick_retries}')
        prog.close()
    if status=='OK' and (only_batch is not None or not cards or bi_done!=len(batches)):
        status,note='INCOMPLETE','Diagnostic batch, empty or partial capture'
    found_all = len(cards)
    dropped = []
    if mode == 'regions':
        inside = {norm(x['suburb']) for x in subs}
        for k in list(cards):
            if norm(cards[k]['suburb']) not in inside:
                dropped.append(cards.pop(k))
        print(f'SEARCH regions returned {found_all} homes; {len(cards)} are in the 90-minute suburbs, {len(dropped)} outside dropped')
    con = db()
    record(con, list(cards.values()), run_at)
    con.execute('INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)', (run_at, status, pages, len(cards), note))
    con.commit()
    el = time.time() - t_start
    doc = {'run_at': run_at, 'status': status, 'note': note, 'pages': pages, 'batches': len(batches),
           'timing': {'seconds': round(el), 'page_load_seconds': round(load_s), 'pause_seconds': round(pause_s),
                      'seconds_per_page': round(el / pages, 1) if pages else None, 'full_wait_rereads': quick_retries},
           'suburbs_searched': len(subs), 'filters': SEARCH, 'page_log': log, 'mode': mode,
           'regions': regions if mode == 'regions' else None, 'found_before_area_filter': found_all,
           'outside_area_dropped': len(dropped),
           'outside_area_suburbs': sorted({d['suburb'] for d in dropped}),
           'count': len(cards), 'cards': list(cards.values())}
    out = SNAP / f"search_{now():%Y%m%d_%H%M}.json"
    save(out, doc)
    con.close()
    if status=='OK' and cards:
        save(DATA / 'search_latest.json', doc)
        import property_monitor
        property_monitor.sync(search_only=True)
    else:
        save(DATA / 'search_incomplete.json', doc)
    print('SEARCH_DONE', status, 'pages', pages, 'unique listings', len(cards), out.name, note)
    return doc

def probe(names):
    """Read page 1 of each REA region once and report its result count and how many of those first 25
    cards fall inside the 90-minute suburbs. Used to choose the regions; saves nothing but probe JSON."""
    area = load(DATA / 'search_area.json')
    inside = {norm(x['suburb']) for x in area['suburbs'] if x['within_90']}
    front, tab, out = brave_page.front_app(), 0, []
    try:
        for i, n in enumerate(names):
            tab, text, html = brave_page.read(search_url([n], 1), tab)
            low = text.lower()
            if any(w in low for w in BLOCK_WORDS) and 'for sale' not in low:
                out.append({'region': n, 'status': 'BLOCKED'}); break
            got = parse_cards(html)
            heading = re.search(r'for sale in ([^\n]+)', text)
            row = {'region': n, 'total': total_of(text), 'heading': heading.group(1).strip() if heading else None,
                   'first_page_cards': len(got), 'first_page_inside': sum(norm(c['suburb']) in inside for c in got),
                   'sample_suburbs': sorted({c['suburb'] for c in got})[:12]}
            out.append(row)
            print('PROBE', json.dumps(row), flush=True)
            if i + 1 < len(names):
                time.sleep(random.uniform(*PAGE_PAUSE))
    finally:
        brave_page.close(tab, front)
    save(DATA / 'region_probe.json', {'run_at': stamp(), 'rows': out})
    return out

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--max-pages', type=int, default=MAX_PAGES)
    ap.add_argument('--batch-size', type=int)
    ap.add_argument('--only-batch', type=int)
    ap.add_argument('--mode', choices=['regions', 'suburbs'])
    ap.add_argument('--regions', help='semicolon-separated REA region names (overrides common.SEARCH)')
    ap.add_argument('--probe', action='store_true', help='page 1 of each --regions entry only')
    a = ap.parse_args()
    regs = [r.strip() for r in a.regions.split(';') if r.strip()] if a.regions else None
    if a.probe:
        probe(regs or SEARCH.get('regions', []))
        sys.exit(0)
    d = run(a.max_pages, a.batch_size, a.only_batch, a.mode, regs)
    sys.exit(0 if d['status']=='OK' else 2)
