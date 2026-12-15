"""Owner-directed REA description reader (native signed-in Brave, one reusable tab, human pauses).
Modes (owner chose "New plus catch-up", 14 Dec 2026):
  catchup  - once over active homes in the published review with no stored main description (resumable)
  new      - twice-weekly step after the review: only homes never attempted before, capped, then re-review
Originally a one-time fixed list of 456 exact existing REA dwellings (13 Dec).
No search crawling, link traversal, third-party harvesting, hidden API or connector.
Cache first; preserve visible main text and scope; stop on blocks or access failures.
"""
import collections,datetime,fcntl,json,pathlib,re,sqlite3,subprocess,sys,time
from contextlib import closing,contextmanager
import property_size as s
import listing_detail_cache as l
import official_outgoings as o
import active_property_evidence as a
from listing_facts import address_key,link_key
from twice_weekly import brave_page,rea_search
from brave_size_review import atomic,interpret
from brave_description_backfill import SCHEMA
ROOT=s.ROOT
import random
MODE='catchup'
QUEUE=ROOT/'data/brave_description_catchup_queue.json'
RECEIPT=ROOT/'data/brave_description_catchup_current.json'
GUI=pathlib.Path.home()/'Library/Application Support/AgentOps/gui-automation.lock'
LOCK=ROOT/'data/brave_description_reader.lock'
NEW_CAP=40            # new-homes step never opens more than this per run
ACTIVE='Observed in REA sale search; availability not independently verified'
def within_limits(d):
 # his 90 min limit; unknown travel stays in (never narrow on missing data)
 c=(d.get('fields') or {}).get('commute',{}).get('value')
 if c:return max(c)<=90
 t=((d.get('market') or {}).get('suburb_travel') or {}).get('minutes_one_way')
 return not t or t<=90
def latest_campaign(d):
 def seen(z):return max([o.get('seen_at') or '' for o in z.get('observations',[])] or [''])
 cs=[z for z in d.get('campaigns',[]) if z.get('listing_id') and z.get('url')]
 return sorted(cs,key=seen,reverse=True)
def build_queue(mode):
 review=s.current_review()
 with closing(l.connect()) as c:
  c.executescript(SCHEMA)
  captured={r[0] for r in c.execute("SELECT DISTINCT dwelling_key FROM monitor_listing_detail_captures WHERE coverage='VISIBLE_MAIN_LISTING'")}
  attempted={r[0] for r in c.execute('SELECT DISTINCT dwelling_key FROM monitor_listing_description_attempts')}
 targets=[]
 for d in review['dossiers'].values():
  key=address_key(d['address'])
  if d.get('availability')!=ACTIVE or not within_limits(d) or key in captured:continue
  if mode=='new' and key in attempted:continue
  cs=latest_campaign(d)
  if not cs:continue
  targets.append(dict(address=d['address'],dwelling_key=key,category=d.get('category'),campaigns=[dict(listing_id=str(z['listing_id']),url=z['url']) for z in cs]))
 if mode=='new':targets=targets[:NEW_CAP]
 q=dict(inventory_run=review['inventory_run'],created_at=s.now(),mode=mode,targets=targets)
 atomic(QUEUE,q);return q
@contextmanager
def locked(path):
 with path.open('a') as f:
  fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
  try:yield
  finally:fcntl.flock(f,fcntl.LOCK_UN)
def header_status(text):
 # Exact top-of-page marketing status, never a sold word in an agent description.
 head=text.split('Property highlights',1)[0].split('Est. home loan repayment',1)[0]
 lines=[x.strip() for x in head.splitlines() if x.strip()][:35]
 for line in lines:
  if re.fullmatch(r'(?i)(?:sold(?: on .+)?|sold prior to auction|under offer|under contract|contract exchanged|withdrawn|no longer available)',line):
   return line
 return None
def run():
 q=json.load(QUEUE.open());targets=q['targets']
 review=s.current_review();assert review['inventory_run']==q['inventory_run']
 ds={address_key(d['address']):d for d in review['dossiers'].values()}
 rec=dict(started_at=s.now(),inventory_run=q['inventory_run'],requested=len(targets),run_status='RUNNING',results=[],method='Owner-directed description reader ('+MODE+'); native Brave one reusable tab, no third-party batch')
 if RECEIPT.exists():
  prev=json.load(RECEIPT.open());assert prev['inventory_run']==q['inventory_run']
  if prev['run_status']=='QUEUE_PROCESSED':print('Already completed');return
  rec=prev;rec.update(run_status='RUNNING',resumed_at=s.now())
 done={x['dwelling_key'] for x in rec['results']}
 def checkpoint():
  rec.update(last_update=s.now(),outcomes=dict(collections.Counter(x['status'] for x in rec['results'])),remaining_unattempted=len(targets)-len({x['dwelling_key'] for x in rec['results']}))
  atomic(RECEIPT,rec)
 def result(c,x,camp,status,**kw):
  v=dict(address=x['address'],dwelling_key=x['dwelling_key'],listing_id=camp['listing_id'],url=camp['url'],checked_at=s.now(),status=status,**kw)
  with c:
   c.execute('INSERT OR REPLACE INTO monitor_listing_description_attempts VALUES(?,?,?,?,?)',(camp['listing_id'],x['dwelling_key'],v['checked_at'],status,json.dumps(v,ensure_ascii=False)))
  rec['results'].append(v);checkpoint();print('RESULT',json.dumps(v,ensure_ascii=False),flush=True)
 with closing(l.connect()) as c:
  c.executescript(SCHEMA)
  c.executescript(a.SCHEMA)
  checkpoint();tab=0;front=brave_page.front_app();errors=0
  try:
   for i,x in enumerate(targets,1):
    if x['dwelling_key'] in done:continue
    d=ds.get(x['dwelling_key']);camp=x['campaigns'][0]
    if not d or d.get('availability')!='Observed in REA sale search; availability not independently verified':
     result(c,x,camp,'EXCLUDED_OR_IDENTITY_UNVERIFIED');continue
    if not any(str(z['listing_id'])==camp['listing_id'] and link_key(z['url'])==link_key(camp['url']) for z in d.get('campaigns',[])):
     result(c,x,camp,'IDENTITY_UNVERIFIED');continue
    with c:l.import_local(c,d)
    existing=c.execute("SELECT capture_id,listing_id FROM monitor_listing_detail_captures WHERE dwelling_key=? AND coverage='VISIBLE_MAIN_LISTING' AND listing_id IN ("+','.join('?' for _ in x['campaigns'])+")",(x['dwelling_key'],*[z['listing_id'] for z in x['campaigns']])).fetchone()
    if existing:
     result(c,x,next(z for z in x['campaigns'] if z['listing_id']==existing[1]),'ALREADY_ARCHIVED',capture_id=existing[0]);continue
    print('OPEN',i,'/',len(targets),x['address'],flush=True)
    try:
     with locked(GUI):
      tab,t,_=brave_page.read(camp['url'],tab,quick=True)
    except BlockingIOError:
     rec['run_status']='STOPPED_GUI_LOCK_BUSY';break
    except Exception as e:
     result(c,x,camp,'BROWSER_ERROR',reason=str(e)[:180]);rec['run_status']='STOPPED_BROWSER_ERROR';break
    if any(w in t.lower() for w in rea_search.BLOCK_WORDS):
     result(c,x,camp,'ACCESS_BLOCKED');rec['run_status']='STOPPED_ACCESS_CHALLENGE';break
    if not l.visible_match(t,x['address']):
     result(c,x,camp,'IDENTITY_OR_PAGE_UNVERIFIED',visible_chars=len(t),tab_id=tab);errors+=1
    elif banner:=header_status(t):
     result(c,x,camp,'SKIPPED_LIVE_STATUS',banner=banner,tab_id=tab);errors=0
    else:
     section=l.main_section(t)
     if not any(w in section.lower() for w in ('property features','read more','was this helpful')):
      result(c,x,camp,'PAGE_SECTION_UNVERIFIED',tab_id=tab);errors+=1
     elif l.capture_visible(x['address'],camp['listing_id'],camp['url'],t):
      with c:
       fees=l.summarize(c,d)
       caps=c.execute("SELECT capture_id,description FROM monitor_listing_detail_captures WHERE dwelling_key=? AND listing_id=? AND coverage='VISIBLE_MAIN_LISTING' ORDER BY captured_at DESC LIMIT 1",(x['dwelling_key'],camp['listing_id'])).fetchone()
       assert caps
       for field,evidence in a.extract(caps[1]):c.execute('INSERT OR IGNORE INTO monitor_listing_characteristic_evidence VALUES(?,?,?)',(caps[0],field,evidence))
       c.execute("UPDATE monitor_active_field_coverage SET status='VISIBLE_MAIN_LISTING',payload=? WHERE run_at=? AND dwelling_key=? AND field='description'",(json.dumps({'captures':[caps[0]]}),q['inventory_run'],x['dwelling_key']))
      vals=interpret(section,d)
      with closing(s.connect()) as sc,sc:
       for v in vals:s.add(sc,d['address'],v['field'],v['value_m2'],'REA native Brave individual listing',v['basis'],camp['url'],s.now()[:10])
       s.store(sc,d['address'],s.assess(sc,d['address']))
      o.estimate(d,fees)
      result(c,x,camp,'ARCHIVED',tab_id=tab,capture_id=caps[0],description_chars=len(caps[1]),fee_status={f:fees[f]['status'] for f in l.FIELDS},measurements=vals)
      errors=0
     else:
      result(c,x,camp,'CAPTURE_UNVERIFIED',tab_id=tab);errors+=1
    if errors>=3:rec['run_status']='STOPPED_REPEATED_UNVERIFIED_PAGES';break
    time.sleep(random.uniform(8,15)+(45 if i%25==0 else 0))   # human pace; longer rest every 25 pages
   if rec['run_status']=='RUNNING':rec['run_status']='QUEUE_PROCESSED'
  except KeyboardInterrupt:rec['run_status']='STOPPED_OWNER_INTERRUPT'
  except Exception as e:
   rec.update(run_status='STOPPED_ERROR',error=str(e)[:300]);print('ERROR',str(e)[:300],flush=True)
  finally:
   try:
    with locked(GUI):brave_page.close(tab,front)
   except BlockingIOError:rec['tab_cleanup']='GUI_LOCK_BUSY'
   rec['ended_at']=s.now();checkpoint()
 print('RUN_END',rec['run_status'],rec['outcomes'],flush=True)
 return rec,q
def finish(rec,q):
 def checkpoint():
  rec.update(last_update=s.now());atomic(RECEIPT,rec)
 # Never publish a stale snapshot over a new search (runs after the reader's locks are released).
 with closing(l.connect()) as c:
  current=c.execute("SELECT value FROM monitor_state WHERE name='current_search_run'").fetchone()[0]
 if not rec['outcomes'].get('ARCHIVED'):rec['report_refresh']='No new descriptions';checkpoint();return
 if current!=q['inventory_run']:
  rec['report_verified']=False;rec['report_refresh']='Inventory changed; retained per-property evidence without replacing new report';checkpoint();return
 p=subprocess.run([sys.executable,'twice_weekly/framework_bridge.py','review'],cwd=ROOT,capture_output=True,text=True,timeout=3000)
 rec['report_refresh']={'returncode':p.returncode,'output':p.stdout[-1000:],'error':p.stderr[-1000:]}
 # Refresh the agent-readable description files (fee statuses come from the review just run).
 try:
  import listing_description_files;rec['description_files']=listing_description_files.rebuild()
 except Exception as e:rec['description_files']=f'FAILED {e}'
 with closing(l.connect()) as c:
  rid=c.execute("SELECT value FROM monitor_state WHERE name='published_review_id'").fetchone()[0];m=json.load(open(ROOT/'reports/phone_page_data_current.json'))
  rec['review_id']=rid;rec['report_verified']=p.returncode==0 and rid==m['review'] and c.execute('pragma quick_check').fetchone()[0]=='ok' and not c.execute('pragma foreign_key_check').fetchall()
  rec['active_description_coverage']=dict(c.execute("SELECT status,count(*) FROM monitor_active_field_coverage WHERE run_at=? AND field='description' GROUP BY 1",(q['inventory_run'],)))
  b=ROOT/'backups'/('active_456_verified_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'));b.mkdir()
  with closing(sqlite3.connect(b/'listing_history.sqlite')) as dst:c.backup(dst);assert dst.execute('pragma quick_check').fetchone()[0]=='ok'
  (b/'listing_history.sqlite').chmod(0o600);rec['backup']=str(b);checkpoint()
 if MODE=='new':print('FINAL',rec['report_verified'],rec['active_description_coverage'],flush=True);return
 note='\n## Owner-directed description catch-up\n'+json.dumps({k:v for k,v in rec.items() if k!='results'},ensure_ascii=False)+'\n'
 for f in [ROOT/'PROPERTY_ARCHITECTURE_FINAL.md',ROOT/'MASTER_PROPERTY_RESEARCH.md',ROOT/'AGENTS.md',pathlib.Path.home()/'workspace/obsidian-vault/Engineering/NSW First Home Hunter - Current Research Handover.md']:
  with f.open('a') as fh:fh.write(note)
 print('FINAL',rec['report_verified'],rec['active_description_coverage'],flush=True)
if __name__=='__main__':
 assert header_status('Menu\nBuy\nSold on 13 Dec 2026\nProperty highlights')=='Sold on 13 Dec 2026'
 assert header_status('Menu\nBuy\n$950,000\nProperty highlights\nSold nearby') is None
 import argparse
 ap=argparse.ArgumentParser();ap.add_argument('--mode',choices=['catchup','new'],default='catchup');ap.add_argument('--queue-only',action='store_true');a_=ap.parse_args()
 MODE=a_.mode;QUEUE=ROOT/f'data/brave_description_{MODE}_queue.json';RECEIPT=ROOT/f'data/brave_description_{MODE}_current.json'
 inv=s.current_review()['inventory_run']
 resume=False
 if QUEUE.exists() and RECEIPT.exists():
  prev=json.load(RECEIPT.open());resume=prev.get('inventory_run')==inv and prev.get('run_status')!='QUEUE_PROCESSED' and json.load(QUEUE.open()).get('inventory_run')==inv
 if not resume:
  if RECEIPT.exists():RECEIPT.rename(RECEIPT.with_suffix('.prev.json'))
  q=build_queue(MODE);print('QUEUE',MODE,len(q['targets']),'homes to open',flush=True)
 else:print('RESUME',MODE,flush=True)
 if a_.queue_only:raise SystemExit(0)
 if not json.load(QUEUE.open())['targets']:print('RUN_END NOTHING_TO_READ',flush=True);raise SystemExit(0)
 import contextlib
 with contextlib.ExitStack() as st:
  st.enter_context(locked(LOCK));st.enter_context(locked(ROOT/'data/.weekly_refresh.lock'))
  if MODE=='catchup':st.enter_context(locked(ROOT/'data/search_twice_weekly/.twice_weekly.lock'))   # new mode runs inside the twice-weekly job, which holds it
  rq=run()
 if rq:finish(*rq)
