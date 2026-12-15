"""Resume one-time guided DropBee timeline imports. No network or browser access."""
import argparse
import datetime as dt
import fcntl
import json
import sqlite3
import sys
from contextlib import closing
from dropbee_personal_resume import ROOT, DB, LOCK, save
from dropbee_guided_timeline import parse_timeline, persist
from free_provider_review import owner_price_history
from listing_facts import address_key
from price_movement import persist_current, provider_timeline_counts

QUEUE = ROOT / 'reports/dropbee_detail_review_queue_20261214.json'

def reconcile(c, q):
    run = c.execute("select value from monitor_state where name='current_search_run'").fetchone()
    if not run or run[0] != q['inventory_run']:
        raise ValueError('Inventory changed; reconcile the frozen queue before importing')
    evidence = owner_price_history(c)
    for p in q['properties']:
        h = evidence.get(p['dwelling_key'], {})
        s = h.get('summary', {})
        if s.get('price_history'):
            counts = provider_timeline_counts(s)
            p.update(status='DATED_HISTORY_SAVED', cut_count=counts['cut_count'],
                     rise_count=counts['rise_count'], withdrawn_count=counts['withdrawn_count'],
                     relisted_count=counts['relisted_count'])
        elif p['status'] == 'DATED_HISTORY_SAVED':
            raise ValueError('Checkpoint says complete but database timeline missing: '+p['address'])
    pending = [p for p in q['properties'] if p['status'] != 'DATED_HISTORY_SAVED']
    q['counts'] = dict(missing_timeline=len(pending),
                       known_property_url=sum(bool(p.get('property_url')) for p in q['properties']),
                       remaining_known_property_url=sum(bool(p.get('property_url')) for p in pending))
    q['status'] = 'QUEUE_PROCESSED' if not pending else 'PAUSED_FOR_GUIDED_DETAIL_REVIEW'
    return pending

def import_guided(c, q, address, url, source_text, observed_on):
    pending = reconcile(c, q)
    key = address_key(address)
    matches = [p for p in q['properties'] if p['dwelling_key'] == key]
    if len(matches) != 1:
        raise ValueError('Address absent or ambiguous in frozen queue')
    p = matches[0]
    if p not in pending:
        return 'ALREADY_SAVED'
    if p.get('property_url') and p['property_url'] != url:
        raise ValueError('URL differs from known property link; verify identity before proceeding')
    events = parse_timeline(source_text, p['address'])
    if any(e['date'] > observed_on[:10] for e in events):
        raise ValueError('Event date after observation date')
    with c:
        persist(c, p['address'], url, events, observed_on, p.get('reported_movement_badge'))
        persist_current(c)
    p.update(property_url=url, checked_at=observed_on)
    reconcile(c, q)
    return 'SAVED'

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    modes = ap.add_mutually_exclusive_group(required=True)
    modes.add_argument('--status', action='store_true')
    modes.add_argument('--next', action='store_true')
    modes.add_argument('--import-guided', metavar='ADDRESS')
    ap.add_argument('--url')
    ap.add_argument('--observed-on', help='ISO date or timezone-aware timestamp of actual personal review')
    args = ap.parse_args()
    with LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        q = json.loads(QUEUE.read_text())
        uri = DB.as_uri() + ('?mode=rw' if args.import_guided else '?mode=ro')
        with closing(sqlite3.connect(uri, uri=True, timeout=30)) as c:
            pending = reconcile(c, q)
            if args.import_guided:
                if not args.url or not args.observed_on:
                    ap.error('--import-guided requires --url and --observed-on; paste reviewed text via stdin')
                observed = dt.datetime.fromisoformat(args.observed_on)
                if observed.date() > dt.datetime.now().astimezone().date():
                    ap.error('Observation date is in the future')
                result = import_guided(c, q, args.import_guided, args.url, sys.stdin.read(), args.observed_on)
                save(QUEUE, q)
                print(result)
            elif args.next:
                print(json.dumps(next((p for p in pending if p.get('property_url')), pending[0] if pending else None), indent=2))
            print(json.dumps(dict(status=q['status'], inventory_run=q['inventory_run'], total=len(q['properties']), completed=len(q['properties'])-q['counts']['missing_timeline'], **q['counts']), indent=2))

if __name__ == '__main__':
    main()
