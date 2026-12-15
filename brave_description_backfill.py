"""Owner-requested 56 earlier size-only visits, one native Brave working tab.
Capture only visible main listing text, exact campaign and address, no connector.
Persist each outcome; stop on access challenges; never mark missing fees zero.
"""
import collections,datetime,fcntl,json,pathlib,sqlite3,subprocess,sys,time
from contextlib import closing
import property_size as s
import listing_detail_cache as l
import official_outgoings as o
from listing_facts import address_key,link_key
from twice_weekly import brave_page,rea_search
from brave_size_review import atomic,interpret
ROOT=s.ROOT
RECEIPT=ROOT/'data/brave_description_56_current.json'
ORIGINAL=ROOT/'data/brave_size_full_run_current.json'
LOCK=ROOT/'data/brave_description_56.lock'
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_listing_description_attempts(
listing_id TEXT NOT NULL,dwelling_key TEXT NOT NULL,checked_at TEXT NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL,
PRIMARY KEY(listing_id,dwelling_key,checked_at));"""
def run():
 orig=json.load(ORIGINAL.open())
 targets=orig['results'][:orig['pre_upgrade_results']]
 assert len(targets)==56 and len({x['listing_id'] for x in targets})==56
 review=s.current_review();ds={address_key(d['address']):d for d in review['dossiers'].values()}
 rec=dict(started_at=s.now(),requested=len(targets),run_status='RUNNING',results=[],source_run=orig['started_at'],method='One reusable native Brave tab, visible text archive, cache-first')
 if RECEIPT.exists():
  previous=json.load(RECEIPT.open())
  if previous.get('source_run')==orig['started_at'] and previous.get('run_status')=='QUEUE_PROCESSED':
   print('Already finished',flush=True);return
  if previous.get('source_run')==orig['started_at'] and previous.get('results'):
   rec=previous;rec.update(run_status='RUNNING',resumed_at=s.now())
 completed={x['listing_id'] for x in rec['results']}
 def checkpoint():
  rec['last_update']=s.now();rec['outcomes']=dict(collections.Counter(x['status'] for x in rec['results']));rec['remaining_unattempted']=len(targets)-len({x['listing_id'] for x in rec['results']});atomic(RECEIPT,rec)
 def save(c,x,status,**kw):
  v=dict(address=x['address'],listing_id=x['listing_id'],url=x['url'],checked_at=s.now(),status=status,**kw)
  with c:c.execute('INSERT OR REPLACE INTO monitor_listing_description_attempts VALUES(?,?,?,?,?)',(x['listing_id'],address_key(x['address']),v['checked_at'],status,json.dumps(v,ensure_ascii=False)))
  rec['results'].append(v);checkpoint();print('RESULT',json.dumps(v,ensure_ascii=False),flush=True)
 with closing(l.connect()) as c:
  c.executescript(SCHEMA)
  checkpoint();tab=0;front=brave_page.front_app();errors=0
  try:
   for i,x in enumerate(targets,1):
    if x['listing_id'] in completed:continue
    d=ds.get(address_key(x['address']))
    if not d or not any(str(q['listing_id'])==x['listing_id'] and link_key(q['url'])==link_key(x['url']) for q in d.get('campaigns',[])):
     save(c,x,'IDENTITY_UNVERIFIED');continue
    with c:l.import_local(c,d)
    existing=c.execute("SELECT capture_id FROM monitor_listing_detail_captures WHERE listing_id=? AND dwelling_key=? AND coverage='VISIBLE_MAIN_LISTING'",(x['listing_id'],address_key(x['address']))).fetchone()
    if existing:
     with c:l.summarize(c,d)
     save(c,x,'ALREADY_ARCHIVED');continue
    print('OPEN',i,'/',len(targets),x['address'],flush=True)
    try:tab,t,_=brave_page.read(x['url'],tab,quick=True)
    except Exception as e:
     save(c,x,'BROWSER_ERROR',reason=str(e)[:180]);rec['run_status']='STOPPED_BROWSER_ERROR';break
    if any(w in t.lower() for w in rea_search.BLOCK_WORDS):
     save(c,x,'ACCESS_BLOCKED');rec['run_status']='STOPPED_ACCESS_CHALLENGE';break
    if not l.visible_match(t,x['address']):
     save(c,x,'IDENTITY_OR_PAGE_UNVERIFIED',visible_chars=len(t),tab_id=tab);errors+=1
    else:
     section=l.main_section(t)
     if not any(w in section.lower() for w in ('property features','read more','was this helpful')):
      save(c,x,'PAGE_SECTION_UNVERIFIED',tab_id=tab);errors+=1
     elif l.capture_visible(x['address'],x['listing_id'],x['url'],t):
      with c:
       fees=l.summarize(c,d)
      # Use the same captured text; no extra lookup. Add only clearly classified new evidence,
      # retaining previous measurements and conflict checks.
      vals=interpret(section,d)
      with closing(s.connect()) as sc,sc:
       for v in vals:
        s.add(sc,d['address'],v['field'],v['value_m2'],'REA native Brave individual listing',v['basis'],x['url'],s.now()[:10])
       s.store(sc,d['address'],s.assess(sc,d['address']))
      o.estimate(d,fees)
      save(c,x,'ARCHIVED',tab_id=tab,fee_status={f:fees[f]['status'] for f in l.FIELDS},measurements=vals)
      errors=0
     else:
      save(c,x,'CAPTURE_UNVERIFIED',tab_id=tab);errors+=1
    if errors>=3:rec['run_status']='STOPPED_REPEATED_UNVERIFIED_PAGES';break
    time.sleep(5)
   if rec['run_status']=='RUNNING':rec['run_status']='QUEUE_PROCESSED'
  except Exception as e:
   rec.update(run_status='STOPPED_ERROR',error=str(e)[:250]);print('ERROR',str(e)[:250],flush=True)
  finally:
   brave_page.close(tab,front);rec['ended_at']=s.now();checkpoint()
 print('RUN_END',rec['run_status'],rec['outcomes'],flush=True)
 p=subprocess.run([sys.executable,'hunter.py','review','--offline','--incremental','--input','data/search_twice_weekly/rea_search_batch_20261213.json'],cwd=ROOT,capture_output=True,text=True,timeout=180)
 rec['report_refresh']={'returncode':p.returncode,'output':p.stdout[-1000:],'error':p.stderr[-1000:]}
 with closing(l.connect()) as c:
  rid=c.execute("SELECT value FROM monitor_state WHERE name='published_review_id'").fetchone()[0]
  m=json.load(open(ROOT/'reports/phone_page_data_current.json'))
  rec['review_id']=rid;rec['report_verified']=p.returncode==0 and rid==m['review'] and len(m['rows'])==775 and c.execute('pragma quick_check').fetchone()[0]=='ok' and not c.execute('pragma foreign_key_check').fetchall()
  rec['description_coverage']=dict(c.execute('SELECT description_status,count(*) FROM monitor_listing_detail_coverage GROUP BY 1'))
  rec['fee_counts']=list(c.execute('SELECT field,status,count(*) FROM monitor_property_fee_summary GROUP BY 1,2'))
  b=ROOT/'backups'/('description_56_verified_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'));b.mkdir()
  with closing(sqlite3.connect(b/'listing_history.sqlite')) as dst:c.backup(dst);assert dst.execute('pragma quick_check').fetchone()[0]=='ok'
  (b/'listing_history.sqlite').chmod(0o600);rec['backup']=str(b)
  checkpoint()
  note='\n## Owner-requested 56 description-only backfill\n'+json.dumps({k:v for k,v in rec.items() if k!='results'},ensure_ascii=False)+'\n'
  for f in [ROOT/'PROPERTY_ARCHITECTURE_FINAL.md',ROOT/'MASTER_PROPERTY_RESEARCH.md',ROOT/'AGENTS.md',pathlib.Path.home()/'workspace/obsidian-vault/Engineering/NSW First Home Hunter - Current Research Handover.md']:
   with f.open('a') as fh:fh.write(note)
 print('FINAL',rec['report_verified'],rec['description_coverage'],flush=True)
if __name__=='__main__':
 with LOCK.open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB);run()
