"""Local SQLite monitoring layer in existing listing_history.sqlite. No external calls.
Search listing ID is campaign identity, not title/lot identity. Preserve unresolved listings.
Full local report snapshots are archived losslessly; original evidence stores remain authoritative.
"""
import argparse,collections,datetime,gzip,hashlib,json,os,pathlib,re,sqlite3
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
SCHEMA="""
CREATE TABLE IF NOT EXISTS monitor_documents(digest TEXT PRIMARY KEY, json_gzip BLOB NOT NULL, uncompressed_bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_document_refs(kind TEXT NOT NULL, reference TEXT NOT NULL, captured_at TEXT NOT NULL, digest TEXT NOT NULL REFERENCES monitor_documents(digest), PRIMARY KEY(kind,reference,digest));
CREATE TABLE IF NOT EXISTS monitor_search_runs(run_at TEXT PRIMARY KEY, status TEXT, expected_count INTEGER NOT NULL, document_digest TEXT NOT NULL REFERENCES monitor_documents(digest), source_path TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_search_cards(run_at TEXT NOT NULL REFERENCES monitor_search_runs(run_at), listing_id TEXT NOT NULL, address TEXT, suburb TEXT, property_type TEXT, price_low INTEGER, price_high INTEGER, beds INTEGER, baths INTEGER, cars INTEGER, inspection TEXT, auction TEXT, payload TEXT NOT NULL, PRIMARY KEY(run_at,listing_id));
CREATE TABLE IF NOT EXISTS monitor_reviews(review_id TEXT PRIMARY KEY, reviewed_at TEXT NOT NULL, review_date TEXT, input_count INTEGER, matched INTEGER, unresolved INTEGER, duplicates INTEGER, document_digest TEXT NOT NULL REFERENCES monitor_documents(digest), source_path TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_dossiers(review_id TEXT NOT NULL REFERENCES monitor_reviews(review_id), dwelling_key TEXT NOT NULL, address TEXT, category TEXT, guide_low INTEGER, guide_high INTEGER, strict_result TEXT, decision TEXT, year_value INTEGER, year_basis TEXT, strata_plan TEXT, strata_registered TEXT, strata_flag TEXT, commute_json TEXT, crime_pct REAL, suburb_median INTEGER, negotiation_target INTEGER, availability TEXT, cleared INTEGER NOT NULL, PRIMARY KEY(review_id,dwelling_key));
CREATE TABLE IF NOT EXISTS monitor_review_inputs(review_id TEXT NOT NULL REFERENCES monitor_reviews(review_id), input_number INTEGER NOT NULL, input_text TEXT, disposition TEXT, dwelling_key TEXT, duplicate_of INTEGER, reason TEXT, PRIMARY KEY(review_id,input_number));
CREATE TABLE IF NOT EXISTS monitor_review_links(review_id TEXT NOT NULL, input_number INTEGER NOT NULL, listing_id TEXT NOT NULL, match_basis TEXT NOT NULL, PRIMARY KEY(review_id,input_number), FOREIGN KEY(review_id,input_number) REFERENCES monitor_review_inputs(review_id,input_number));
CREATE TABLE IF NOT EXISTS monitor_mobile_reviews(review_id TEXT PRIMARY KEY REFERENCES monitor_reviews(review_id), row_count INTEGER NOT NULL, document_digest TEXT NOT NULL REFERENCES monitor_documents(digest));
CREATE TABLE IF NOT EXISTS monitor_mobile_rows(review_id TEXT NOT NULL REFERENCES monitor_mobile_reviews(review_id), row_number INTEGER NOT NULL, address TEXT, address_group INTEGER, year_value INTEGER, year_basis TEXT, strata_year INTEGER, payload TEXT NOT NULL, PRIMARY KEY(review_id,row_number));
CREATE TABLE IF NOT EXISTS monitor_age_summary(run_at TEXT NOT NULL, listing_id TEXT NOT NULL, age_coverage TEXT NOT NULL, reported_year INTEGER, strata_year INTEGER, strata_plan TEXT, strata_flag TEXT, evidence_count INTEGER NOT NULL, assessed_at TEXT NOT NULL, PRIMARY KEY(run_at,listing_id), FOREIGN KEY(run_at,listing_id) REFERENCES monitor_search_cards(run_at,listing_id));
CREATE TABLE IF NOT EXISTS monitor_age_observations(key TEXT, source TEXT, fingerprint TEXT, payload TEXT NOT NULL, PRIMARY KEY(key,source,fingerprint));
CREATE TABLE IF NOT EXISTS monitor_research_observations(digest TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_source_receipts(run_at TEXT, source_id TEXT, coverage_date TEXT, status TEXT, sha256 TEXT, PRIMARY KEY(run_at,source_id));
CREATE TABLE IF NOT EXISTS monitor_source_catalog(path TEXT PRIMARY KEY, table_name TEXT NOT NULL, row_count INTEGER, checked_at TEXT NOT NULL, purpose TEXT);
CREATE TABLE IF NOT EXISTS monitor_state(name TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS monitor_card_id ON monitor_search_cards(listing_id,run_at);
CREATE INDEX IF NOT EXISTS monitor_review_link_id ON monitor_review_links(review_id,listing_id);
CREATE INDEX IF NOT EXISTS monitor_dossier_address ON monitor_dossiers(dwelling_key,review_id);
CREATE VIEW IF NOT EXISTS monitor_current_inventory AS
SELECT c.run_at,c.listing_id,c.address,c.suburb,c.property_type,c.price_low,c.price_high,c.beds,c.baths,c.cars,c.inspection,c.auction,
 a.age_coverage,a.reported_year,a.strata_year,a.strata_plan,a.strata_flag,a.evidence_count,
 d.strict_result,d.decision,d.year_value AS report_year,d.year_basis,d.commute_json,d.crime_pct,d.suburb_median,d.negotiation_target,
 CASE WHEN q.listing_id IS NULL THEN 'NOT_LINKED_TO_REVIEW' ELSE i.disposition END AS review_status,
 q.review_id, i.reason AS review_reason
FROM monitor_search_cards c
LEFT JOIN monitor_age_summary a ON a.run_at=c.run_at AND a.listing_id=c.listing_id
LEFT JOIN monitor_review_links q ON q.listing_id=c.listing_id AND q.review_id=(SELECT value FROM monitor_state WHERE name='inventory_review_id') AND q.input_number=(SELECT MIN(z.input_number) FROM monitor_review_links z WHERE z.listing_id=c.listing_id AND z.review_id=q.review_id)
LEFT JOIN monitor_review_inputs i ON i.review_id=q.review_id AND i.input_number=q.input_number
LEFT JOIN monitor_dossiers d ON d.review_id=i.review_id AND d.dwelling_key=i.dwelling_key
WHERE c.run_at=(SELECT value FROM monitor_state WHERE name='current_search_run');
CREATE VIEW IF NOT EXISTS monitor_price_changes AS
WITH h AS (SELECT listing_id,seen_at,source,price_text,price_low,price_high,
 lag(price_low) OVER(PARTITION BY listing_id ORDER BY julianday(seen_at),seen_at,source) AS previous_low,
 lag(price_high) OVER(PARTITION BY listing_id ORDER BY julianday(seen_at),seen_at,source) AS previous_high
 FROM observations WHERE price_low IS NOT NULL)
SELECT *,price_low-previous_low AS low_change,price_high-previous_high AS high_change FROM h
WHERE previous_low IS NOT NULL AND (price_low<>previous_low OR price_high IS NOT previous_high);
"""
def now():return datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(timespec='seconds')
def read(p):return json.loads(p.read_text())
def j(v):return json.dumps(v,ensure_ascii=False,separators=(',',':'))
def conn(root=ROOT):
 p=root/'data/search_twice_weekly/listing_history.sqlite';c=sqlite3.connect(p,timeout=30);c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=30000');c.executescript(SCHEMA);os.chmod(p,0o600);return c
def ref(root,p):return str(p.relative_to(root))
def doc(c,root,p,kind,stamp=None):
 raw=p.read_bytes();digest=hashlib.sha256(raw).hexdigest()
 if not c.execute('SELECT 1 FROM monitor_documents WHERE digest=?',(digest,)).fetchone():c.execute('INSERT INTO monitor_documents VALUES(?,?,?)',(digest,gzip.compress(raw,compresslevel=5,mtime=0),len(raw)))
 c.execute('INSERT OR IGNORE INTO monitor_document_refs VALUES(?,?,?,?)',(kind,ref(root,p),stamp or datetime.datetime.fromtimestamp(p.stat().st_mtime,ZoneInfo('Australia/Sydney')).isoformat(timespec='seconds'),digest))
 return digest
def state(c,name,value):c.execute('INSERT INTO monitor_state VALUES(?,?) ON CONFLICT(name) DO UPDATE SET value=excluded.value',(name,value))
def search(c,root,p,current=False):
 d=read(p);run=d['run_at'];rows=d['cards'];ids=[str(r['listing_id']) for r in rows]
 if len(set(ids))!=len(ids) or d.get('count',len(rows))!=len(rows):raise ValueError('Search count/ID mismatch')
 digest=doc(c,root,p,'search',run)
 c.execute('INSERT INTO monitor_search_runs VALUES(?,?,?,?,?) ON CONFLICT(run_at) DO UPDATE SET status=excluded.status,expected_count=excluded.expected_count,document_digest=excluded.document_digest,source_path=excluded.source_path',(run,d['status'],len(rows),digest,ref(root,p)))
 for r in rows:
  c.execute('INSERT OR REPLACE INTO monitor_search_cards VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(run,str(r['listing_id']),r.get('address'),r.get('suburb'),r.get('property_type') or r.get('url_type'),r.get('price_low'),r.get('price_high'),r.get('beds'),r.get('baths'),r.get('cars'),r.get('inspection'),r.get('auction'),j(r)))
 if current and (d.get('status')!='OK' or not rows):
  raise ValueError('Refusing to promote partial or empty search')
 if current:
  old=c.execute("SELECT value FROM monitor_state WHERE name='current_search_run'").fetchone()
  if not old or old[0]!=run:c.execute("DELETE FROM monitor_state WHERE name='inventory_review_id'")
  state(c,'current_search_run',run)
 return d
def review(c,root,p):
 d=read(p);rid=p.parent.name;digest=doc(c,root,p,'review')
 if c.execute('SELECT 1 FROM monitor_reviews WHERE review_id=? AND document_digest=?',(rid,digest)).fetchone():
  c.execute('UPDATE monitor_reviews SET matched=? WHERE review_id=?',(d['counts'].get('matched',0)+d['counts'].get('new',0),rid));return d
 counts=d['counts'];c.execute('INSERT INTO monitor_reviews VALUES(?,?,?,?,?,?,?,?,?)',(rid,datetime.datetime.fromtimestamp(p.stat().st_mtime,ZoneInfo('Australia/Sydney')).isoformat(timespec='seconds'),d.get('date'),len(d['inputs']),counts.get('matched',0)+counts.get('new',0),counts.get('unresolved',0),counts.get('duplicate',0),digest,ref(root,p)))
 for key,r in d['dossiers'].items():
  m=r.get('market') or {};g=r.get('guide') or {};yb=m.get('year_built') or {};sp=m.get('strata_plan') or {};n=m.get('negotiation') or {};a=r.get('fields') or {}
  c.execute('INSERT INTO monitor_dossiers VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(rid,key,r.get('address'),r.get('category'),g.get('lower_aud'),g.get('upper_aud'),r['strict']['result'],r['decision'],yb.get('year'),yb.get('basis'),sp.get('plan'),sp.get('registered'),sp.get('flag'),j(a.get('commute',{}).get('value')),(m.get('crime') or {}).get('vs_nsw_pct'),(m.get('suburb_sales') or {}).get('median'),n.get('target_price'),r.get('availability'),int(bool(r.get('purchase_cleared')))))
 for r in d['inputs']:c.execute('INSERT INTO monitor_review_inputs VALUES(?,?,?,?,?,?,?)',(rid,r['number'],r.get('input'),r['disposition'],r.get('key'),r.get('duplicate_of'),r.get('reason')))
 return d
def link_review(c,root,p,d,search_doc):
 # Only link when original ordered intake file has exact matching input strings and verified listing IDs.
 if p.stat().st_mtime < datetime.datetime.fromisoformat(search_doc['run_at']).timestamp():return False
 if d.get('inventory_run') and d['inventory_run']!=search_doc['run_at']:return False
 day=(d.get('inventory_run') or d.get('date',''))[:10].replace('-','');batch=root/f'data/search_twice_weekly/rea_search_batch_{day}.json'
 if not batch.exists():return False
 b=read(batch);rows=d['inputs']
 if len(b)!=len(rows) or any(x.get('address')!=y.get('input') for x,y in zip(b,rows)):return False
 ids={str(r['listing_id']):r for r in search_doc['cards']};links=[]
 for x,y in zip(b,rows):
  m=re.search(r'-(\d+)(?:[?#].*)?$',x.get('url',''))
  if not m or m[1] not in ids or ids[m[1]].get('address')!=x.get('address'):return False
  links.append((p.parent.name,y['number'],m[1],'Exact ordered intake row + listing ID + raw card address'))
 c.executemany('INSERT OR REPLACE INTO monitor_review_links VALUES(?,?,?,?)',links);doc(c,root,batch,'review_intake')
 state(c,'inventory_review_id',p.parent.name);return True
def mobile(c,root,p):
 d=read(p);rid=d['review'];digest=doc(c,root,p,'mobile')
 if not c.execute('SELECT 1 FROM monitor_reviews WHERE review_id=?',(rid,)).fetchone():raise ValueError('Mobile review missing')
 c.execute('INSERT INTO monitor_mobile_reviews VALUES(?,?,?) ON CONFLICT(review_id) DO UPDATE SET row_count=excluded.row_count,document_digest=excluded.document_digest',(rid,len(d['rows']),digest))
 c.execute('DELETE FROM monitor_mobile_rows WHERE review_id=?',(rid,))
 for i,v in enumerate(d['rows'],1):
  r=dict(zip(d['cols'],v));sp=r.get('spr')
  c.execute('INSERT INTO monitor_mobile_rows VALUES(?,?,?,?,?,?,?,?)',(rid,i,r.get('a'),r.get('g'),r.get('yb'),r.get('ybb'),sp[1] if isinstance(sp,list) and len(sp)>1 else None,j(r)))
 return d
def evidence(c,root):
 for src,table,dest,purpose in [
 ('data/building_age_cache.sqlite','observations','monitor_age_observations','Dated source evidence, no new age lookups'),
 ('data/housing_intake.sqlite','observations','monitor_research_observations','Property facts and due diligence'),
 ('data/pipeline_evidence.sqlite','source_receipts','monitor_source_receipts','Pipeline source receipts'),
 ('data/search_twice_weekly/vg_sales.sqlite','sales',None,'Registered sales (original separate authoritative DB)'),
 ('data/valuer_general/subject_suburbs_sales.sqlite','sales',None,'Historic registered sales mirror (overlapping, not additive)')]:
  p=root/src
  if not p.exists():continue
  with sqlite3.connect('file:'+str(p)+'?mode=ro',uri=True,timeout=15) as s:
   count=s.execute('SELECT count(*) FROM '+table).fetchone()[0]
   if dest:
    fields=len(s.execute('PRAGMA table_info('+table+')').fetchall());c.executemany('INSERT OR IGNORE INTO '+dest+' VALUES('+','.join('?' for _ in range(fields))+')',s.execute('SELECT * FROM '+table))
  c.execute('INSERT OR REPLACE INTO monitor_source_catalog VALUES(?,?,?,?,?)',(src,table,count,now(),purpose))
def ages(c,root,d):
 import building_age as a
 p=root/'data/building_age_cache.sqlite'
 if not p.exists():return
 with sqlite3.connect('file:'+str(p)+'?mode=ro',uri=True) as s:
  for r in d['cards']:
   addr=r.get('address');kind=r.get('property_type') or r.get('url_type') or ''
   rows=a.records(s,addr) if a.key(addr) else [];v=a.assess(rows,kind,addr) if a.key(addr) else {};sp=v.get('strata_age_proxy') or {}
   c.execute('INSERT OR REPLACE INTO monitor_age_summary VALUES(?,?,?,?,?,?,?,?,?)',(d['run_at'],str(r['listing_id']),v.get('age_coverage','UNPARSED'),v.get('year'),sp.get('year'),sp.get('plan'),sp.get('flag'),len(rows),now()))
def sync(root=ROOT,review_path=None,all_history=False,search_only=False,refresh_phone=False):
 root=pathlib.Path(root);latest=root/'data/search_twice_weekly/search_latest.json'
 with conn(root) as c:
  if all_history:
   for p in sorted((latest.parent/'snapshots').glob('search_*.json')):search(c,root,p)
  sd=search(c,root,latest,True) if latest.exists() else None
  if sd:ages(c,root,sd)
  if search_only:
   state(c,'last_sync',now());return
  evidence(c,root)
  paths=sorted((root/'reports/housing_reviews').glob('*/review.json'),key=lambda p:p.stat().st_mtime)
  if all_history:
   for p in paths:review(c,root,p)
  p=pathlib.Path(review_path) if review_path else (paths[-1] if paths else None)
  if p:
   d=review(c,root,p)
   linked=link_review(c,root,p,d,sd) if sd else False

  mp=root/'reports/phone_page_data_current.json'
  if mp.exists():
   md=read(mp);rp=root/'reports/housing_reviews'/md['review']/'review.json'
   if rp.exists():review(c,root,rp);mobile(c,root,mp)
  # Preserve current locally obtained report inputs, saved collection and research receipts, not external raw website re-fetches.
  for pat in ['rea_saved_collection_snapshot*.json','building_age_*receipt*.json','building_age_full_inventory_coverage_current.json','building_age_rea_description_pilot*.json']:
   for x in (root/'data').glob(pat):doc(c,root,x,'local_evidence')
  for x in ['framework_checks.json','runs.jsonl']:
   f=root/'data/search_twice_weekly'/x
   if f.exists():doc(c,root,f,'local_evidence')
  # Archive the already-downloaded public government datasets and their scoped receipts.
  # Full government sales databases remain linked originals; avoid copying overlapping million-row archives.
  for dirname in ['building_age_certificate_windows','building_age_strata_suburbs','building_age_unit_points']:
   for f in sorted((root/'data'/dirname).glob('*.json')):doc(c,root,f,'government_cache')
  state(c,'last_sync',now())
 if p and linked and refresh_phone:
  refresh_mobile(root,p)
  with conn(root) as c:mobile(c,root,root/'reports/phone_page_data_current.json')
 # School cache sync outside the original writer transaction.
 if p and linked and root.resolve()==ROOT.resolve():
  import school_metrics
  school_metrics.sync_inventory(d,root)
def archive_for_publish(root,p,require_link=False):
 # Commit lossless canonical snapshot and its links before either HTML is rendered.
 with conn(root) as c:
  sd=search(c,root,root/'data/search_twice_weekly/search_latest.json',True)
  d=review(c,root,p)
  linked=link_review(c,root,p,d,sd)
  if require_link and not linked:raise ValueError('Inventory snapshot cannot be verified against raw capture')
  rid=p.parent.name
  raw=c.execute('SELECT json_gzip FROM monitor_documents JOIN monitor_reviews ON digest=document_digest WHERE review_id=?',(rid,)).fetchone()[0]
  result=json.loads(gzip.decompress(raw))
 return result,linked
def refresh_mobile(root,p):
 # Only called for exact verified inventory review, never for a one-property review.
 import contextlib,io
 from twice_weekly import phone_page_data,phone_report_html
 from housing_review import atomic
 out=io.StringIO()
 with contextlib.redirect_stdout(out):phone_page_data.main(str(p))
 d=json.loads(out.getvalue())
 if d['review']!=p.parent.name:raise ValueError('Mobile version mismatch')
 atomic(root/'reports/phone_page_data_current.json',out.getvalue())
 atomic(root/'reports/phone_report_current.html',phone_report_html.render(d))
def status(root=ROOT):
 with conn(root) as c:
  tables=['listings','observations','monitor_search_runs','monitor_search_cards','monitor_reviews','monitor_dossiers','monitor_review_inputs','monitor_review_links','monitor_mobile_rows','monitor_age_observations','monitor_research_observations','monitor_source_receipts','monitor_documents']
  out={t:c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in tables}
  out['state']=dict(c.execute('SELECT * FROM monitor_state'));out['current_inventory']=c.execute('SELECT count(*) FROM monitor_current_inventory').fetchone()[0]
  out['current_age_coverage']=dict(c.execute('SELECT age_coverage,count(*) FROM monitor_current_inventory GROUP BY age_coverage'))
  out['current_review_disposition']=dict(c.execute('SELECT review_status,count(*) FROM monitor_current_inventory GROUP BY review_status'))
  out['source_catalog']=[dict(path=x[0],table=x[1],rows=x[2],purpose=x[3]) for x in c.execute('SELECT path,table_name,row_count,purpose FROM monitor_source_catalog ORDER BY path')];out['price_change_events']=c.execute('SELECT count(*) FROM monitor_price_changes').fetchone()[0];out['integrity']=c.execute('PRAGMA quick_check').fetchone()[0];return out
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('command',choices=['sync','status','search']);p.add_argument('--all-history',action='store_true');p.add_argument('--review',type=pathlib.Path);a=p.parse_args()
 if a.command!='status':sync(review_path=a.review,all_history=a.all_history,search_only=a.command=='search')
 print(json.dumps(status(),indent=2))
if __name__=='__main__':main()
