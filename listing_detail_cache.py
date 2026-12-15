"""Local listing descriptions and dated fee evidence. No external calls.
Only exact campaign IDs/address associations, with visible text vs excerpt distinguished.
"""
import collections,datetime,gzip,hashlib,json,re,sqlite3,pathlib
from contextlib import closing
from listing_facts import address_key,link_key
ROOT=pathlib.Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
DETAILS=DB.parent/'details'
FIELDS=('strata','council_rates','water_rates')
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_listing_text_documents(digest TEXT PRIMARY KEY,text_gzip BLOB NOT NULL,uncompressed_bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_listing_detail_captures(capture_id TEXT PRIMARY KEY,listing_id TEXT NOT NULL,dwelling_key TEXT NOT NULL,address TEXT NOT NULL,url TEXT NOT NULL,captured_at TEXT NOT NULL,coverage TEXT NOT NULL,source TEXT NOT NULL,document_digest TEXT NOT NULL REFERENCES monitor_listing_text_documents(digest),description TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS monitor_detail_campaign ON monitor_listing_detail_captures(listing_id,captured_at);
CREATE TABLE IF NOT EXISTS monitor_listing_fee_observations(capture_id TEXT NOT NULL REFERENCES monitor_listing_detail_captures(capture_id),field TEXT NOT NULL,amount_aud REAL NOT NULL,period TEXT NOT NULL,annual_aud REAL,scope TEXT NOT NULL,evidence TEXT NOT NULL,PRIMARY KEY(capture_id,field,amount_aud,period,scope,evidence));
CREATE TABLE IF NOT EXISTS monitor_property_fee_summary(dwelling_key TEXT NOT NULL,field TEXT NOT NULL,status TEXT NOT NULL,amount_aud REAL,period TEXT,annual_aud REAL,payload TEXT NOT NULL,PRIMARY KEY(dwelling_key,field));
"""
def connect():
 c=sqlite3.connect(DB,timeout=30);c.execute('PRAGMA busy_timeout=30000');c.execute('PRAGMA foreign_keys=ON');c.executescript(SCHEMA);return c
def now():return datetime.datetime.now().astimezone().isoformat(timespec='seconds')
def main_section(t):
 end=re.search(r'(?im)^\s*(?:nbn® availability|Explore this property|Nearby schools|Property history|Similar properties|More properties from)\s*$',t)
 return t[:end.start()] if end else t
def visible_match(text,address):
 street,_,sub=address.partition(',')
 head=' '.join([x.strip() for x in text.splitlines() if x.strip()][:45])
 return len(text)>500 and bool(re.search(r'(?<!\w)'+re.escape(address_key(address))+r'(?!\w)',address_key(head)))
def listing_description(t):
 sec=main_section(t)
 start=sec.find('Was this helpful?');start=start+len('Was this helpful?') if start>=0 else 0
 end=re.search(r'(?im)^\s*(?:Read more|Read less|Property features)\s*$',sec[start:])
 return sec[start:start+end.start()].strip() if end else sec[start:].strip()
LABEL=r'(?P<label>\b(?:strata(?:\s+(?:lev(?:y|ies)|fees?|rates?|contributions?))?|body corporate(?:\s+(?:fees?|levies))?|owners? corporat(?:ion|e)(?:\s+(?:fees?|levies))?|council(?:\s+rates?)?|water(?:\s+rates?)?)\b)'
BETWEEN=r'\s*(?:(?:approx(?:imately)?\.?|about|around|estimated|are|is|of)\s*|[:=–—-]\s*|\(\s*approx\.?\s*\)\s*)*'
AMOUNT=r'\$\s*(?P<amount>\d[\d,]*(?:\.\d{1,2})?)'
PAT=re.compile(LABEL+BETWEEN+AMOUNT,re.I)
PERIODS=[('QUARTER',r'(?:per\s+quarter|quarterly|/\s*q(?:tr|uarter)?\b|p\.?\s*q\.?\b|qtr\b)'),('YEAR',r'(?:per\s+(?:annum|year)|annually|annual\b|/\s*(?:yr|year)\b|p\.?\s*a\.?\b)'),('MONTH',r'(?:per\s+month|monthly|/\s*(?:mo|month)\b|p\.?\s*m\.?\b)'),('WEEK',r'(?:per\s+week|weekly|/\s*(?:wk|week)\b|p\.?\s*w\.?\b)')]
MULT={'QUARTER':4,'YEAR':1,'MONTH':12,'WEEK':52}
def parse_fees(text):
 out=[]
 # Separate labelled entries even when multiple charges share a line. Never infer a period from another fee.
 matches=list(PAT.finditer(text or ''))
 for i,m in enumerate(matches):
  label=m['label'].lower();field='strata' if re.search('strata|corporat',label) else 'council_rates' if label.startswith('council') else 'water_rates'
  raw_amount=m['amount']
  # A single comma followed by two digits may be an agent's decimal typo,
  # not a thousands separator. Preserve the original evidence text.
  if re.fullmatch(r'\d+,\d{2}',raw_amount):
   amount=float(raw_amount.replace(',','.'))
  elif re.fullmatch(r'(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?',raw_amount):
   amount=float(raw_amount.replace(',',''))
  else:continue
  if not (0<=amount<=100000):continue
  nl=text.find('\n',m.end());end=min(nl if nl>=0 else len(text),matches[i+1].start() if i+1<len(matches) else len(text),m.end()+100)
  tail=text[m.end():end].split('|')[0].split(';')[0]
  # Do not confuse a one-off special levy or usage component with ordinary periodic rates.
  before=text[max(text.rfind('\n',0,m.start())+1,m.start()-35):m.start()]
  context=(before+m.group(0)+tail).strip()
  scope='RECURRING_REPORTED'
  if re.search(r'\b(?:special levy|special levies|one.off|sinking fund|capital works|admin(?:istration)? fund|water usage|usage charge)\b',context,re.I):scope='COMPONENT_OR_SPECIAL'
  period=next((p for p,pat in PERIODS if re.search(r'^\s*(?:\(?approx(?:imately)?\.?\)?\s*)?'+pat,tail,re.I)),'UNKNOWN')
  annual=round(amount*MULT[period],2) if scope=='RECURRING_REPORTED' and period in MULT else None
  out.append(dict(field=field,amount_aud=amount,period=period,annual_aud=annual,scope=scope,evidence=context[:220]))
 return out
def archive(c,address,lid,url,text,description,coverage,source,captured_at):
 raw=text.encode('utf-8');digest=hashlib.sha256(raw).hexdigest()
 ident=hashlib.sha256(json.dumps([str(lid),address_key(address),digest,coverage,source],sort_keys=True).encode()).hexdigest()
 c.execute('INSERT OR IGNORE INTO monitor_listing_text_documents VALUES(?,?,?)',(digest,gzip.compress(raw,compresslevel=5,mtime=0),len(raw)))
 new=c.execute('INSERT OR IGNORE INTO monitor_listing_detail_captures VALUES(?,?,?,?,?,?,?,?,?,?)',(ident,str(lid),address_key(address),address,url,captured_at,coverage,source,digest,description)).rowcount==1
 for x in parse_fees(description):
  c.execute('INSERT OR IGNORE INTO monitor_listing_fee_observations VALUES(?,?,?,?,?,?,?)',(ident,x['field'],x['amount_aud'],x['period'],x['annual_aud'],x['scope'],x['evidence']))
 # Agent-readable mirror (data/listing_descriptions): rewrite this home's file whenever a new capture lands.
 if new:
  import listing_description_files;listing_description_files.write_home(c,address_key(address))
 return ident
def capture_visible(address,lid,url,text):
 # Preserve the main visible listing text, not unrelated recommended properties or browser HTML.
 if not visible_match(text,address):return False
 section=main_section(text)
 coverage='VISIBLE_MAIN_LISTING' if ('property features' in section.lower() or 'read more' in section.lower() or 'was this helpful' in section.lower()) else 'PARTIAL_VISIBLE'
 with closing(connect()) as c,c:archive(c,address,lid,url,section,listing_description(section),coverage,'REA_NATIVE_BRAVE',now())
 return True
def import_local(c,d):
 for camp in d.get('campaigns',[]):
  lid=str(camp['listing_id']);url=camp.get('url') or '';a=d['address'];p=DETAILS/f'{lid}.json';t=DETAILS/f'{lid}.txt'
  det=json.loads(p.read_text()) if p.exists() else {}
  if det and (str(det.get('listing_id'))!=lid or link_key(det.get('url'))!=link_key(url)):continue
  dt=det.get('read_at') or datetime.datetime.fromtimestamp((t if t.exists() else p).stat().st_mtime).astimezone().isoformat() if (p.exists() or t.exists()) else now()
  if t.exists():
   raw=t.read_text(errors='replace')
   if visible_match(raw,a):
    sec=main_section(raw)
    archive(c,a,lid,url,sec,listing_description(sec),'VISIBLE_MAIN_LISTING','REA_LOCAL_FULL_TEXT',dt);continue
  text=det.get('description') or det.get('description_excerpt')
  if text:archive(c,a,lid,url,text,text,'CACHED_DESCRIPTION' if det.get('description') else 'EXCERPT_ONLY','REA_LOCAL_DETAIL',dt)
def summarize(c,d):
 a=d['address'];key=address_key(a);ids=[str(x['listing_id']) for x in d.get('campaigns',[])]
 cap=c.execute('SELECT capture_id,listing_id,url,captured_at,coverage,source FROM monitor_listing_detail_captures WHERE dwelling_key=? ORDER BY captured_at DESC',(key,)).fetchall()
 current=[x for x in cap if x[1] in ids]
 # Most recent full description for each campaign, prefer full text to same-date excerpt.
 chosen={}
 for x in current:
  if x[1] not in chosen:chosen[x[1]]=x
  elif x[3][:10]==chosen[x[1]][3][:10] and x[4]=='VISIBLE_MAIN_LISTING' and chosen[x[1]][4]!='VISIBLE_MAIN_LISTING':chosen[x[1]]=x
 out={}
 for f in FIELDS:
  vals=[]
  for x in chosen.values():
   for amt,period,annual,scope,evidence in c.execute('SELECT amount_aud,period,annual_aud,scope,evidence FROM monitor_listing_fee_observations WHERE capture_id=? AND field=?',(x[0],f)):
    vals.append(dict(amount_aud=amt,period=period,annual_aud=annual,scope=scope,evidence=evidence,listing_id=x[1],url=x[2],captured_at=x[3],coverage=x[4]))
  regular=[v for v in vals if v['scope']=='RECURRING_REPORTED'];pairs={(v['amount_aud'],v['period']) for v in regular}
  status='NOT_CHECKED' if not chosen else 'NOT_STATED_IN_EXCERPT' if all(x[4] in ('EXCERPT_ONLY','PARTIAL_VISIBLE') for x in chosen.values()) else 'CHECKED_NOT_STATED'
  item=dict(status=status,amount_aud=None,period=None,annual_aud=None,evidence=vals)
  if len(pairs)>1:item['status']='CONFLICT_REVIEW'
  elif regular:
   v=regular[0];item.update(v);item['evidence']=vals;item['status']='REPORTED' if v['period']!='UNKNOWN' else 'PERIOD_UNKNOWN'
  elif vals:item['status']='COMPONENT_ONLY'
  if ids:c.execute('INSERT OR REPLACE INTO monitor_property_fee_summary VALUES(?,?,?,?,?,?,?)',(key,f,item['status'],item['amount_aud'],item['period'],item['annual_aud'],json.dumps(item,ensure_ascii=False)))
  out[f]=item
 out['description_captures']=[dict(listing_id=x[1],url=x[2],captured_at=x[3],coverage=x[4],source=x[5]) for x in chosen.values()]
 out['annual_total_aud']=round(sum(out[f]['annual_aud'] for f in FIELDS),2) if len(chosen)==1 and all(out[f]['status']=='REPORTED' and out[f]['annual_aud'] is not None for f in FIELDS) else None
 return out
def latest_description(d):
 with closing(connect()) as c:
  ids=[str(x['listing_id']) for x in d.get('campaigns',[])]
  for lid in ids:
   r=c.execute('SELECT description FROM monitor_listing_detail_captures WHERE listing_id=? AND dwelling_key=? ORDER BY captured_at DESC,length(description) DESC LIMIT 1',(lid,address_key(d['address']))).fetchone()
   if r and r[0]:return r[0]
 return ''
def for_dossier(d):
 with closing(connect()) as c,c:
  import_local(c,d);return summarize(c,d)
def display(item):
 if item.get('amount_aud') is None:return item['status'].replace('_',' ').title()
 a=item['amount_aud'];p=item['period'];period={'QUARTER':'quarter','YEAR':'year','MONTH':'month','WEEK':'week'}.get(p)
 return f"${a:,.2f}"+(f" per {period}" if period else ' (frequency not stated)')+(f" · ${item['annual_aud']:,.2f}/year equivalent" if item.get('annual_aud') is not None else '')+' · agent reported'
def backfill():
 import property_size as s
 ds=list(s.current_review()['dossiers'].values())
 with closing(connect()) as c,c:
  for d in ds:import_local(c,d);summarize(c,d)
  print('captures',c.execute('select coverage,count(*) from monitor_listing_detail_captures group by coverage').fetchall())
  print('fee fields',c.execute('select field,status,count(*) from monitor_property_fee_summary group by field,status').fetchall())
  print('fee observations',c.execute('select count(*) from monitor_listing_fee_observations').fetchone()[0])
  print('properties any reported fee',c.execute("select count(distinct dwelling_key) from monitor_property_fee_summary where amount_aud is not null").fetchone()[0])
if __name__=='__main__':backfill()
