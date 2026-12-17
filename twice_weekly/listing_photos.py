"""Listing photos for the short list (owner 17 Dec 2026: "Add it with the fix", after the 1- and 3-home tests).

Optional step of the daily search (twice_weekly_search.py 'photos', after 'sold'). Never fails the run: every
problem is logged and the step exits 0.
Short list = his My homes first, then the AI's top picks, up to 20 (local_buyer_site/photo_shortlist.py).
Each short-list home's REA page is opened once per listing (a relist with a new listing address is opened again);
homes that already have photos for their current listing are never opened again. Nothing else is read.

Route, all in his signed-in Brave Personal profile (same as the tests; no Playwright, CDP, headless, DOM
scripting, cookies, hidden APIs or downloads outside Brave):
  1. twice_weekly.brave_page.read() opens the listing in one reused working tab (normal copy).
  2. System Events finds "Preview property image 2 of N", focuses it and presses Return. On listings with a 3D tour
     that opens the "Tour the property" grid with every photo; on others it opens the single-photo viewer,
     which holds about 3 photos (owner: 1 to 3 photos is fine). No further buttons are pressed.
  3. Brave's own Save Page As saves the images the page has loaded; photos are copied out and the saved
     signed-in page (HTML, scripts) is deleted.
  4. Escape, then the next home. The working tab is closed at the end (brave_page.close, fixed 17 Dec).
Then local_buyer_site/photo_check.py is started in the background for the AI photo check (advice only).

Store: data/listing_photos/homes/<slug>/photos/photo_NN.jpg + grab.json; data/listing_photos/index.json;
each run's log in data/listing_photos/runs.jsonl.
python3 twice_weekly/listing_photos.py [--max N] [--only KEY] [--no-check]"""
import argparse, fcntl, json, os, random, re, shutil, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from twice_weekly import brave_page  # noqa: E402

PY = '/opt/homebrew/bin/python3'
STORE = ROOT / 'data' / 'listing_photos'
HOMES = STORE / 'homes'
INDEX = STORE / 'index.json'
RUNS = STORE / 'runs.jsonl'
SITE = ROOT / 'local_buyer_site'
GUI = Path.home() / 'Library/Application Support/AgentOps/gui-automation.lock'
LOCK = STORE / '.photos.lock'
MAX_HOMES = 20
BLOCK_WORDS = ('verify you are human', 'access denied', 'captcha', 'unusual activity', 'are you a robot')

BUTTONS = r'''
on run argv
 set mode to item 1 of argv
 set want to ""
 if (count of argv) > 1 then set want to item 2 of argv
 with timeout of 90 seconds
 tell application id "com.brave.Browser" to activate
 delay 0.6
 tell application "System Events" to tell process "Brave Browser"
  set frontmost to true
  set out to {}
  set els to entire contents of front window
  repeat with e in els
   try
    if role of e is "AXButton" then
     set d to ""
     try
      set d to description of e
     end try
     if d is missing value then set d to ""
     if mode is "list" then
      if d is not "" then set end of out to d
     else if d is want then
      set value of attribute "AXFocused" of e to true
      delay 0.4
      key code 36
      return "pressed"
     end if
    end if
   end try
  end repeat
  if mode is "press" then error "BUTTON_NOT_FOUND " & want
 end tell
 set AppleScript's text item delimiters to linefeed
 return out as text
 end timeout
end run
'''

COPY_TEXT = r'''
on run argv
 set saved to missing value
 try
  set saved to the clipboard
 end try
 tell application id "com.brave.Browser"
  if (URL of active tab of front window) does not start with "https://www.realestate.com.au/" then error "REA_ORIGIN_CHANGED"
 end tell
 set the clipboard to ""
 tell application "System Events" to tell process "Brave Browser"
  keystroke "a" using command down
  delay 0.4
  keystroke "c" using command down
 end tell
 delay 1.2
 set txt to ""
 try
  set txt to (the clipboard as «class utf8»)
 end try
 if saved is not missing value then
  try
   set the clipboard to saved
  end try
 end if
 return txt
end run
'''

SAVE_AS = r'''
on run argv
 set folderPath to item 1 of argv
 set fileName to item 2 of argv
 with timeout of 60 seconds
 tell application id "com.brave.Browser"
  if (URL of active tab of front window) does not start with "https://www.realestate.com.au/" then error "REA_ORIGIN_CHANGED"
 end tell
 tell application "System Events" to tell process "Brave Browser"
  set frontmost to true
  keystroke "s" using command down
  set ok to false
  repeat 40 times
   delay 0.25
   if exists sheet 1 of front window then
    set ok to true
    exit repeat
   end if
  end repeat
  if not ok then error "SAVE_SHEET_NOT_SHOWN"
  delay 0.5
  keystroke "a" using command down
  keystroke fileName
  delay 0.3
  keystroke "g" using {command down, shift down}
  delay 1.0
  keystroke folderPath
  delay 0.6
  key code 36
  delay 1.2
  key code 36
  delay 1.0
  if exists sheet 1 of front window then
   key code 53
   delay 0.5
   if exists sheet 1 of front window then key code 53
   error "SAVE_SHEET_STILL_OPEN"
  end if
 end tell
 return "saved"
 end timeout
end run
'''

ESC = 'tell application "System Events" to tell process "Brave Browser" to key code 53'


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%S%z')


def osa(script, *args, timeout=120):
    r = subprocess.run(['/usr/bin/osascript', '-', *args], input=script, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError((r.stderr or '').strip()[-300:])
    return r.stdout.rstrip('\n')


def slug(key):
    return re.sub(r'[^a-z0-9]+', '_', key.lower()).strip('_')[:80]


def listing_id(url):
    m = re.search(r'-(\d{6,})(?:$|[/?#])', url)
    return m.group(1) if m else url


def stray_headless():
    out = subprocess.run(['/bin/ps', '-axo', 'pid,command'], capture_output=True, text=True).stdout
    return [l.strip() for l in out.splitlines() if 'Brave' in l and ('--headless' in l or 'user-data-dir=/tmp' in l)]


def size(path):
    r = subprocess.run(['/usr/bin/sips', '-g', 'pixelWidth', '-g', 'pixelHeight', str(path)], capture_output=True, text=True)
    w = re.search(r'pixelWidth: (\d+)', r.stdout); h = re.search(r'pixelHeight: (\d+)', r.stdout)
    return (int(w.group(1)), int(h.group(1))) if w and h else (0, 0)


def load_index():
    try:
        return json.loads(INDEX.read_text())
    except (OSError, ValueError):
        return {}


def save_index(ix):
    tmp = INDEX.with_suffix('.tmp')
    tmp.write_text(json.dumps(ix, indent=1, ensure_ascii=False))
    os.replace(tmp, INDEX)


def shortlist():
    r = subprocess.run([PY, 'photo_shortlist.py'], cwd=SITE, capture_output=True, text=True, timeout=300)
    if r.returncode:
        raise RuntimeError('SHORTLIST_FAILED ' + (r.stderr or '')[-200:])
    return json.loads(r.stdout)


def gui_lock(wait=600):
    """The shared GUI lock (other Mac jobs drive the screen too). Waits up to `wait` s, then gives up."""
    f = GUI.open('a')
    t = time.time()
    while True:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return f
        except BlockingIOError:
            if time.time() - t > wait:
                f.close()
                return None
            time.sleep(5)


def header_status(text):
    head = text.split('Property highlights', 1)[0]
    for line in [x.strip() for x in head.splitlines() if x.strip()][:35]:
        if re.fullmatch(r'(?i)(?:sold(?: on .+)?|sold prior to auction|withdrawn|no longer available|leased(?: on .+)?)', line):
            return line
    return None


def grab_open(home, name):
    """The listing is open in the front tab. Open the photo grid (or viewer), save the page, copy the photos out.
    Returns a dict with listed, saved, route, sizes, problems."""
    g = {'problems': []}
    names = osa(BUTTONS, 'list', timeout=100).splitlines()
    listed = None
    for n in names:
        m = re.search(r'(?i)preview property image \d+ of (\d+)', n)
        if m:
            listed = int(m.group(1)); break
    g['listed'] = listed
    btn = next((n for n in names if re.match(r'(?i)preview property image 2 of', n)), None) or \
        next((n for n in names if re.match(r'(?i)preview property image 1 of', n)), None)
    if not btn:
        g['route'] = 'no gallery button on the page'
        g['saved'] = 0
        return g
    osa(BUTTONS, 'press', btn, timeout=100)
    time.sleep(3)
    txt = osa(COPY_TEXT, timeout=60).lower()
    if 'tour the property' in txt:
        g['route'] = 'photo grid'
        time.sleep(4)            # let the grid's photos finish loading before the save
    else:
        g['route'] = 'single-photo viewer (no 3D tour on this listing; it holds about 3 photos)'
        time.sleep(1.5)
    home.mkdir(parents=True, exist_ok=True)
    osa(SAVE_AS, str(home), name, timeout=80)
    saved_html, files_dir = home / (name + '.html'), home / (name + '_files')
    deadline, last = time.time() + 60, -1
    while time.time() < deadline:
        time.sleep(2)
        if saved_html.exists() and files_dir.is_dir():
            n = sum(f.stat().st_size for f in files_dir.iterdir())
            if n == last:
                break
            last = n
    try:
        osa(ESC, timeout=20)
    except Exception as e:
        g['problems'].append('Escape after save failed: ' + str(e)[-100:])
    if not saved_html.exists():
        raise RuntimeError('SAVED_PAGE_NOT_FOUND')
    try:
        page = saved_html.read_text(encoding='utf-8', errors='replace')
        kept = []
        for f in (files_dir.iterdir() if files_dir.is_dir() else []):
            if f.suffix.lower() not in ('.jpg', '.jpeg', '.png', '.webp'):
                continue
            w, h = size(f)
            if w >= 500 and h >= 300:
                pos = page.find(f.name.replace(' ', '%20'))
                if pos < 0:
                    pos = page.find(f.name)
                kept.append((pos if pos >= 0 else 10**9, f, w, h))
        kept = [(f, w, h) for _, f, w, h in sorted(kept, key=lambda k: k[0])]
        # grid photos (and the floor plan) are 768x512; the viewer serves large ones; other sizes are the hero, banner, ads
        grid = [k for k in kept if (k[1], k[2]) == (768, 512)]
        viewer = [k for k in kept if k[1] >= 1600]
        kept = grid or viewer
        photos = home / 'photos'
        if photos.exists():
            shutil.rmtree(photos)
        photos.mkdir()
        for i, (f, w, h) in enumerate(kept, 1):
            subprocess.run(['/usr/bin/sips', '-s', 'format', 'jpeg', str(f), '--out', str(photos / f'photo_{i:02d}.jpg')], capture_output=True)
        g['saved'] = len(list(photos.glob('photo_*.jpg')))
        g['sizes'] = sorted({f'{w}x{h}' for _, w, h in kept})
    finally:
        # the saved signed-in page (HTML, scripts) never stays on disk
        for p in (saved_html, files_dir):
            if p.resolve().parent == home.resolve():
                shutil.rmtree(p) if p.is_dir() else (p.unlink() if p.exists() else None)
    return g


def import_tests(ix):
    """The 4 homes from the 17 Dec tests already have photos for their current listing; reuse them, no page load."""
    base = ROOT / 'data' / 'photo_test_20261217'
    tests = {'152390148': base / 'photos', '152865360': base / 'schofields_14_silas' / 'photos',
             '153179660': base / 'standrews_4_thurso' / 'photos', '152555436': base / 'toongabbie_2_149' / 'photos'}
    listed = {'152390148': 12, '152865360': 12, '153179660': 10, '152555436': 11}
    added = []
    for x in shortlist_cache:
        lid = listing_id(x['url'])
        if lid not in tests or (ix.get(x['key']) or {}).get('listing_id') == lid:
            continue
        src = sorted(tests[lid].glob('photo_*.jpg'))
        if not src:
            continue
        home = HOMES / slug(x['key']); dest = home / 'photos'
        dest.mkdir(parents=True, exist_ok=True)
        for f in src:
            shutil.copy2(f, dest / f.name)
        n = len(src)
        if (tests[lid] / 'floorplan.jpg').exists():
            shutil.copy2(tests[lid] / 'floorplan.jpg', dest / f'photo_{n + 1:02d}.jpg'); n += 1
        rec = dict(key=x['key'], address=x['address'], url=x['url'], listing_id=lid, captured_at='2026-12-17 (test run)',
                   listed=listed[lid], saved=n, route='photo grid' if lid != '152555436' else 'single-photo viewer (no 3D tour on this listing; it holds about 3 photos)',
                   source='17 Dec photo test (data/photo_test_20261217)', status='SAVED')
        (home / 'grab.json').write_text(json.dumps(rec, indent=1))
        ix[x['key']] = dict(rec, dir=str(home.relative_to(ROOT)))
        added.append(x['address'])
    return added


shortlist_cache = []


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--max', type=int, default=MAX_HOMES)
    ap.add_argument('--only', default='')
    ap.add_argument('--no-check', action='store_true')
    a = ap.parse_args()
    # at the daily search's time cap the step gets SIGTERM: leave through the finally block so the tab is closed
    import signal
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(SystemExit(0)))
    STORE.mkdir(parents=True, exist_ok=True); HOMES.mkdir(exist_ok=True)
    run = dict(started=now(), results=[], status='RUNNING')
    lk = LOCK.open('a')
    try:
        fcntl.flock(lk, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print('Photo step already running'); return 0
    tab, front, gl = 0, '', None
    try:
        global shortlist_cache
        shortlist_cache = shortlist()
        ix = load_index()
        run['imported_from_tests'] = import_tests(ix)
        save_index(ix)
        todo = [x for x in shortlist_cache if (ix.get(x['key']) or {}).get('listing_id') != listing_id(x['url'])
                and (ix.get(x['key']) or {}).get('tried_listing_id') != listing_id(x['url'])]
        if a.only:
            todo = [x for x in todo if x['key'] == a.only]
        todo = todo[:a.max]
        run['short_list'] = len(shortlist_cache); run['to_open'] = len(todo)
        print('SHORT LIST', len(shortlist_cache), 'homes; to open now', len(todo), flush=True)
        if todo:
            stray = stray_headless()
            if stray:
                raise RuntimeError('STRAY_HEADLESS_BRAVE ' + stray[0][:150])
            front = brave_page.front_app()
        fails = 0
        for i, x in enumerate(todo, 1):
            lid = listing_id(x['url']); home = HOMES / slug(x['key']); t0 = time.time()
            res = dict(key=x['key'], address=x['address'], url=x['url'], listing_id=lid, why=x['why'], captured_at=now())
            print('OPEN', i, '/', len(todo), x['address'], flush=True)
            gl = gui_lock()
            if gl is None:
                res['status'] = 'SKIPPED_GUI_LOCK_BUSY'; run['results'].append(res); run['status'] = 'STOPPED_GUI_LOCK_BUSY'; break
            try:
                tab, text, _ = brave_page.read(x['url'], tab)
                low = (text or '').lower()
                import listing_detail_cache as LDC
                if any(w in low for w in BLOCK_WORDS):
                    res['status'] = 'ACCESS_CHECK'; run['status'] = 'STOPPED_ACCESS_CHECK'
                elif not LDC.visible_match(text or '', x['address']):
                    res['status'] = 'PAGE_NOT_VERIFIED'; fails += 1
                elif (b := header_status(text or '')):
                    res['status'] = 'SKIPPED_NOT_FOR_SALE'; res['banner'] = b
                else:
                    g = grab_open(home, 'page_' + slug(x['key'])[:40])
                    res.update(g)
                    res['status'] = 'SAVED' if g.get('saved') else 'NO_PHOTOS'
                    fails = 0 if g.get('saved') else fails + 1
            except Exception as e:
                res['status'] = 'ERROR'; res['error'] = str(e)[-300:]; fails += 1
                try:
                    osa(ESC, timeout=20)
                except Exception:
                    pass
            finally:
                fcntl.flock(gl, fcntl.LOCK_UN); gl.close(); gl = None
            res['secs'] = round(time.time() - t0, 1)
            run['results'].append(res)
            print('RESULT', json.dumps({k: res.get(k) for k in ('address', 'status', 'listed', 'saved', 'route', 'secs', 'error')}), flush=True)
            if res['status'] == 'SAVED':
                home.mkdir(parents=True, exist_ok=True)
                (home / 'grab.json').write_text(json.dumps(res, indent=1, ensure_ascii=False))
                ix[x['key']] = dict(res, dir=str(home.relative_to(ROOT)))
            else:
                # tried once for this listing: not opened again on later days unless the listing changes
                ix.setdefault(x['key'], {}).update(tried_listing_id=lid, tried_at=res['captured_at'], tried_status=res['status'],
                                                   address=x['address'], url=x['url'])
            save_index(ix)
            if run['status'] != 'RUNNING':
                break
            if fails >= 3:
                run['status'] = 'STOPPED_3_FAILURES_IN_A_ROW'; break
            if i < len(todo):
                time.sleep(random.uniform(8, 15))
        if run['status'] == 'RUNNING':
            run['status'] = 'DONE'
    except Exception as e:
        run['status'] = 'ERROR'; run['error'] = str(e)[-300:]
        print('ERROR', str(e)[-300:], flush=True)
    finally:
        if gl:
            try:
                fcntl.flock(gl, fcntl.LOCK_UN); gl.close()
            except Exception:
                pass
        if tab:
            run['tab_close'] = brave_page.close(tab, front)
        elif front:
            brave_page.close(0, front)
        run['finished'] = now()
        with RUNS.open('a') as f:
            f.write(json.dumps(run, ensure_ascii=False) + '\n')
        print('RUN_END', run['status'], 'tab close:', run.get('tab_close', 'no tab'), flush=True)
    if not a.no_check:
        try:
            with (STORE / 'photo_check.log').open('a') as log:
                subprocess.Popen([PY, 'photo_check.py', '--pending', '--trigger', 'after the photo step'], cwd=SITE,
                                 stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
            print('AI photo check started in the background', flush=True)
        except Exception as e:
            print('AI photo check not started:', e, flush=True)
    return 0


if __name__ == '__main__':
    try:
        main()
    except Exception as e:      # the daily search must never fail because of photos
        print('PHOTO_STEP_ERROR', e, flush=True)
    sys.exit(0)
