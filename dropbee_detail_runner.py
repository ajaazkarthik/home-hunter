"""Owner-directed one-time personal comparison of known property links.
Reuse native Brave and the validated local importer; no raw page archive.
"""
import argparse, datetime as dt, fcntl, json, os, re, signal, sqlite3, time, subprocess
from contextlib import closing
from urllib.parse import urlsplit
from dropbee_personal_resume import DB, LOCK, ROOT, save
from twice_weekly import brave_page as brave
from dropbee_detail_resume import QUEUE, reconcile, import_guided

STATUS = ROOT / 'reports/dropbee_detail_runner_status_20261214.json'
BLOCK = re.compile(r'(?im)^\s*(429|too many requests|access denied|verify you are human|captcha|just a moment|rate limit exceeded)\b')
def now(): return dt.datetime.now().astimezone().isoformat()
def log(*parts): print(now(), *parts, flush=True)
def choose(pending):
    return next((p for p in pending if p.get('property_url') and p.get('status')!='DETAIL_REVIEW_REQUIRED'), None)
def valid_link(url):
    p = urlsplit(url)
    return p.scheme == 'https' and p.netloc == 'www.dropbee.au' and p.path.startswith('/p/') and not p.query and not p.fragment

COOLDOWN_SECONDS = 10

class SingleBraveTab:
    def __init__(self):
        self.tab_id = 0
        self.window_id = 0
        self.script = brave.OPEN_OR_GO.replace('https://www.realestate.com.au/" then error "REA_ORIGIN_CHANGED', 'https://www.dropbee.au/" then error "DROPBEE_ORIGIN_CHANGED')
        old = 'if theTab is missing value then\n    repeat with w in windows\n     set tabURLs'
        new = 'if theTab is missing value then\n    if wantId > 0 then error "DROPBEE_WORK_TAB_MISSING"\n    repeat with w in windows\n     set tabURLs'
        if self.script.count(old) != 1: raise RuntimeError('Brave helper changed')
        self.script = self.script.replace(old,new)
        # Do not create a fresh tab on a failed reuse. Keep exact ownership IDs.
    def read(self,url):
        args=['/usr/bin/osascript','-',url,str(self.tab_id),'12',str(self.window_id)]
        r=subprocess.run(args,input=self.script,text=True,capture_output=True,timeout=45)
        if r.returncode:raise RuntimeError(r.stderr[-500:])
        head,_,rest=r.stdout.partition('\n'); tab,win=map(int,head.split())
        if self.tab_id and (tab,win)!=(self.tab_id,self.window_id):raise RuntimeError('Unexpected Brave work tab identity')
        self.tab_id,self.window_id=tab,win
        txt,_,html=rest.partition('\n<<<HTML_COPY>>>\n')
        return txt,html
    def close(self):
        if not self.tab_id:return
        # The original helper returns after searching its first window; target exact window and tab instead.
        script='''on run argv
set wantedWin to (item 1 of argv) as integer
set wantedTab to (item 2 of argv) as integer
tell application id "com.brave.Browser"
 if exists window id wantedWin then
  tell window id wantedWin
   if exists tab id wantedTab then
    if (URL of tab id wantedTab as text) starts with "https://www.dropbee.au/" then close tab id wantedTab
   end if
  end tell
 end if
end tell
end run'''
        r=subprocess.run(['/usr/bin/osascript','-',str(self.window_id),str(self.tab_id)],input=script,text=True,capture_output=True,timeout=15)
        if r.returncode:log('TAB_CLOSE_WARNING',r.stderr[-300:])

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--limit',type=int,default=0,help='Maximum new detail pages; zero means all known links')
    args=ap.parse_args()
    if args.limit<0: ap.error('negative limit')
    def stop(*_): raise KeyboardInterrupt('owner stop')
    signal.signal(signal.SIGTERM,stop)
    with LOCK.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        q=json.loads(QUEUE.read_text())
        with closing(sqlite3.connect(DB.as_uri()+'?mode=rw',uri=True,timeout=30)) as c:
            pending=reconcile(c,q)
            st=dict(pid=os.getpid(),state='RUNNING',started_at=now(),inventory_run=q['inventory_run'],total=len(q['properties']),initial_remaining=len(pending),saved_this_run=0)
            def update(**kw):
                st.update(kw,updated_at=now(),completed=len(q['properties'])-q['counts']['missing_timeline'],remaining=q['counts']['missing_timeline'],remaining_known=q['counts']['remaining_known_property_url']);save(STATUS,st)
            prior=json.loads(STATUS.read_text()) if STATUS.exists() else {}
            stamps=[p['checked_at'] for p in q['properties'] if p.get('checked_at')]
            if prior.get('last_request_at'): stamps.append(prior['last_request_at'])
            if prior.get('last_finished_at'): stamps.append(prior['last_finished_at'])
            last=max((dt.datetime.fromisoformat(x).timestamp() for x in stamps),default=0)
            if prior.get('last_request_at'):st['last_request_at']=prior['last_request_at']
            if prior.get('last_finished_at'):st['last_finished_at']=prior['last_finished_at']
            tab=SingleBraveTab()
            update(cooldown_seconds=COOLDOWN_SECONDS);log('START',st)
            try:
                while (not args.limit or st['saved_this_run']<args.limit):
                    pending=reconcile(c,q); p=choose(pending)
                    if not p:break
                    url=p['property_url']; address=p['address']
                    if not valid_link(url): raise ValueError('Unqualified property URL: '+address)
                    delay=max(0,COOLDOWN_SECONDS-(time.time()-last))
                    if delay: update(state='COOLDOWN',next_address=address);log('COOLDOWN',round(delay),address);time.sleep(delay)
                    reconcile(c,q)
                    update(state='FETCHING',next_address=address,last_request_at=now());log('FETCH',address)
                    try: txt,_=tab.read(url)
                    finally:
                        last=time.time();update(last_finished_at=now(),tab_id=tab.tab_id,window_id=tab.window_id)
                    if BLOCK.search(txt):raise RuntimeError('Provider access warning; stopped without retry')
                    try:
                        result=import_guided(c,q,address,url,txt,now())
                    except ValueError as e:
                        if str(e) not in ('inconsistent movement','displayed change mismatch','rental timeline, not sale asking prices','timeline boundary not found'):raise
                        p.update(status='DETAIL_REVIEW_REQUIRED',detail_validation_error=str(e),detail_review_observed_at=now())
                        save(QUEUE,q);update(state='RUNNING',next_address=None,last_review_required=address)
                        log('REVIEW_REQUIRED',address,str(e));continue
                    save(QUEUE,q)
                    if result!='SAVED':raise RuntimeError('Unexpected import outcome: '+result)
                    st['saved_this_run']+=1
                    update(state='RUNNING',last_address=address,next_address=None)
                    log('SAVED',address,'cuts',p.get('cut_count'),'rises',p.get('rise_count'),'remaining',st['remaining'])
                update(state='COMPLETE' if not pending else 'MANUAL_REVIEW_OR_LINKS_REQUIRED' if not choose(pending) else 'LIMIT_REACHED',next_address=None)
            except BaseException as e:
                update(state='STOPPED',error=repr(e));log('STOPPED',repr(e));raise
            finally:
                try:tab.close()
                except Exception as e:log('TAB_CLOSE_WARNING',repr(e))
                log('FINAL',st)
if __name__=='__main__':main()
