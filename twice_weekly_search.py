#!/usr/bin/env python3
"""Monday and Thursday house and townhouse search (owner request 12 Dec 2026).

Steps, each in its own process with a time cap:
  1 area     suburbs within 90 min of Parramatta by public transport (TfNSW; rebuilt every 30 days)
  2 crime    BOCSAR suburb crime rates per 100k vs NSW average (refetched when BOCSAR updates)
  3 search   realestate.com.au search pages in the signed-in Brave (house+townhouse, 3+ bed, 1+ bath, 1+ car, up to $1m)
  4 checks   the framework's own official checks for every priced home under $1M that passes the crime rule:
             housing_sources.official_checks (NSW address point, flood, bushfire, two-way TfNSW commute, station)
  4b proplo  Proplo cross-check for houses with no result in 30 days (off until config.json proplo_auto is true)
  4c strata  NSW strata plan register (official Strata Hub layer) for townhouses and units: plan, registration
             date, lots. Cached per building (twice_weekly/strata_register.py)
  5 review   the framework itself: `hunter.py review --input data/search_twice_weekly/rea_search_batch_<date>.json`
             (owner policy + negotiation screens, condition checks, crime, schools, price history, PSI sales,
             market_context: days on market, guide changes, VG suburb sales, worth check, outgoings, negotiation room).
             Output: reports/housing_reviews/<id>/index.html and reports/housing_review_current.html.
  6 descriptions  each new home's REA description, read once (owner 14 Dec)
  7 sold     owner 16 Dec ('Add the sold step', then 'search that as house alone individually'): each home that left
             the search (priced in an earlier run, missing now) gets its own REA listing page opened once in the signed-in
             Brave. Sold on the page -> sold price (or price withheld) and date; removed -> 'not listed'; still for sale ->
             checked again next run (twice_weekly/rea_sold.py -> monitor_left_search_checks, monitor_tracked_home_sold
             and the existing monitor_liquidity_sale_evidence). Max 70 pages. Optional: never fails the run.
This collector is intake only (13 Dec 2026 owner rule): it never builds its own report or enrichment.
Individual REA listing pages are NOT read here (owner paused bulk page reads on 13 Dec; AGENTS.md: no bulk portal crawling).
The weekly saved-list job (com.priya.nsw-first-home-hunter, Mon 07:35) is untouched. Both use Brave and the
clipboard, so this runner never drives Brave while the weekly job holds its lock, and on a late Monday start it
waits for the weekly job to finish first."""
import datetime, fcntl, json, pathlib, subprocess, sys, threading, time
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent
PY = '/opt/homebrew/bin/python3'
DATA = ROOT / 'data' / 'search_twice_weekly'
LOG = DATA / 'runs.jsonl'
TZ = ZoneInfo('Australia/Sydney')
STEPS = [('area', ['twice_weekly/area.py'], 45 * 60), ('crime', ['twice_weekly/crime.py'], 10 * 60),
         ('search', ['twice_weekly/rea_search.py'], 60 * 60),
         ('sales_cache', ['twice_weekly/sales.py'], 40 * 60),
         ('checks', ['twice_weekly/framework_bridge.py', 'checks'], 80 * 60),
         ('proplo', ['twice_weekly/framework_bridge.py', 'proplo'], 60 * 60),
         ('strata', ['twice_weekly/framework_bridge.py', 'strata'], 30 * 60),
         ('size', ['property_size.py', '--new'], 10 * 60),
         ('review', ['twice_weekly/framework_bridge.py', 'review'], 60 * 60),
         # owner 14 Dec: copy each new home's REA description once (max 40 pages), then re-review if any came in
         ('descriptions', ['brave_active_description_backfill.py', '--mode', 'new'], 70 * 60),
         # owner 16 Dec: open each home that left the search once (max 70) and record sold / not listed / still listed
         ('sold', ['twice_weekly/rea_sold.py'], 30 * 60),
         ('recent_sales', ['recent_sales_agent.py'], 5 * 60),
         ('family_review', ['home_review_agent.py', '--after-search'], 20 * 60),
         ('recommendation_snapshot', ['recommendation_outcome_agent.py', 'capture'], 5 * 60),
         ('property_quality_audit', ['property_quality_auditor.py', 'run'], 5 * 60),
         ('market_liquidity', ['market_liquidity_agent.py'], 5 * 60),
         ('recommendation_outcomes', ['recommendation_outcome_agent.py', 'update'], 5 * 60),
         ('outcome_audit', ['property_quality_auditor.py', 'performance'], 5 * 60),
         # owner 17 Dec: save the Daily changes count as soon as the search ends (always exits 0)
         ('daily_changes', ['twice_weekly/daily_changes_record.py'], 5 * 60),
         # owner 17 Dec ("Add it with the fix"): save the photos of the short list only (My homes + AI picks, max 20),
         # each listing page once per listing id, then an AI photo check in the background; optional, always exits 0
         ('photos', ['twice_weekly/listing_photos.py', '--max', '20'], 40 * 60)]
BRAVE_STEPS = {'search', 'descriptions', 'sold', 'photos'}
SOFT_STEPS = {'sold', 'photos'}  # optional: never sets ok=False or stops the run

def now():
    return datetime.datetime.now(TZ)

def weekly_is_running():
    f = (ROOT / 'data' / '.weekly_refresh.lock').open('a')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    finally:
        f.close()

def wait_for_weekly(limit_min=100):
    t = now()
    if t.weekday() == 0 and datetime.time(7, 0) <= t.time() < datetime.time(7, 36):
        target = t.replace(hour=7, minute=37, second=0)
        print('WAIT Monday weekly job is due at 07:35; waiting until', target.time(), flush=True)
        time.sleep(max(0, (target - t).total_seconds()))
    start = time.time()
    while weekly_is_running():
        if time.time() - start > limit_min * 60:
            return False
        print('WAIT weekly saved-list job is using Brave', flush=True)
        time.sleep(60)
    return True

def brave_control_allowed():
    """Brave is read by AppleScript keystrokes through System Events. Under launchd macOS asks once whether
    Python may control System Events (Automation) and use Accessibility; until the owner allows it the call
    hangs. Fail fast with a clear status instead of hanging two steps."""
    try:
        p = subprocess.run(['/usr/bin/osascript', '-e', 'tell application "System Events" to get name of first application process whose frontmost is true'],
                           capture_output=True, text=True, timeout=25)
        if p.returncode: return False, (p.stderr or '').strip()[:200]
        from twice_weekly import brave_page
        try:
            brave_page.collection_state()
        except RuntimeError as exc:
            return False, str(exc)+' Check macOS Automation for Python to Brave Browser before retrying.'
        return True, ''
    except subprocess.TimeoutExpired:
        return False, 'macOS permission prompt not answered (Automation: Python -> System Events)'

def run_step(args, cap):
    """Run one step, passing its output through line by line (so the log shows progress as it happens).
    At the time cap the step gets SIGTERM and 90 s to save what it has, then it is killed."""
    p = subprocess.Popen([PY, '-u'] + args, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, bufsize=1)
    capped = threading.Event()
    def stop():
        capped.set()
        p.terminate()
        try:
            p.wait(90)
        except subprocess.TimeoutExpired:
            p.kill()
    timer = threading.Timer(cap, stop)
    timer.start()
    try:
        for line in p.stdout:
            print('  ' + line.rstrip(), flush=True)
        p.wait()
    finally:
        timer.cancel()
    if capped.is_set():
        return 'TIMEOUT'
    return 'OK' if p.returncode == 0 else f'EXIT_{p.returncode}'

def main():
    DATA.mkdir(parents=True, exist_ok=True)
    lock = (DATA / '.twice_weekly.lock').open('a')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('Twice-weekly search already running')
    run = {'started': now().isoformat(timespec='seconds'), 'steps': []}
    ok = True
    allowed = None
    for name, args, cap in STEPS:
        if name in ('recent_sales', 'family_review', 'recommendation_snapshot', 'property_quality_audit', 'market_liquidity', 'recommendation_outcomes', 'outcome_audit') and not ok:
            run['steps'].append({'step': name, 'status': 'SKIPPED_INCOMPLETE_INPUT'})
            continue
        if name in SOFT_STEPS:
            if allowed is None:
                allowed, why = brave_control_allowed()
            if not allowed or weekly_is_running():
                run['steps'].append({'step': name, 'status': 'SKIPPED_BRAVE_NOT_FREE', 'optional': True})
                continue
            t0 = time.time()
            print(f'STEP {name} start {now():%H:%M:%S}', flush=True)
            try:
                status = run_step(args, cap)
            except Exception as e:
                status = 'ERROR_' + type(e).__name__
            run['steps'].append({'step': name, 'status': status, 'seconds': round(time.time() - t0), 'optional': True})
            continue
        if name in BRAVE_STEPS and allowed is None:
            allowed, why = brave_control_allowed()
            if not allowed:
                run['steps'].append({'step': 'brave_permission', 'status': 'NEEDS_OWNER_PERMISSION', 'detail': why})
                print('BRAVE_PERMISSION_MISSING', why, flush=True)
        if name in BRAVE_STEPS and not allowed:
            run['steps'].append({'step': name, 'status': 'SKIPPED_NO_BRAVE_PERMISSION'})
            ok = False
            break
        if name in BRAVE_STEPS and not wait_for_weekly():
            run['steps'].append({'step': name, 'status': 'SKIPPED_WEEKLY_JOB_STILL_RUNNING'})
            ok = False
            break
        if name == 'review':
            bad = [x for x in run['steps'] if x['status'] not in ('OK',)]
            notice = '; '.join(f"{x['step']}: {x['status']}" + (f" ({x['detail']})" if x.get('detail') else '') for x in bad)
            (DATA / 'run_notice.txt').write_text(notice)
        t0 = time.time()
        print(f'STEP {name} start {now():%H:%M:%S}', flush=True)
        status = run_step(args, cap)
        if name=='search' and status=='OK':
            try:
                capture=json.loads((DATA/'search_latest.json').read_text())
                if capture['status']!='OK' or datetime.datetime.fromisoformat(capture['run_at'])<datetime.datetime.fromisoformat(run['started']):
                    status='INCOMPLETE_OR_STALE_CAPTURE'
            except (OSError,ValueError,KeyError):status='INVALID_CAPTURE'
        run['steps'].append({'step': name, 'status': status, 'seconds': round(time.time() - t0)})
        if status != 'OK':
            ok = False
            # a failed search still gets a framework review from the last saved search; area/crime failures stop the run
            if name in ('area', 'crime'):
                break
            if name == 'search':
                break
    if not ok:
        (DATA / 'run_notice.txt').write_text('Incomplete run '+run['started']+' — '+', '.join(x['step']+' '+x['status'] for x in run['steps'] if x['status']!='OK' and not x.get('optional')))
    run['finished'] = now().isoformat(timespec='seconds')
    run['ok'] = ok
    with LOG.open('a') as f:
        f.write(json.dumps(run) + '\n')
    print('RUN', json.dumps(run), flush=True)
    lock.close()
    sys.exit(0 if ok else 1)

if __name__ == '__main__':
    main()
