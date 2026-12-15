"""One-time owner-directed native Brave REA size review. No connector, no hidden API.
One working tab, sequential normal browsing. Commit each result and interpreted area.
Do not retry access challenges, guess title boundaries or promote ambiguous size clues.
"""
import argparse,json,re,time,datetime,sqlite3,subprocess,sys,collections
import listing_detail_cache as ldc
from pathlib import Path
from contextlib import closing
import property_size as s
from listing_facts import address_key
from twice_weekly import brave_page,rea_search
SOURCE='REA_NATIVE_BRAVE_SIZE'
UNITS=r'(?:m²|m2\b|sqm\b|sq\.?\s*m\b|square metres\b|square meters\b)'
NUM=r'([\d,]+(?:\.\d+)?)\s*'+UNITS
PAT=re.compile(NUM,re.I)
RECEIPT=s.ROOT/'data/brave_size_full_run_current.json'
QUEUE=s.ROOT/'data/brave_size_review_remaining_current.json'
def pending(c):
 checked={k for k, in c.execute("SELECT dwelling_key FROM monitor_size_source_attempts WHERE source IN ('REA_NATIVE_BRAVE_SIZE','REA_CACHED_FULL_PAGE_SIZE','OWNER_MANUAL_REA_SIZE')")}
 r=s.current_review()
 ds=[d for d in r['dossiers'].values() if s.assess(c,d['address'])['status']=='UNAVAILABLE' and address_key(d['address']) not in checked]
 return sorted(ds,key=lambda d:d['category']!='townhouse')
def atomic(p,d):
 tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(d,ensure_ascii=False,indent=2));tmp.replace(p)
def scope(d):
 return '/' in d['address'].split(',')[0] or d['category']=='townhouse' or str((d.get('market',{}).get('strata_plan') or {}).get('plan','')).startswith('SP')
def interpret(section,d):
 """Use only explicit feature labels, unambiguous title/internal descriptions, or a single header value.
Conflicting labels are not silently collapsed into one land/floor value."""
 found=[]; attached=scope(d)
 def put(field,v,basis):
  v=s.number(v)
  if not v:return
  # An individual attached dwelling's advertised land must not be inferred from large scheme area.
  if attached and field=='land' and v>600:return
  if field in ('floor','strata_lot') and v>600 and attached:return
  item=dict(field=field,value_m2=v,basis=basis)
  if item not in found:found.append(item)
 # Limit feature parsing to this listing's visible feature section.
 f=re.search(r'(?im)^\s*Property features\s*$',section)
 ft=section[f.end():] if f else ''
 for m in re.finditer(r'(?im)^\s*(Land size|Building size|Floor size|Floor area)\s*:\s*'+NUM+r'\s*$',ft):
  label=m[1].lower()
  field='land' if label=='land size' else 'floor'
  put(field,m[2],('REA labelled land size; individual title scope unverified' if field=='land' else 'REA labelled building/floor size; internal-only scope unverified'))
 # Explicit on-title area and internal area in description. Avoid treating a marketing "floorplan" as internal.
 desc=section[:f.start()] if f else section
 for m in re.finditer(r'(?i)'+NUM+r'\s*(?:\(?approx\.?\)?\s*)?(?:on title|on the title|on strata title|on strata plan)',desc):
  put('strata_lot' if attached else 'advertised_area',m[1],'Agent-reported area on title; plan not independently inspected')
 for m in re.finditer(r'(?i)'+NUM+r'\s*(?:\(?approx\.?\)?\s*)?(?:internal(?:ly)?\b|of internal living (?:area|space)\b)',desc):
  put('floor',m[1],'Agent-reported internal area; not surveyed')
 for m in re.finditer(r'(?i)\b(?:internal (?:living )?(?:area|size|space)|internal floor area)\s*[:–-]?\s*(?:approx\.?\s*|approximately\s*)?'+NUM,desc):
  put('floor',m[1],'Agent-reported internal area; not surveyed')
 for m in re.finditer(r'(?i)\b(?:total (?:area|size))\s*(?:of\s*)?[:–-]?\s*(?:approx\.?\s*|approximately\s*)?'+NUM,desc):
  put('advertised_area',m[1],'Agent-reported total area; components/title scope unspecified')
 # If the same number is described as total/title and building, it is not reliably internal.
 total={x['value_m2'] for x in found if x['field'] in ('advertised_area','strata_lot')}
 found=[x for x in found if not (x['field']=='floor' and x['value_m2'] in total and x['basis'].startswith('REA labelled'))]
 title={x['value_m2'] for x in found if x['field']=='strata_lot'}
 # REA sometimes labels internal or total strata size as land. Prefer explicit title or internal label.
 internal={x['value_m2'] for x in found if x['field']=='floor'}
 found=[x for x in found if not (attached and x['field']=='land' and x['value_m2'] in title|internal)]
 if not found:
  # Only an isolated header token, before the agent description, not room/yard dimensions.
  lines=[l.strip() for l in section.splitlines() if l.strip()][:35]
  vals={s.number(m[1]) for l in lines if (m:=re.fullmatch(NUM,l,re.I))}
  vals.discard(None)
  if len(vals)==1:
   v=next(iter(vals))
   if not attached or v<=600:put('advertised_area',v,'Isolated advertised header size; type unspecified')
 return found
def record(c,d,q,status,**extra):
 a=d['address'];v=dict(address=a,listing_id=q['listing_id'],url=q['url'],status=status,**extra)
 with c:
  c.execute('INSERT OR REPLACE INTO monitor_size_source_attempts VALUES(?,?,?,?,?)',(address_key(a),SOURCE,s.now(),status,json.dumps(v,ensure_ascii=False)))
  for x in extra.get('measurements',[]):
   s.add(c,a,x['field'],x['value_m2'],'REA native Brave individual listing',x['basis'],q['url'],s.now()[:10])
  s.store(c,a,s.assess(c,a))
 print('RESULT',json.dumps(v,ensure_ascii=False),flush=True)
 return v
def update_receipt(c,receipt):
 todo=pending(c)
 receipt['remaining_unattempted']=len(todo)
 receipt['status_counts']=dict(c.execute("select json_extract(payload,'$.size_availability'),count(*) from monitor_property_size group by 1"))
 receipt['last_update']=s.now()
 atomic(RECEIPT,receipt)
 atomic(QUEUE,[dict(address=d['address'],category=d['category'],campaigns=[dict(listing_id=q['listing_id'],url=q['url']) for q in d['campaigns']]) for d in todo])
def finalize(receipt):
 # Keep the report refresh deterministic, using the same current captured inventory; no new network research.
 p=subprocess.run([sys.executable,'hunter.py','review','--offline','--incremental','--input','data/search_twice_weekly/rea_search_batch_20261213.json'],cwd=s.ROOT,capture_output=True,text=True,timeout=180)
 receipt['report_refresh']={'returncode':p.returncode,'output':p.stdout[-1500:],'error':p.stderr[-1000:]}
 print('REPORT_REFRESH',p.returncode,p.stdout[-700:],flush=True)
 with closing(s.connect()) as c:
  rid=c.execute("SELECT value FROM monitor_state WHERE name='published_review_id'").fetchone()[0]
  m=json.load(open(s.ROOT/'reports/phone_page_data_current.json'));integrity=c.execute('pragma quick_check').fetchone()[0]
  receipt.update(review_id=rid,db_integrity=integrity,report_verified=p.returncode==0 and m['review']==rid and integrity=='ok')
  b=s.ROOT/'backups'/('brave_full_area_verified_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'));b.mkdir()
  with closing(sqlite3.connect(b/'listing_history.sqlite')) as dst:c.backup(dst);assert dst.execute('pragma quick_check').fetchone()[0]=='ok'
  (b/'listing_history.sqlite').chmod(0o600);receipt['backup']=str(b)
  update_receipt(c,receipt)
  with c:c.execute('INSERT OR REPLACE INTO monitor_size_research_receipts VALUES(?,?,?)',('REA_BRAVE_FULL_AREA_'+receipt['started_at'],s.now()[:10],json.dumps(receipt)))
  note="\n## Full remaining owner-directed Brave size review\n"+json.dumps({k:v for k,v in receipt.items() if k!='results'},ensure_ascii=False)+"\n"
  for f in [s.ROOT/'PROPERTY_ARCHITECTURE_FINAL.md',s.ROOT/'MASTER_PROPERTY_RESEARCH.md',s.ROOT/'AGENTS.md',Path.home()/'workspace/obsidian-vault/Engineering/NSW First Home Hunter - Current Research Handover.md']:
   with f.open('a') as o:o.write(note)
def run(cap):
 with closing(s.connect()) as c:
  todo=pending(c);todo=todo if cap is None else todo[:cap]
  if RECEIPT.exists():
   old=json.loads(RECEIPT.read_text())
  else:old={}
  if old.get('run_status')=='PAUSED_FOR_DESCRIPTION_CAPTURE':
   receipt=old;receipt['run_status']='RUNNING';receipt['resumed_at']=s.now();receipt['description_capture_enabled']=True;receipt.pop('ended_at',None);receipt.pop('outcomes',None)
  else:
   receipt=dict(started_at=s.now(),requested=len(todo),method='One native Brave tab, no connector, no hidden API',results=[],run_status='RUNNING',description_capture_enabled=True)
  update_receipt(c,receipt)
  print('FULL_QUEUE',len(todo),flush=True)
  tab=0;front=brave_page.front_app();consecutive_errors=0
  try:
   for i,d in enumerate(todo,1):
    q=d['campaigns'][0];a=d['address'];print('OPEN',i,'/',len(todo),a,flush=True)
    try:tab,t,_=brave_page.read(q['url'],tab,quick=True)
    except Exception as e:
     receipt['results'].append(record(c,d,q,'BROWSER_ERROR',reason=str(e)[:180]))
     receipt['run_status']='STOPPED_BROWSER_ERROR';break
    if any(w in t.lower() for w in rea_search.BLOCK_WORDS):
     receipt['results'].append(record(c,d,q,'ACCESS_BLOCKED'))
     receipt['run_status']='STOPPED_ACCESS_CHALLENGE';break
    lines=[l.strip() for l in t.splitlines() if l.strip()]
    street,_,sub=a.partition(',');head=' '.join(lines[:35])
    if len(t)<500 or address_key(street) not in address_key(head) or address_key(sub) not in address_key(head):
     rec=record(c,d,q,'IDENTITY_OR_PAGE_UNVERIFIED',visible_chars=len(t),tab_id=tab);consecutive_errors+=1
    else:
     end=re.search(r'(?im)^\s*(?:nbn® availability|Explore this property|Nearby schools|Property history|Similar properties|More properties from)\s*$',t)
     section=t[:end.start()] if end else t[:12000]
     clues=[]
     for m in PAT.finditer(section):
      start=max(section.rfind('\n',0,m.start()),m.start()-90);stop=min(section.find('\n',m.end()) if '\n' in section[m.end():] else len(section),m.end()+110)
      clues.append(section[start:stop].strip())
     features='property features' in section.lower()
     desc='read more' in section.lower() or 'was this helpful' in section.lower()
     archived=ldc.capture_visible(a,q['listing_id'],q['url'],t)
     if archived:
      with closing(ldc.connect()) as dc,dc:ldc.summarize(dc,d)
     values=interpret(section,d) if features or desc else []
     status='SIZE_CONFIRMED' if values else 'SIZE_CLUE_PENDING_REVIEW' if clues and (features or desc) else 'NO_SIZE_VISIBLE' if features or desc else 'PAGE_SECTION_UNVERIFIED'
     rec=record(c,d,q,status,clues=clues[:12],measurements=values,description_visible=desc,features_visible=features,tab_id=tab,description_archived=archived)
     consecutive_errors=consecutive_errors+1 if status=='PAGE_SECTION_UNVERIFIED' else 0
    receipt['results'].append(rec);update_receipt(c,receipt)
    if consecutive_errors>=3:receipt['run_status']='STOPPED_REPEATED_UNVERIFIED_PAGES';break
    time.sleep(5)
   if receipt['run_status']=='RUNNING':receipt['run_status']='QUEUE_PROCESSED'
  except KeyboardInterrupt:
   receipt['run_status']='PAUSED_FOR_DESCRIPTION_CAPTURE'
  except Exception as e:
   receipt.update(run_status='STOPPED_ERROR',error=str(e)[:300]);print('STOP',str(e)[:300],flush=True)
  finally:
   brave_page.close(tab,front)
   receipt['ended_at']=s.now()
   receipt['outcomes']=dict(collections.Counter(x['status'] for x in receipt['results']))
   update_receipt(c,receipt)
   print('RUN_END',receipt['run_status'],receipt['outcomes'],'unattempted',receipt['remaining_unattempted'],flush=True)
 if receipt['run_status']!='PAUSED_FOR_DESCRIPTION_CAPTURE':finalize(receipt)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--cap',type=int);a=p.parse_args();run(a.cap)
