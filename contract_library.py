"""Private, exact-dwelling contract archive. Original PDFs are immutable, deduplicated by SHA256.
Local PDFKit extraction is page-indexed; missing text is never represented as legal clearance."""
import datetime as dt, hashlib, json, os, re, sqlite3, subprocess, sys, tempfile
from pathlib import Path
from contextlib import closing
from listing_facts import address_key
ROOT=Path(__file__).resolve().parent
BASE=ROOT/'evidence/contracts'
DB=BASE/'registry.sqlite'
KINDS=('Contract of sale','Strata report','Building and pest report','Rental appraisal','Other property document')
def connect():
 BASE.mkdir(mode=0o700,parents=True,exist_ok=True)
 c=sqlite3.connect(DB,timeout=30);c.row_factory=sqlite3.Row
 c.execute("""create table if not exists documents(id integer primary key, property_key text not null, address text not null, kind text not null, name text not null, sha256 text, filename text, source text not null, received text not null, pages integer, text_pages integer, extraction text, unique(property_key,kind,sha256))""")
 c.execute('create index if not exists docs_key on documents(property_key)')
 os.chmod(DB,0o600)
 return c
def rows(key=None):
 with closing(connect()) as c:return [dict(r) for r in c.execute('select * from documents'+(' where property_key=?' if key is not None else '')+' order by received desc,id desc',(key,) if key is not None else ())]
def get(i):
 with closing(connect()) as c:
  r=c.execute('select * from documents where id=?',(i,)).fetchone()
  return dict(r) if r else None
def sha(data):return hashlib.sha256(data).hexdigest()
def path_for(r):
 if not r or not r['filename'] or not re.fullmatch(r'[a-f0-9]{64}\.pdf',r['filename']):return None
 p=BASE/'originals'/r['filename']
 return p if p.is_file() else None
def atomic(p,data):
 p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
 fd,t=tempfile.mkstemp(dir=p.parent)
 try:
  with os.fdopen(fd,'wb') as f:f.write(data)
  os.replace(t,p)
 finally:
  if os.path.exists(t):os.unlink(t)
def extract(p,digest):
 out=BASE/'text'/(digest+'.json')
 try:
  if out.exists():pages=json.loads(out.read_text())
  else:
   run=subprocess.run(['/usr/bin/osascript','-l','JavaScript',str(ROOT/'property_pdf_text.js'),str(p)],capture_output=True,text=True,timeout=150,check=True)
   pages=json.loads(run.stdout)
   if not isinstance(pages,list) or not all(isinstance(x,str) for x in pages):raise ValueError('bad page array')
   atomic(out,json.dumps(pages,ensure_ascii=False).encode())
  n=sum(bool(x.strip()) for x in pages)
  return len(pages),n,'text available' if n==len(pages) and n else 'partial text; visual review required'
 except (ValueError,OSError,subprocess.SubprocessError):return None,None,'locked or unreadable; manual review required'
def ingest(address,kind,name,data,source,received=None):
 key=address_key(address)
 if not key or not re.match(r'^\d',key) or kind not in KINDS:raise ValueError('Exact street address and valid document type required')
 if not data.startswith(b'%PDF-') or len(data)>80*1024*1024:raise ValueError('PDF only, maximum 80 MB')
 digest=sha(data);p=BASE/'originals'/(digest+'.pdf')
 if not p.exists():atomic(p,data)
 if sha(p.read_bytes())!=digest:raise ValueError('Archive integrity check failed')
 total,n,status=extract(p,digest)
 with closing(connect()) as c,c:
  c.execute('insert or ignore into documents(property_key,address,kind,name,sha256,filename,source,received,pages,text_pages,extraction) values(?,?,?,?,?,?,?,?,?,?,?)',(key,address,kind,Path(name).name,digest,p.name,source,received or dt.datetime.now().astimezone().isoformat(),total,n,status))
  c.execute('update documents set pages=?,text_pages=?,extraction=? where property_key=? and kind=? and sha256=?',(total,n,status,key,kind,digest))
  return c.execute('select id from documents where property_key=? and kind=? and sha256=?',(key,kind,digest)).fetchone()[0]
def pending(address,kind,source,received):
 key=address_key(address)
 with closing(connect()) as c,c:
  if not c.execute('select 1 from documents where property_key=? and kind=? and sha256 is null and source=?',(key,kind,source)).fetchone():
   c.execute('insert into documents(property_key,address,kind,name,source,received,extraction) values(?,?,?,?,?,?,?)',(key,address,kind,'Agent document link',source,received,'link only; PDF not yet archived'))
def signature(key):
 return [(r['kind'],r['sha256'],r['extraction']) for r in rows(key)]
# Do not treat standard terms/checkboxes/mentions as positive or negative findings.
# Send bounded, page-labelled excerpts to the existing AI facts workflow, not the complete private PDF.
PAT=re.compile(r'flood planning area|flood planning|probable maximum flood|flood related development|bush fire prone|bushfire prone|easement|restriction on the use|special condition|deposit release|settlement|completion date|special levy|capital works fund|administrative fund|non.compliance|major defect|structural defect|termite|water penetration|building insurance|building defect|occupation certificate|unapproved|land tax|cooling.off|vacant possession',re.I)
def context(key,limit=11000):
 out=[];left=limit
 for r in rows(key):
  p=path_for(r)
  if not p:
   if not r['sha256'] and not any(x['kind']==r['kind'] and x['sha256'] for x in rows(key)):out.append('contract document: '+r['kind']+' link only; not read')
   continue
  out.append(f"contract document: {r['kind']}; {r['name']}; {r['text_pages'] or 0}/{r['pages'] or '?'} pages with extractable text; {r['extraction']}. Excerpts are not exhaustive; check original and solicitor.")
  try:pages=json.loads((BASE/'text'/(r['sha256']+'.json')).read_text())
  except (OSError,ValueError):continue
  # Preserve neighbouring lines, headings and checkbox wording as far as text extraction allows.
  candidates=[]
  for i,page in enumerate(pages,1):
   lines=[re.sub(r'\s+',' ',x).strip() for x in page.splitlines()]
   for j,line in enumerate(lines):
    if PAT.search(line):
     excerpt=' '.join(lines[max(0,j-1):j+4])[:480]
     excerpt=re.sub(r'\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b','[email omitted]',excerpt)
     if excerpt:candidates.append((i,excerpt))
  # Property-specific planning certificate, strata and inspection evidence before boilerplate.
  def priority(item):
   i,x=item;page=pages[i-1]
   if re.search(r'flood planning area|flood related development controls|probable maximum flood|non.compliance|major defect|special levy|capital works fund',x,re.I):return 0
   if re.search(r'planning certificate|section 10\.7|strata plan|special conditions|building and pest',page,re.I):return 1
   return 2
  candidates.sort(key=priority)
  seen=set();per_page={}
  for i,x in candidates:
   k=(i,x)
   if k in seen or per_page.get(i,0)>=3:continue
   seen.add(k);per_page[i]=per_page.get(i,0)+1
   line=f'contract excerpt ({r["kind"]}, PDF page {i}): {x}'
   if len(line)>left:break
   out.append(line);left-=len(line)
  if left<100:break
 return out
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('address');p.add_argument('pdf',type=Path);p.add_argument('--kind',choices=KINDS,default=KINDS[0]);p.add_argument('--source',default='Owner supplied PDF');p.add_argument('--received');a=p.parse_args()
 print(ingest(a.address,a.kind,a.pdf.name,a.pdf.read_bytes(),a.source,a.received))
