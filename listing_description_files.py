"""Agent-readable copies of stored REA listing descriptions.

Source of truth stays the SQLite tables monitor_listing_detail_captures and
monitor_listing_text_documents. This module mirrors them as plain files so an
agent (LLM) can read one home without SQL:

  data/listing_descriptions/README.md           how to use the folder
  data/listing_descriptions/index.jsonl         one line per home
  data/listing_descriptions/homes/<slug>.md     front matter + descriptions, newest first
  data/listing_descriptions/pages/<slug>.txt    latest full visible page text (main listing section)

listing_detail_cache.archive() calls write_home() after every capture, so every
reader (twice-weekly new-home step, catch-up, local imports) keeps the files
current. Run `python3 listing_description_files.py` to rebuild everything.
No external calls.
"""
import gzip,json,os,pathlib,re,sqlite3,tempfile
from contextlib import closing
ROOT=pathlib.Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
OUT=ROOT/'data/listing_descriptions'
HOMES=OUT/'homes';PAGES=OUT/'pages';INDEX=OUT/'index.jsonl'
FIELDS=('strata','council_rates','water_rates')
README="""# Listing descriptions for agents

Read this folder before opening any REA listing page. Every description already
copied from realestate.com.au is here, so a home is never re-read for its text.

- `index.jsonl`: one JSON object per home (dwelling_key, address, suburb, file,
  page_file, latest listing_id, url, captured_at, coverage, source, number of
  captures, description length, and agent-reported strata/council/water status).
- `homes/<slug>.md`: front matter, then each distinct description newest first,
  with the fee lines parsed from it. Read the newest block for the current campaign.
- `pages/<slug>.txt`: the latest copied main listing section in full (features,
  inspection notes, agent text). Use it when the description alone is not enough.

Coverage values: VISIBLE_MAIN_LISTING = full visible listing text; EXCERPT_ONLY or
PARTIAL_VISIBLE = only part of the text, so absence of a fact proves nothing.
Fee amounts are what the agent wrote; they are not verified bills.

Source of truth: data/search_twice_weekly/listing_history.sqlite
(monitor_listing_detail_captures, monitor_listing_text_documents,
monitor_listing_fee_observations, monitor_property_fee_summary). These files are
rewritten automatically by listing_detail_cache.archive() after every capture.
Rebuild all: `/opt/homebrew/bin/python3 listing_description_files.py`.
"""
def slug(key):
 return re.sub(r'[^a-z0-9]+','-',str(key).casefold()).strip('-') or 'unknown'
def _atomic(path,text):
 path.parent.mkdir(parents=True,exist_ok=True)
 fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.'+path.name,suffix='.tmp')
 with os.fdopen(fd,'w',encoding='utf-8') as f:f.write(text)
 os.replace(tmp,path)
def _q(v):return json.dumps(v,ensure_ascii=False)
def _rows(c,key):
 return c.execute('SELECT capture_id,listing_id,address,url,captured_at,coverage,source,document_digest,description FROM monitor_listing_detail_captures WHERE dwelling_key=? ORDER BY captured_at DESC,length(description) DESC',(key,)).fetchall()
def _fees(c,key):
 out={}
 for f,status,amt,period,annual in c.execute('SELECT field,status,amount_aud,period,annual_aud FROM monitor_property_fee_summary WHERE dwelling_key=?',(key,)):
  out[f]=dict(status=status,amount_aud=amt,period=period,annual_aud=annual)
 return out
def _home(c,key):
 rows=_rows(c,key)
 if not rows:return None
 latest=rows[0];addr=latest[2];suburb=addr.rsplit(',',1)[-1].strip() if ',' in addr else ''
 s=slug(key);fees=_fees(c,key)
 # Distinct descriptions only, newest first; keep the full-text capture over an excerpt.
 seen=set();blocks=[]
 for r in rows:
  text=(r[8] or '').strip()
  sig=re.sub(r'\s+',' ',text).casefold()
  if not text or sig in seen:continue
  seen.add(sig)
  obs=c.execute('SELECT field,amount_aud,period,scope,evidence FROM monitor_listing_fee_observations WHERE capture_id=? ORDER BY field',(r[0],)).fetchall()
  blocks.append((r,text,obs))
 head=['---',f'dwelling_key: {_q(key)}',f'address: {_q(addr)}',f'suburb: {_q(suburb)}',f'latest_listing_id: {_q(latest[1])}',f'url: {_q(latest[3])}',f'captured_at: {_q(latest[4])}',f'coverage: {_q(latest[5])}',f'source: {_q(latest[6])}',f'captures: {len(rows)}',f'page_file: {_q("pages/"+s+".txt")}']
 for f in FIELDS:
  v=fees.get(f)
  if v:head.append(f'{f}: {_q(v)}')
 head+=['---','',f'# {addr}','']
 body=[]
 for i,(r,text,obs) in enumerate(blocks):
  body.append(f'## {"Latest description" if i==0 else "Earlier description"} (listing {r[1]}, copied {r[4]}, {r[5]}, {r[6]})')
  body.append(f'URL: {r[3]}');body.append('');body.append(text);body.append('')
  if obs:
   body.append('Fee lines found in this text (agent-reported):')
   for f,amt,period,scope,ev in obs:body.append(f'- {f}: ${amt:,.2f} {period.lower()} ({scope}) "{ev}"')
   body.append('')
 _atomic(HOMES/f'{s}.md','\n'.join(head+body))
 doc=c.execute('SELECT text_gzip FROM monitor_listing_text_documents WHERE digest=?',(latest[7],)).fetchone()
 if doc:_atomic(PAGES/f'{s}.txt',f'{addr}\nlisting {latest[1]} | {latest[3]} | copied {latest[4]} | {latest[5]}\n\n'+gzip.decompress(doc[0]).decode('utf-8','replace'))
 return dict(dwelling_key=key,address=addr,suburb=suburb,file=f'homes/{s}.md',page_file=f'pages/{s}.txt' if doc else None,latest_listing_id=latest[1],url=latest[3],captured_at=latest[4],coverage=latest[5],source=latest[6],captures=len(rows),distinct_descriptions=len(blocks),description_chars=len(blocks[0][1]) if blocks else 0,fees={f:fees[f]['status'] for f in FIELDS if f in fees})
def _write_index(c):
 keys=[k for (k,) in c.execute('SELECT DISTINCT dwelling_key FROM monitor_listing_detail_captures ORDER BY dwelling_key')]
 lines=[]
 for k in keys:
  r=_rows(c,k)[0];s=slug(k);fees=_fees(c,k)
  n=c.execute('SELECT count(*) FROM monitor_listing_detail_captures WHERE dwelling_key=?',(k,)).fetchone()[0]
  addr=r[2]
  lines.append(json.dumps(dict(dwelling_key=k,address=addr,suburb=addr.rsplit(',',1)[-1].strip() if ',' in addr else '',file=f'homes/{s}.md',page_file=f'pages/{s}.txt',latest_listing_id=r[1],url=r[3],captured_at=r[4],coverage=r[5],source=r[6],captures=n,description_chars=len((r[8] or '').strip()),fees={f:fees[f]['status'] for f in FIELDS if f in fees}),ensure_ascii=False))
 _atomic(INDEX,'\n'.join(lines)+'\n');_atomic(OUT/'README.md',README)
 return len(lines)
def write_home(c,key):
 """Rewrite one home's files and the index from connection c (sees its uncommitted rows)."""
 try:
  _home(c,key);_write_index(c)
 except Exception as e:  # files are a mirror; never break a capture over them
  print('LISTING_DESCRIPTION_FILES_WARN',key,type(e).__name__,e)
def rebuild():
 with closing(sqlite3.connect(DB,timeout=30)) as c:
  c.execute('PRAGMA busy_timeout=30000')
  keys=[k for (k,) in c.execute('SELECT DISTINCT dwelling_key FROM monitor_listing_detail_captures')]
  slugs={}
  for k in keys:slugs.setdefault(slug(k),[]).append(k)
  clash={s:v for s,v in slugs.items() if len(v)>1}
  if clash:raise SystemExit(f'SLUG_CLASH {clash}')
  for k in keys:_home(c,k)
  n=_write_index(c)
  # Remove files for homes no longer in the DB (none expected; captures are never deleted).
  want={slug(k) for k in keys}
  for folder,ext in ((HOMES,'.md'),(PAGES,'.txt')):
   for p in folder.glob('*'+ext):
    if p.stem not in want:p.unlink()
  caps=c.execute('select count(*) from monitor_listing_detail_captures').fetchone()[0]
  r=dict(homes=n,captures=caps,home_files=len(list(HOMES.glob('*.md'))),page_files=len(list(PAGES.glob('*.txt'))),folder=str(OUT));print(json.dumps(r));return r
if __name__=='__main__':rebuild()
