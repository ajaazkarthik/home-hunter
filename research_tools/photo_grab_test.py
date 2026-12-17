"""TEST ONLY (owner, 17 Dec 2026: "Can you try for 3 listings, tell me how hard it is").
Not wired into the daily search, the site or any schedule.

Grabs one REA listing's gallery photos in his signed-in Brave (Personal profile), the same way as the
one-home trial of 17 Dec (22 Duff Glade):
  1. twice_weekly.brave_page.read() opens the listing once (one REA page load, normal copy).
  2. System Events finds the "Preview property image 2 of N" button, focuses it and presses Return,
     which opens the "Tour the property" grid (an accessibility press does nothing there).
  3. One normal Cmd+A / Cmd+C of the open grid lists the gallery image addresses (count check only).
  4. Brave's own Save Page As (Webpage, Complete) saves the images the grid has loaded.
  5. Escape closes the grid; brave_page.close() closes the working tab and brings back the app in front.
No Playwright, CDP, headless, DOM scripting, cookies, hidden APIs or downloads outside Brave. The saved
HTML/JS of the signed-in page is deleted after the photos are copied out.

Usage: /opt/homebrew/bin/python3 research_tools/photo_grab_test.py <listing_url> <slug>
Writes data/photo_test_20261217/<slug>/photos/*.jpg and run.json.
"""
import json, os, re, shutil, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from twice_weekly import brave_page  # noqa: E402

BASE = os.path.join(ROOT, 'data', 'photo_test_20261217')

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

KEY = 'on run argv\n tell application "System Events" to tell process "Brave Browser" to key code ((item 1 of argv) as integer)\nend run'

CLOSE_TEXT_ID = r'''
on run argv
 set wantId to (item 1 of argv) as text
 tell application id "com.brave.Browser"
  repeat with w in windows
   repeat with t in tabs of w
    if ((id of t) as text) is wantId then
     if (URL of t) starts with "https://www.realestate.com.au/" then
      close t
      return "closed"
     end if
     return "not REA, left open"
    end if
   end repeat
  end repeat
 end tell
 return "absent"
end run
'''

COPY_GRID = r'''
use AppleScript version "2.4"
use framework "AppKit"
use scripting additions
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
 set htm to ""
 try
  set pb to current application's NSPasteboard's generalPasteboard()
  set h to pb's stringForType:"public.html"
  if h is not missing value then set htm to h as text
 end try
 if saved is not missing value then
  try
   set the clipboard to saved
  end try
 end if
 return txt & linefeed & "<<<HTML_COPY>>>" & linefeed & htm
end run
'''

SAVE_AS = r'''
on run argv
 set folderPath to item 1 of argv
 set fileName to item 2 of argv
 with timeout of 60 seconds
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
  if exists sheet 1 of front window then error "SAVE_SHEET_STILL_OPEN"
 end tell
 return "saved"
 end timeout
end run
'''

ESC = 'tell application "System Events" to tell process "Brave Browser" to key code 53'


def osa(script, *args, timeout=120):
    r = subprocess.run(['/usr/bin/osascript', '-', *args], input=script, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError((r.stderr or '').strip()[-300:])
    return r.stdout.rstrip('\n')


def stray_headless():
    out = subprocess.run(['/bin/ps', '-axo', 'pid,command'], capture_output=True, text=True).stdout
    return [l.strip() for l in out.splitlines() if 'Brave' in l and ('--headless' in l or 'user-data-dir=/tmp' in l)]


def size(path):
    r = subprocess.run(['/usr/bin/sips', '-g', 'pixelWidth', '-g', 'pixelHeight', path], capture_output=True, text=True)
    w = re.search(r'pixelWidth: (\d+)', r.stdout); h = re.search(r'pixelHeight: (\d+)', r.stdout)
    return (int(w.group(1)), int(h.group(1))) if w and h else (0, 0)


def main(url, slug):
    log = {'url': url, 'slug': slug, 'started': time.strftime('%Y-%m-%d %H:%M:%S'), 'steps': [], 'brave_actions': 0,
           'problems': []}
    home = os.path.join(BASE, slug)
    photos = os.path.join(home, 'photos')
    os.makedirs(photos, exist_ok=True)
    t0 = time.time()

    def step(name, fn, actions=1):
        s = time.time()
        try:
            out = fn()
            log['steps'].append({'step': name, 'secs': round(time.time() - s, 1), 'ok': True})
            log['brave_actions'] += actions
            print(f'[{time.strftime("%H:%M:%S")}] {name}: ok in {time.time() - s:.1f}s', flush=True)
            return out
        except Exception as e:
            log['steps'].append({'step': name, 'secs': round(time.time() - s, 1), 'ok': False, 'error': str(e)[-300:]})
            print(f'[{time.strftime("%H:%M:%S")}] {name}: FAILED {e}', flush=True)
            raise

    stray = stray_headless()
    if stray:
        log['problems'].append('stray headless Brave found; stopped before any read')
        raise SystemExit('STRAY_HEADLESS_BRAVE ' + stray[0][:160])
    front = brave_page.front_app()
    tid = 0
    save_name = 'page_' + slug
    try:
        tid, text, html = step('open listing (brave_page.read)', lambda: brave_page.read(url))
        low = (text or '').lower()
        if 'sign in' in low[:400] and 'realestate' not in low[:400]:
            raise RuntimeError('REA_SIGN_IN_PAGE')
        for bad in ('verify you are human', 'access denied', 'captcha', 'unusual activity'):
            if bad in low:
                raise RuntimeError('REA_CHECK_PAGE: ' + bad)
        def copy_urls():
            g = osa(COPY_GRID, timeout=60)
            log['brave_actions'] += 1
            urls = []
            for u in re.findall(r'https://i\d\.au\.reastatic\.net/[^"\s\'<>)]+', g):
                u = u.replace('&amp;', '&')
                if u not in urls:
                    urls.append(u)
            big = [u for u in urls if re.search(r'/\d{3,4}x\d{3,4}', u) and 'logo' not in u.lower()]
            return g, big

        names = step('list page buttons (accessibility)', lambda: osa(BUTTONS, 'list', timeout=100), actions=0).splitlines()
        log['buttons_seen'] = [n for n in names if re.search(r'(?i)photo|image|tour|gallery|floor', n)][:40]
        listed = None
        for n in names:
            m = re.search(r'(?i)preview property image \d+ of (\d+)', n)
            if m:
                listed = int(m.group(1)); break
        log['listed_photos'] = listed
        # 17 Dec test: on listings with an iGuide tour, "image 2" opens the grid; on 2/149 Toongabbie Rd (no tour)
        # it opened the single-photo viewer twice. The gallery's own button ("Preview property images, <address>")
        # was not tried there yet, so it goes first, then image 2, then the viewer fallback.
        cands = [n for n in names if re.match(r'(?i)preview property images,', n)]
        cands += [n for n in names if re.search(r'(?i)tour the property|all photos|view photos|^\d+ photos?$|gallery', n)]
        cands += [n for n in names if re.match(r'(?i)preview property image 2 of', n)]
        seen_c, route, big, grid = set(), None, [], ''
        for c in cands:
            if c in seen_c:
                continue
            seen_c.add(c)
            step(f'press "{c}" (focus + Return)', lambda: osa(BUTTONS, 'press', c, timeout=100))
            time.sleep(3)
            grid, big = copy_urls()
            gtext = grid.split('<<<HTML_COPY>>>')[0].lower()
            if 'tour the property' in gtext:   # the grid's own heading; a URL count is not proof (viewer pages list ~24)
                # let the grid finish loading: copy until the list stops growing (copies load no pages)
                for _ in range(3):
                    time.sleep(2.5)
                    g2, b2 = copy_urls()
                    if len(b2) <= len(big):
                        break
                    grid, big = g2, b2
                route = 'grid via "' + c + '"'
                break
            log['problems'].append(f'"{c}" did not open the photo grid (opened a single-photo viewer or nothing); Escape')
            osa(KEY, '53', timeout=20); log['brave_actions'] += 1
            time.sleep(1.5)
        if route is None:
            # fallback: the single-photo viewer, stepped with the right arrow so each photo loads
            first = next((n for n in names if re.match(r'(?i)preview property image 1 of', n)), None) or \
                next((n for n in names if re.match(r'(?i)preview property image 2 of', n)), None)
            if not first:
                raise RuntimeError('NO_GALLERY_BUTTON')
            step(f'press "{first}" (viewer)', lambda: osa(BUTTONS, 'press', first, timeout=100))
            time.sleep(2.5)
            for i in range((listed or 12) + 1):
                osa(KEY, '124', timeout=20); log['brave_actions'] += 1
                time.sleep(1.3)
            grid, big = copy_urls()
            route = 'single-photo viewer stepped with the right arrow'
            log['problems'].append('fell back to the single-photo viewer')
        log['route'] = route
        log['grid_text_has_tour'] = 'tour the property' in grid.split('<<<HTML_COPY>>>')[0].lower()
        log['grid_image_urls'] = len(big)
        open(os.path.join(home, 'grid_copy_debug.txt'), 'w').write(grid[:200000])
        step('Save Page As', lambda: osa(SAVE_AS, home, save_name, timeout=80))
        # wait for Brave to finish writing
        saved_html = os.path.join(home, save_name + '.html')
        files_dir = os.path.join(home, save_name + '_files')
        deadline = time.time() + 60
        last = -1
        while time.time() < deadline:
            time.sleep(2)
            if os.path.exists(saved_html) and os.path.isdir(files_dir):
                n = sum(os.path.getsize(os.path.join(files_dir, f)) for f in os.listdir(files_dir))
                if n == last:
                    break
                last = n
        if not os.path.exists(saved_html):
            raise RuntimeError('SAVED_PAGE_NOT_FOUND')
        try:
            osa(ESC, timeout=20); log['brave_actions'] += 1
        except Exception as e:
            log['problems'].append('Escape after save failed: ' + str(e)[-100:])
    finally:
        if tid:
            # brave_page.close() compares Brave's text tab ids to an integer and never closes (17 Dec);
            # close our own working tab by id as text here, only if it is still an REA page
            r = subprocess.run(['/usr/bin/osascript', '-', str(tid)], input=CLOSE_TEXT_ID, capture_output=True, text=True, timeout=30)
            log['close_result'] = r.stdout.strip() or r.stderr.strip()[-120:]
            brave_page.close(0, front)   # only brings back the app that was in front
            log['brave_actions'] += 1

    # copy photos out, in page order
    page = open(saved_html, encoding='utf-8', errors='replace').read()
    # every saved image of photo size, in the order the saved page first mentions it
    kept = []
    for s in os.listdir(files_dir):
        if not s.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')):
            continue
        f = os.path.join(files_dir, s)
        w, h = size(f)
        if w >= 500 and h >= 300:
            pos = page.find(s.replace(' ', '%20'))
            if pos < 0:
                pos = page.find(s)
            kept.append((pos if pos >= 0 else 10**9, f, w, h))
    kept = [(f, w, h) for _, f, w, h in sorted(kept)]
    # the grid serves every gallery photo (and the floorplan) at 768x512; other sizes are the page hero,
    # the agency banner and ads. The single-photo viewer serves large ones instead.
    grid_size = [k for k in kept if (k[1], k[2]) == (768, 512)]
    viewer_size = [k for k in kept if k[1] >= 1600]
    kept = grid_size or viewer_size or kept
    for i, (f, w, h) in enumerate(kept, 1):
        dest = os.path.join(photos, f'photo_{i:02d}.jpg')
        subprocess.run(['/usr/bin/sips', '-s', 'format', 'jpeg', f, '--out', dest], capture_output=True)
    log['saved_photos'] = len(kept)
    log['sizes'] = sorted({f'{w}x{h}' for _, w, h in kept})
    log['saved_files_all'] = sorted(f'{s} {size(os.path.join(files_dir, s))}' for s in os.listdir(files_dir)
                                    if s.lower().endswith(('.jpg', '.jpeg', '.png', '.webp')))
    if log.get('listed_photos') and len(kept) < log['listed_photos']:
        log['problems'].append(f'only {len(kept)} of {log["listed_photos"]} photos in the saved page')
    # remove the saved signed-in page (HTML, scripts), keep only the photos
    for p in (saved_html, files_dir):
        if os.path.realpath(p).startswith(os.path.realpath(home) + os.sep):
            if os.path.isdir(p):
                shutil.rmtree(p)
            elif os.path.exists(p):
                os.remove(p)
    log['total_secs'] = round(time.time() - t0, 1)
    json.dump(log, open(os.path.join(home, 'run.json'), 'w'), indent=1)
    print(json.dumps({k: log.get(k) for k in ('listed_photos', 'grid_image_urls', 'grid_text_has_tour', 'saved_photos',
                                              'sizes', 'saved_files_all', 'brave_actions', 'total_secs', 'problems')}),
          flush=True)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
