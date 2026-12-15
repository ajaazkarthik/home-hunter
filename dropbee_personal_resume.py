"""One-time personal property comparison. Only exact target addresses; no raw page archive.
Native visible Brave, one suburb request then a >=60-second cooldown; never bypass blocks.
Existing REA observations remain authoritative. Card prices are not original listing prices.
"""
import argparse, collections, datetime as dt, fcntl, hashlib, json, pathlib, re, sqlite3, subprocess, time, os
from decimal import Decimal
from listing_facts import address_key
from twice_weekly import brave_page as b
from free_provider_review import GUIDED_PRICE_STATUS
from price_movement import persist_current
ROOT=pathlib.Path(__file__).resolve().parent
QUEUE=ROOT/'reports/dropbee_active_suburb_resume_20261214.json'
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
STATUS=ROOT/'reports/dropbee_one_time_status_20261214.json'
LOCK=ROOT/'reports/.dropbee_one_time.lock'
def now():return dt.datetime.now().astimezone().isoformat()
def save(path,obj):
 p=path.with_suffix(path.suffix+'.tmp')
 p.write_text(json.dumps(obj,indent=2,ensure_ascii=False));p.replace(path)
def log(*a):print(now(),*a,flush=True)
def amount(s):
 m=re.fullmatch(r'\$([\d,.]+)([KM])?',s.strip(),re.I)
 if not m:return None
 n=Decimal(m[1].replace(',',''))*{'K':1000,'M':1000000,None:1}[m[2].upper() if m[2] else None]
 return int(n) if n==int(n) and 25000<=n<=50000000 else None
def parse_card(lines):
 lines=[x.strip() for x in lines]
 for i,x in enumerate(lines):
  if not re.fullmatch(r'[+-]\$[\d,.]+[KM]?',x,re.I):continue
  if i<2 or i+3>=len(lines) or lines[i-2].casefold()!='source' or not re.fullmatch(r'(?:\d+\s*(?:d|w|mo|h|m|y)|today|yesterday)\s*(?:ago)?',lines[i-1],re.I):continue
  old,new=amount(lines[i+1]),amount(lines[i+2])
  pct=re.fullmatch(r'([\d.]+)%',lines[i+3])
  if not old or not new or not pct or old==new:continue
  sign=1 if new>old else -1
  if x[0]!=('+' if sign==1 else '-'):continue
  displayed=amount(x[1:])
  if displayed is None or abs(displayed-abs(new-old))>max(1000,displayed*.01):continue
  if abs(abs((new-old)/old*100)-float(pct[1]))>.2:continue
  return dict(earlier_observed_price=old,provider_current_price=new,reduction_aud=old-new,reduction_pct=100*(old-new)/old,relative_event_age=lines[i-1] if i else None)
 return None
def recalc(q):
 for s in q['groups']:
  s['matched']=sum(a['status'] in ('MATCHED_EXISTING','MATCHED_NEW_DATED_HISTORY','MATCHED_NEW_UNDATED_CARD') for a in s['addresses'])
  s['pending_unchecked']=sum(a['status']=='NO_RECORDED_SUBURB_CHECK' for a in s['addresses'])
  s['checked_unmatched']=sum(a['status'] in ('CHECKED_VISIBLE_PAGE_UNMATCHED','NOT_MATCHED_IN_REPORTED_SUBURB_CHECK') for a in s['addresses'])
 q['groups'].sort(key=lambda s:(-s['pending_unchecked'],s['suburb']))
 q['counts']={x:sum(s[x] for s in q['groups']) for x in ('total','matched','pending_unchecked','checked_unmatched')}
 q['counts']['requires_verification']=sum(a['status']=='MATCH_REQUIRES_PRICE_VERIFICATION' for s in q['groups'] for a in s['addresses'])
 q['last_updated']=now()
 assert sum(q['counts'][k] for k in ('matched','pending_unchecked','checked_unmatched','requires_verification'))==q['counts']['total']
def put(c,q,s,a,facts,source):
 k=a['dwelling_key'];run=q['inventory_run']
 r=c.execute('select status,address from monitor_active_research_scope where run_at=? and dwelling_key=?',(run,k)).fetchone()
 if not r or r[0]!='OBSERVED_FOR_SALE_UNCONFIRMED':raise RuntimeError('active identity changed')
 prior=c.execute("select 1 from monitor_supplementary_provider_evidence where dwelling_key=? and provider='DropBee' limit 1",(k,)).fetchone()
 if prior:
  a['status']='MATCHED_EXISTING';return False
 review=c.execute("select value from monitor_state where name='inventory_review_id'").fetchone()[0]
 g=c.execute('select guide_low,guide_high from monitor_dossiers where review_id=? and dwelling_key=?',(review,k)).fetchone()
 lo,hi=g if g else (None,None)
 price=facts['provider_current_price'];date=now()[:10]
 summary={**facts,'first_listed_price':None,'first_listed_date':None,'basis':'visible suburb card; earlier versus later advertised price, not verified first listing price','price_history':[],'note':'Relative age is not an exact event date. Historical cut/rise counts unknown. No inference before 24 Nov.'}
 payload=dict(provider='DropBee',address=r[1],matched_address=r[1],observed_on=date,source=source,status=GUIDED_PRICE_STATUS,summary=summary,provenance='Owner-directed one-time personal comparison of exact active address on public suburb page in native Brave; only factual prices retained, not an original listing timeline or agent-confirmed price.',match_state=r[0],inventory_run=run,latest_rea_guide_low=lo,latest_rea_guide_high=hi,rea_comparison='NO_CURRENT_REA_NUMERIC_GUIDE' if lo is None or hi is None else 'WITHIN_LATEST_REA_GUIDE' if lo<=price<=hi else 'DIFFERS_FROM_LATEST_REA_GUIDE')
 raw=json.dumps(payload,sort_keys=True,ensure_ascii=False);sig=hashlib.sha256((k+raw).encode()).hexdigest()
 c.execute('insert or ignore into monitor_supplementary_provider_evidence values(?,?,?,?,?,?,?)',(sig,k,'DropBee',date,source,GUIDED_PRICE_STATUS,raw))
 c.execute('insert or replace into monitor_active_field_coverage values(?,?,?,?,?)',(run,k,'dropbee_reported_price_history',GUIDED_PRICE_STATUS,raw))
 a.update(status='MATCHED_NEW_UNDATED_CARD',source=source)
 log('MATCH',a['address'],facts['earlier_observed_price'],price,round(facts['reduction_pct'],2))
 return True
def coverage(c,q,s):
 for a in s['addresses']:
  v={'address':a['address'],'suburb':s['suburb'],'status':a['status'],'source':s.get('latest_guided_check',{}).get('source'),'checked_at':s.get('latest_guided_check',{}).get('checked_at'),'note':'Unmatched only means no exact visible card, not no historical change.'}
  c.execute('insert or replace into monitor_active_field_coverage values(?,?,?,?,?)',(q['inventory_run'],a['dwelling_key'],'dropbee_historical_backfill_check',a['status'],json.dumps(v)))
def import_saved(c,q):
 count=0
 for s in q['groups']:
  check=s.get('latest_guided_check',{})
  cards={x['address']:x['lines'] for x in check.get('matched_card_evidence',[])}
  for a in s['addresses']:
   if a['dwelling_key']=='251 shepherd st st marys' and a['status']=='MATCHED_NEW_DATED_HISTORY':
    a.update(status='MATCHED_NEW_UNDATED_CARD',source='https://www.dropbee.au/nsw/st-marys-2760')
   if a['status']=='MATCH_REQUIRES_PRICE_VERIFICATION' and a['address'] in cards:
    f=parse_card(cards[a['address']])
    if f:count+=put(c,q,s,a,f,check['source'])
  coverage(c,q,s)
 if count:persist_current(c)
 return count
def run_page(url):
 script=b.OPEN_OR_GO.replace('https://www.realestate.com.au/" then error "REA_ORIGIN_CHANGED','https://www.dropbee.au/" then error "DROPBEE_ORIGIN_CHANGED')
 app=b.front_app();tid=0
 try:
  result=subprocess.run(['/usr/bin/osascript','-',url,'0','12','0'],input=script,text=True,capture_output=True,timeout=45)
  if result.returncode:raise RuntimeError(result.stderr[-300:])
  head,_,rest=result.stdout.partition('\n');tid=int(head.split()[0]);txt,_,html=rest.partition('\n<<<HTML_COPY>>>\n')
  return txt,html
 finally:
  if tid:subprocess.run(['/usr/bin/osascript','-',str(tid)],input=b.CLOSE.replace('https://www.realestate.com.au/','https://www.dropbee.au/'),text=True,capture_output=True,timeout=15)
  if app and app!='Brave Browser':subprocess.run(['/usr/bin/osascript','-',app],input=b.FRONT,text=True,capture_output=True,timeout=10)
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--limit',type=int,default=0);ap.add_argument('--import-only',action='store_true');args=ap.parse_args()
 with LOCK.open('a') as lock:
  fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  q=json.loads(QUEUE.read_text());c=sqlite3.connect(DB,timeout=30)
  assert c.execute("select value from monitor_state where name='current_search_run'").fetchone()[0]==q['inventory_run']
  with c:n=import_saved(c,q)
  recalc(q);save(QUEUE,q);log('IMPORTED_SAVED',n,q['counts'])
  if args.import_only:return
  raise SystemExit('Paused by owner: suburb-card-only bulk mode retired; use exact matched-property guided timeline review instead.')
  pc=collections.defaultdict(set)
  for r in json.loads((ROOT/'data/suburb_discovery_universe.json').read_text())['rows']:
   if r.get('postcode'):pc[r['suburb'].casefold()].add(str(r['postcode']))
  already={r['suburb'].casefold() for r in json.loads((ROOT/'data/dropbee_first_listed_2026-12-14.json').read_text())['checked_suburbs']}
  todo=[s for s in q['groups'] if s['pending_unchecked'] and s['suburb'].casefold() not in already and not s.get('latest_guided_check')]
  todo.sort(key=lambda s:(-s['pending_unchecked'],s['suburb']))
  last=max((dt.datetime.fromisoformat(s['latest_guided_check']['checked_at']).timestamp() for s in q['groups'] if s.get('latest_guided_check',{}).get('checked_at')),default=0)
  st={'pid':os.getpid(),'state':'RUNNING','started_at':now(),'initial_pending_suburbs':len(todo),'completed_suburbs':0,'new_matches':n,'counts':q['counts']}
  save(STATUS,st)
  try:
   for s in todo[:args.limit or None]:
    sub=s['suburb']
    if len(pc[sub.casefold()])!=1:raise RuntimeError('postcode not unique: '+sub)
    postcode=next(iter(pc[sub.casefold()]))
    slug=re.sub(r'[^a-z0-9]+','-',sub.casefold()).strip('-')
    url='https://www.dropbee.au/nsw/'+slug+'-'+postcode
    if c.execute("select value from monitor_state where name='current_search_run'").fetchone()[0]!=q['inventory_run']:raise RuntimeError('inventory changed; stop and reconcile')
    delay=max(0,60-(time.time()-last))
    if delay:log('COOLDOWN',round(delay));time.sleep(delay)
    started=now();log('REQUEST',sub,url)
    txt,html=run_page(url);last=time.time();checked=now()
    if re.search(r'(?im)^\s*(429|too many requests|access denied|verify you are human|captcha|just a moment|rate limit exceeded)\b',txt):raise RuntimeError('provider block or rate limit; no retry')
    if len(txt)<700 or not re.search(re.escape(sub)+r'\s+(?:NSW\s+)?'+postcode,txt,re.I) or not re.search(r'homes got cheaper|price drops|asking price reductions|price changes|no homes got cheaper',txt,re.I):raise RuntimeError('unqualified suburb page: '+sub)
    lines=txt.splitlines();targets={address_key(a['address']):a for a in s['addresses'] if a['status']=='NO_RECORDED_SUBURB_CHECK'}
    hits=collections.defaultdict(list)
    for i,line in enumerate(lines):
     k=address_key(line)
     if k in targets:
      f=parse_card(lines[i+1:i+16])
      if f:
       marker=lines[i-1].strip() if i else ''
       if re.fullmatch(r'\d+X',marker,re.I):f['reported_movement_badge']=marker
       # Only use links observed on the visible page; treat slug matches as candidates until detail identity is checked.
       slug=re.sub(r'[^a-z0-9]+','-',line.casefold()).strip('-')
       prefix='https://www.dropbee.au/p/'+slug+'-'
       links={x for x in re.findall(r'href="([^"]+)"',html) if x.startswith(prefix)}
       if len(links)==1:f['candidate_property_url']=next(iter(links))
       hits[k].append(f)
      else:hits[k]
    added=0
    with c:
     for k,a in targets.items():
      facts=hits.get(k)
      if facts and all(f==facts[0] for f in facts):added+=put(c,q,s,a,facts[0],url)
      elif k in hits:a['status']='MATCH_REQUIRES_PRICE_VERIFICATION'
      else:a['status']='CHECKED_VISIBLE_PAGE_UNMATCHED'
     s['latest_guided_check']={'source':url,'request_started_at':started,'checked_at':checked,'status':'VISIBLE_SUBURB_PAGE_CHECKED','new_exact_matches':added,'note':'Personal factual comparison, no raw page retained; not complete listing coverage.'}
     coverage(c,q,s)
     if added:persist_current(c)
    recalc(q);save(QUEUE,q);st.update(completed_suburbs=st['completed_suburbs']+1,new_matches=st['new_matches']+added,counts=q['counts'],last_suburb=sub,last_checked_at=checked);save(STATUS,st)
    log('COMPLETE',sub,added,q['counts'])
   st['state']='QUEUE_PROCESSED' if not q['counts']['pending_unchecked'] else 'PARTIAL'
  except BaseException as e:
   st.update(state='STOPPED',error=repr(e));raise
  finally:
   st.update(finished_at=now(),counts=q['counts']);save(STATUS,st);log('FINAL',st)
if __name__=='__main__':main()
