#!/usr/bin/env python3
"""Weekly read of the owner's REA "My Saved Properties" list through native signed-in Brave.

Route (per REA Brave qualification, Brain note 'Mac browser replacement research - 2026-12-07'):
the existing Brave tab already open on realestate.com.au/collections is reloaded once, the visible
page is copied with one normal Cmd+A / Cmd+C, the original clipboard is restored, and the copied text
is parsed into data/rea_saved_collection_snapshot_YYYYMMDD.json (the format housing_sources.py reads).
No Playwright, CDP, headless browser, DOM injection, cookies or hidden APIs. No clicks on listings,
no collection changes, no agent contact. Fails closed: nothing is written unless the copy is a
saved-properties page with at least one card. Added 12 Dec 2026 (Claude Duet).

Usage:  rea_saved_brave_native.py            # live read + snapshot
        rea_saved_brave_native.py --parse FILE  # parse an earlier raw copy (test), print summary
"""
import argparse, datetime, hashlib, json, pathlib, re, subprocess, sys
from zoneinfo import ZoneInfo
ROOT = pathlib.Path(__file__).resolve().parent
DATA = ROOT / 'data'
TZ = ZoneInfo('Australia/Sydney')
COPY = r'''
on run
 with timeout of 120 seconds
  set frontName to ""
  tell application "System Events" to set frontName to name of first application process whose frontmost is true
  set saved to missing value
  try
   set saved to the clipboard
  end try
  tell application id "com.brave.Browser"
   set found to false
   repeat with w in windows
    set i to 0
    set tabURLs to URL of tabs of w
    repeat with u in tabURLs
     set i to i + 1
     if (u as text) starts with "https://www.realestate.com.au/collections/" then
      set active tab index of w to i
      set index of w to 1
      set found to true
      exit repeat
     end if
    end repeat
    if found then exit repeat
   end repeat
   if not found then error "REA_COLLECTION_TAB_MISSING"
   set tb to active tab of front window
   if (URL of tb) does not start with "https://www.realestate.com.au/collections/" then error "REA_TAB_CHANGED"
   set savedTabId to id of tb
   reload tb
   delay 3
   repeat 40 times
    if not (loading of tb) then exit repeat
    delay 0.5
   end repeat
   delay 4
   activate
  end tell
  delay 1
  tell application id "com.brave.Browser"
   if (id of active tab of front window) is not savedTabId then error "REA_TAB_CHANGED"
   if (URL of active tab of front window) does not start with "https://www.realestate.com.au/collections/" then error "REA_ORIGIN_CHANGED"
  end tell
  set the clipboard to ""
  tell application "System Events" to tell process "Brave Browser"
   keystroke "a" using command down
   delay 0.5
   keystroke "c" using command down
  end tell
  delay 1.5
  set txt to ""
  try
   set txt to (the clipboard as «class utf8»)
  end try
  tell application "System Events" to tell process "Brave Browser" to key code 53
  if saved is not missing value then
   try
    set the clipboard to saved
   end try
  end if
  try
   if frontName is not "" and frontName is not "Brave Browser" then tell application frontName to activate
  end try
  return txt
 end timeout
end run
'''
STATUS = re.compile(r'^(sold\b.*|under offer.*|under contract.*|off market.*|price withdrawn.*|contract exchanged.*)$', re.I)
TYPES = {'house','townhouse','villa','unit','apartment','duplex','semi-detached','terrace','flat','land','acreage','retirement living','block of units'}

def parse(text):
    text = text.replace('\r', '')
    shown = re.search(r'Showing\s+(\d+)\s+of\s+(\d+)\s+propert', text, re.I)
    chunks = re.split(r'\n\s*Add notes\s*\n', '\n' + text + '\n')
    props = []
    for ch in chunks:
        lines = [' '.join(l.split()) for l in ch.split('\n') if l.strip()]
        if not lines:
            continue
        idx = None
        for i, l in enumerate(lines):
            # full address line "street, Suburb" repeating an earlier street-only line
            if ', ' in l and any(l.startswith(p + ',') for p in lines[:i]) and len(l) < 120:
                idx = i
        if idx is None:
            continue
        address = lines[idx]
        price = lines[idx - 1] if idx >= 1 else None
        if price and (price.startswith('Added') or price == address.split(',')[0]
                      or not re.search(r'\$|\d|auction|contact|offer|price|guide|expression|sold|tender|eoi|negotiat|listed|contract', price, re.I)):
            price = None
        ptype = None
        for j in range(idx + 1, min(len(lines), idx + 12)):
            if lines[j] == '•' and j + 1 < len(lines):
                ptype = lines[j + 1]
                break
        if ptype and ptype.lower() not in TYPES:
            ptype = ptype if len(ptype) < 30 else None
        status = next((l for l in lines if STATUS.match(l)), None)
        props.append({'number': len(props) + 1, 'address': address, 'property_type': ptype,
                      'displayed_price_text': price, 'listing_status_text': status,
                      'full_card_text': '\n'.join(lines)[:1500], 'prior_reference_href': None})
    return props, (int(shown[2]) if shown else None)

def snapshot(text, props, shown):
    now = datetime.datetime.now(TZ)
    stamp = now.strftime('%Y%m%d')
    raw = DATA / f'rea_saved_collection_ui_copy_{stamp}_weekly.txt'
    out = DATA / f'rea_saved_collection_snapshot_{stamp}_weekly.json'
    raw.write_text(text)
    raw.chmod(0o600)
    sold = sum(1 for p in props if p['listing_status_text'] and p['listing_status_text'].lower().startswith('sold'))
    doc = {'captured_at': now.isoformat(), 'source': 'Weekly native Brave read: existing signed-in REA collection tab reloaded once, visible page copied once (rea_saved_brave_native.py)',
           'count': len(props), 'displayed_collection_count': shown,
           'raw_copy_sha256': hashlib.sha256(text.encode()).hexdigest(), 'sold_count': sold,
           'count_matches_display': (shown == len(props)) if shown is not None else None,
           'properties': props}
    tmp = out.with_suffix('.tmp'); tmp.write_text(json.dumps(doc, indent=2) + '\n'); tmp.replace(out)
    out.chmod(0o600)
    return out, doc

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--parse')
    a = ap.parse_args()
    if a.parse:
        props, shown = parse(pathlib.Path(a.parse).read_text())
        print(json.dumps({'parsed': len(props), 'displayed': shown, 'first': props[:2]}, indent=1)[:3000])
        return
    try:                                   # reopen the collections tab in his Personal profile if he closed it (13 Dec 2026)
        from twice_weekly import brave_page
        print('REA saved collection tab:', brave_page.ensure_saved_collection(), file=sys.stderr)
    except RuntimeError as exc:
        print('REA_BRAVE_READ_FAILED', str(exc)[:300], file=sys.stderr); sys.exit(5)
    try:
        r = subprocess.run(['/usr/bin/osascript', '-'], input=COPY, capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        print('REA_BRAVE_READ_FAILED copy stalled over 180 s', file=sys.stderr); sys.exit(2)
    if r.returncode:
        print('REA_BRAVE_READ_FAILED', (r.stderr or '').strip()[-200:], file=sys.stderr); sys.exit(2)
    text = r.stdout
    if 'My Saved Properties' not in text:
        print('REA_BRAVE_READ_FAILED not a saved-properties page (signed out, blocked or still loading); nothing written', file=sys.stderr); sys.exit(3)
    props, shown = parse(text)
    if not props:
        print('REA_BRAVE_READ_FAILED no cards parsed; nothing written', file=sys.stderr); sys.exit(4)
    if shown is not None and shown != len(props):
        raise SystemExit(f'Incomplete saved list ({len(props)} of {shown}). Retaining last snapshot.')
    out, doc = snapshot(text, props, shown)
    print('REA_SAVED_WEEKLY', doc['count'], 'cards, displayed', shown, 'sold', doc['sold_count'], out.name, flush=True)

if __name__ == '__main__':
    main()
