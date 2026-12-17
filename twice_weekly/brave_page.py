"""Native Brave page read for REA search and listing pages (owner's signed-in Brave, Personal profile).

Same route as rea_saved_brave_native.py, qualified 12 Dec 2026: no Playwright, CDP, headless,
DOM scripting, cookies or hidden APIs. One working tab is opened in the Brave window that holds
the owner's REA collections tab (that window is his Personal profile), the page URL is set, the
visible page is copied with one normal Cmd+A / Cmd+C, the clipboard is restored, and the tab is
closed at the end of the run. Nothing on the page is clicked. Callers must pace page loads.
"""
import subprocess

OPEN_OR_GO = r'''
use AppleScript version "2.4"
use framework "AppKit"
use scripting additions
on run argv
 set targetURL to item 1 of argv
 set wantId to (item 2 of argv) as integer
 set waitLoops to 60
 if (count of argv) > 2 then set waitLoops to (item 3 of argv) as integer
 set wantWin to 0
 if (count of argv) > 3 then set wantWin to (item 4 of argv) as integer
 with timeout of 150 seconds
  set saved to missing value
  try
   set saved to the clipboard
  end try
  tell application id "com.brave.Browser"
   set theWin to missing value
   set theTab to missing value
   set isNew to false
   -- fast path: address the working tab directly (he keeps 250+ tabs open; scanning them costs ~5 s a page)
   if wantId > 0 and wantWin > 0 then
    try
     set theWin to window id wantWin
     set theTab to tab id wantId of theWin
    on error
     set theWin to missing value
     set theTab to missing value
    end try
   end if
   if theTab is missing value and wantId > 0 then
    repeat with w in windows
     set tabIDs to id of tabs of w
     repeat with t in tabIDs
      if ((contents of t) as text) is (wantId as text) then
       set theWin to w
       set theTab to tab id wantId of w
      end if
     end repeat
    end repeat
   end if
   if theTab is missing value then
    repeat with w in windows
     set tabURLs to URL of tabs of w
     repeat with u in tabURLs
      if (u as text) starts with "https://www.realestate.com.au/collections/" then set theWin to w
     end repeat
     if theWin is not missing value then exit repeat
    end repeat
    if theWin is missing value then error "REA_COLLECTION_WINDOW_MISSING"
    set theTab to make new tab at end of tabs of theWin with properties {URL:targetURL}
    set isNew to true
   else
    if (URL of theTab) does not start with "https://www.realestate.com.au/" then error "REA_ORIGIN_CHANGED"
    set URL of theTab to targetURL
   end if
   set tabId to id of theTab
   set winId to id of theWin
   if isNew or (id of active tab of theWin) is not tabId then
    set idx to 0
    set i to 0
    set tabIDs to id of tabs of theWin
    repeat with t in tabIDs
     set i to i + 1
     if (contents of t) is tabId then set idx to i
    end repeat
    -- Brave can refuse the index for a moment right after making a tab (error 9, 14 Dec): retry, then
    -- rely on the REA_TAB_CHANGED check below
    if idx > 0 then
     try
      set active tab index of theWin to idx
     on error
      delay 1
      try
       set active tab index of theWin to idx
      end try
     end try
    end if
   end if
   set index of theWin to 1
   delay 2
   repeat waitLoops times
    if not (loading of theTab) then exit repeat
    delay 0.5
   end repeat
   if waitLoops < 60 then
    delay 1.5
   else
    delay 3
   end if
   activate
  end tell
  delay 0.8
  tell application id "com.brave.Browser"
   if (id of active tab of front window) is not tabId then error "REA_TAB_CHANGED"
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
  tell application "System Events" to tell process "Brave Browser" to key code 53
  if saved is not missing value then
   try
    set the clipboard to saved
   end try
  end if
  return (tabId as text) & " " & (winId as text) & linefeed & txt & linefeed & "<<<HTML_COPY>>>" & linefeed & htm
 end timeout
end run
'''

# Brave gives tab ids as text, so ids are compared as text (17 Dec 2026: the old integer compare never matched,
# answered "absent" and left every working tab open). Only an REA tab is ever closed.
CLOSE = r'''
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

FRONT = r'''
on run argv
 set appName to item 1 of argv
 if appName is "" then return "skip"
 try
  tell application appName to activate
 end try
 return "ok"
end run
'''

_WIN = {}   # working tab id -> its Brave window id, for direct addressing

COLLECTIONS = 'https://www.realestate.com.au/collections/'
# His 'My Saved Properties' collection (same id in the 24 Nov and 30 Nov snapshots). The bare /collections/ page
# is only a landing page (planner + tiles) with no property cards, so the saved-list read needs this one (14 Dec 2026).
SAVED_COLLECTION = 'https://www.realestate.com.au/collections/d8889a6c-5548-41a0-b656-e8aff81259c9'
GO_SAVED = r'''
on run argv
 set target to item 1 of argv
 tell application id "com.brave.Browser"
  repeat with w in windows
   set i to 0
   set tabURLs to URL of tabs of w
   repeat with u in tabURLs
    set i to i + 1
    if (u as text) starts with "https://www.realestate.com.au/collections/" then
     set URL of tab i of w to target
     return "GO"
    end if
   end repeat
  end repeat
 end tell
 return "MISSING"
end run
'''
BRAVE_BIN = '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser'
FIND_COLLECTION = r'''
tell application id "com.brave.Browser"
 repeat with w in windows
  set tabURLs to URL of tabs of w
  set i to 0
  repeat with u in tabURLs
   set i to i + 1
   if (u as text) starts with "https://www.realestate.com.au/collections/" then
    if loading of tab i of w then return "LOADING"
    return "PRESENT " & (u as text)
   end if
  end repeat
 end repeat
end tell
return "MISSING"
'''


PING = 'with timeout of 15 seconds\n tell application id "com.brave.Browser" to count windows\nend timeout'
_PREFLIGHT_OK = False


def _who():
    import os, sys
    return os.path.basename(os.path.realpath(sys.executable))


def preflight():
    """Ask Brave one tiny question (window count) before any page read (14 Dec 2026).
    Under launchd the job's Python needs its own macOS Automation grant for Brave; without it the first
    AppleEvent waits on a permission prompt and times out (-1712), or is refused (-1743) once denied.
    Raises RuntimeError BRAVE_AUTOMATION_NOT_ALLOWED / BRAVE_NOT_ANSWERING with the fix, instead of a
    150 s hang. Retries once after 10 s when Brave is busy. Returns 'OK' or 'NOT_RUNNING'."""
    global _PREFLIGHT_OK
    import time
    if _PREFLIGHT_OK:
        return 'OK'
    if subprocess.run(['/usr/bin/pgrep', '-x', 'Brave Browser'], capture_output=True).returncode != 0:
        return 'NOT_RUNNING'
    err = ''
    for attempt in (1, 2):
        try:
            r = subprocess.run(['/usr/bin/osascript', '-e', PING], capture_output=True, text=True, timeout=25)
            if r.returncode == 0:
                _PREFLIGHT_OK = True
                return 'OK'
            err = (r.stderr or '').strip()
        except subprocess.TimeoutExpired:
            err = 'no answer in 25 s'
        if '-1743' in err:
            raise RuntimeError('BRAVE_AUTOMATION_NOT_ALLOWED: macOS does not let ' + _who() + ' control Brave. '
                               'Owner: System Settings > Privacy & Security > Automation > ' + _who() +
                               ' > switch on Brave Browser. ' + err[-120:])
        if attempt == 1:
            time.sleep(10)
    raise RuntimeError('BRAVE_NOT_ANSWERING: Brave did not answer ' + _who() + ' twice (a macOS permission '
                       'prompt may be waiting on screen, or Brave is stuck). ' + err[-120:])


def collection_state():
    """PRESENT <url> / LOADING / MISSING / NOT_RUNNING. Reads tab URLs only (no page content)."""
    running = subprocess.run(['/usr/bin/pgrep', '-x', 'Brave Browser'], capture_output=True).returncode == 0
    if not running:
        return 'NOT_RUNNING'
    try:
        r = subprocess.run(['/usr/bin/osascript', '-'], input=FIND_COLLECTION, capture_output=True, text=True, timeout=30)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError('Brave collection lookup timed out. Check Python to Brave Browser in macOS Automation. No tab opened.') from e
    if r.returncode:
        raise RuntimeError('Brave collection lookup failed. No tab opened. '+r.stderr[-150:])
    return r.stdout.strip()


def ensure_collection_tab(wait=45):
    """Open the owner's REA collections page in his Personal Brave profile (profile directory 'Default',
    confirmed 13 Dec 2026) when no such tab is open, e.g. after he closes all tabs. Same as him typing the
    address: no sign-in is attempted. If REA sends the tab to a sign-in page, raises REA_SIGN_IN_NEEDED so
    the run stops and reports instead of signing in. Returns 'PRESENT' or 'OPENED'."""
    import time
    state = collection_state()
    if state.startswith('PRESENT') or state == 'LOADING':
        return 'PRESENT'
    if state == 'NOT_RUNNING':
        # LaunchServices starts Brave, so it is not a child of this job and stays open after the run.
        subprocess.run(['/usr/bin/open', '-b', 'com.brave.Browser'], capture_output=True, timeout=30)
        time.sleep(6)
    # With Brave running, this short-lived call only hands the address to the running Brave, in that profile.
    subprocess.run([BRAVE_BIN, '--profile-directory=Default', SAVED_COLLECTION], capture_output=True, timeout=60)
    deadline = time.time() + wait
    while time.time() < deadline:
        time.sleep(2)
        state = collection_state()
        if state.startswith('PRESENT'):
            return 'OPENED'
    # Not on /collections/ after loading: most likely REA redirected to its sign-in page.
    raise RuntimeError('REA_SIGN_IN_NEEDED: opened ' + COLLECTIONS + ' in the Personal profile but no collections tab '
                       'stayed open (sign-in page or slow load); owner to sign in to REA in Brave')

def front_app():
    """Name of the app in front, so it can be brought back after the run. Optional: a slow or refused
    System Events call returns '' instead of stopping the run."""
    try:
        r = subprocess.run(['/usr/bin/osascript', '-e',
                            'tell application "System Events" to get name of first application process whose frontmost is true'],
                           capture_output=True, text=True, timeout=20)
        return r.stdout.strip() if r.returncode == 0 else ''
    except subprocess.TimeoutExpired:
        return ''

def read(url, tab_id=0, quick=False):
    """Return (tab_id, copied_text, copied_html). The HTML flavour of the same normal copy carries the
    listing links. quick=True waits at most 6 s for Brave's loading flag (REA's result list is in the first
    HTML; the flag stays on for ads and trackers), so callers must check the copy and re-read if it is short.
    Raises RuntimeError on failure."""
    if preflight() == 'NOT_RUNNING':
        ensure_collection_tab()
    args = ['/usr/bin/osascript', '-', url, str(tab_id), '12' if quick else '60', str(_WIN.get(tab_id, 0))]
    try:
        r = subprocess.run(args, input=OPEN_OR_GO, capture_output=True, text=True, timeout=200)
    except subprocess.TimeoutExpired:
        # stalled tab: close it and try once more in a fresh working tab
        close(tab_id)
        tab_id = 0
        args = ['/usr/bin/osascript', '-', url, '0', '12' if quick else '60', '0']
        try:
            r = subprocess.run(args, input=OPEN_OR_GO, capture_output=True, text=True, timeout=200)
        except subprocess.TimeoutExpired:
            raise RuntimeError('BRAVE_READ_FAILED stalled twice (200 s each) on ' + url[:120])
    if r.returncode and 'REA_COLLECTION_WINDOW_MISSING' in (r.stderr or ''):
        ensure_collection_tab()          # he closed the tab: reopen it in his profile, then try once more
        r = subprocess.run(args, input=OPEN_OR_GO, capture_output=True, text=True, timeout=200)
    if r.returncode:
        raise RuntimeError('BRAVE_READ_FAILED ' + (r.stderr or '').strip()[-200:])
    head, _, rest = r.stdout.partition('\n')
    text, _, html = rest.partition('\n<<<HTML_COPY>>>\n')
    tid, _, wid = head.strip().partition(' ')
    tid = int(tid)
    if wid.strip().isdigit():
        _WIN[tid] = int(wid)
    return tid, text, html

def close(tab_id, restore_app=''):
    """Close our working tab (REA only) and bring back the app that was in front. Returns 'closed', 'absent',
    'not REA, left open', 'timeout' or '' (no tab)."""
    res = ''
    if tab_id:
        try:
            r = subprocess.run(['/usr/bin/osascript', '-', str(tab_id)], input=CLOSE, capture_output=True, text=True, timeout=30)
            res = (r.stdout or '').strip() or ('error ' + (r.stderr or '').strip()[-120:])
            _WIN.pop(tab_id, None)
        except subprocess.TimeoutExpired:
            res = 'timeout'
    if restore_app and restore_app != 'Brave Browser':
        try:
            subprocess.run(['/usr/bin/osascript', '-', restore_app], input=FRONT, capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            pass
    return res


def ensure_saved_collection(wait=45):
    """Make the owner's collections tab show his 'My Saved Properties' list (not the landing page), the same as
    him opening that collection. No sign-in is attempted. Returns 'PRESENT' or 'MOVED'. (14 Dec 2026)"""
    import time
    ensure_collection_tab()
    state = collection_state()
    if SAVED_COLLECTION.rsplit('/', 1)[1] in state and state != 'LOADING':
        return 'PRESENT'
    r = subprocess.run(['/usr/bin/osascript', '-', SAVED_COLLECTION], input=GO_SAVED, capture_output=True, text=True, timeout=30)
    if r.stdout.strip() != 'GO':
        raise RuntimeError('REA_COLLECTION_WINDOW_MISSING: no collections tab to move to the saved list')
    deadline = time.time() + wait
    while time.time() < deadline:
        time.sleep(3)
        state = collection_state()
        if SAVED_COLLECTION.rsplit('/', 1)[1] in state:
            time.sleep(4)          # cards render after the loading flag clears
            return 'MOVED'
    raise RuntimeError('REA_SIGN_IN_NEEDED: the saved collection did not open (sign-in page or slow load)')
