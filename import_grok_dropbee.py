import collections, datetime, hashlib, json, pathlib, sqlite3, shutil, sys
from urllib.parse import urlsplit
ROOT=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from listing_facts import address_key
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
SRC=ROOT/'data/dropbee_first_listed_2026-12-14.json'
stamp=datetime.datetime.now().astimezone().isoformat(timespec='seconds')
tag=datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
backup=ROOT/'backups'/('grok_dropbee_import_'+tag)
backup.mkdir()
raw=SRC.read_bytes()
source=json.loads(raw)
assert source['count']==len(source['properties'])
digest=hashlib.sha256(raw).hexdigest()
(backup/'source_snapshot.json').write_bytes(raw)
STATUS='OWNER_SUPPLIED_PRICE_HISTORY_UNVERIFIED'
FIELD='dropbee_reported_price_history'
def dump(v): return json.dumps(v,ensure_ascii=False,sort_keys=True)
def valid(r):
 a,b=r.get('first_listed_price'),r.get('current_price')
 return (isinstance(a,(int,float)) and isinstance(b,(int,float)) and a>0 and b>0 and isinstance(r.get('total_drop_pct'),(int,float)) and abs(r['total_drop_pct']-100*(a-b)/a)<=0.15 and r.get('total_drop')==a-b and urlsplit(r['dropbee_url']).hostname in ('dropbee.au','www.dropbee.au') and bool(address_key(r['address'])) and bool(r.get('checked_on')))
c=sqlite3.connect(DB,timeout=30)
c.row_factory=sqlite3.Row
c.execute('BEGIN IMMEDIATE')
run=c.execute("select value from monitor_state where name='current_search_run'").fetchone()[0]
scope=collections.defaultdict(list)
for s in c.execute('select * from monitor_active_research_scope where run_at=?',(run,)):
 scope[address_key(s['address'])].append(dict(s))
review=c.execute("select value from monitor_state where name='inventory_review_id'").fetchone()[0]
guides={r['dwelling_key']:dict(r) for r in c.execute('select dwelling_key,guide_low,guide_high,availability from monitor_dossiers where review_id=?',(review,))}
keys=set(address_key(r['address']) for r in source['properties'])
assert len(keys)==len(source['properties']), 'duplicate normalized addresses; abort'
previous=[dict(r) for r in c.execute("select * from monitor_active_field_coverage where run_at=? and field=?",(run,FIELD))]
(backup/'before_coverage.json').write_text(dump(previous))
counts=collections.Counter(); errors=[]; inserted=[]; matched=[]; diffs=[]; summaries=[]
for r in source['properties']:
 k=address_key(r['address']); hits=scope[k]
 if not valid(r):
  errors.append(dict(address=r['address'],reason='INVALID_OR_INCONSISTENT_PRICE_OR_SOURCE',record=r));continue
 hit=hits[0] if len(hits)==1 else None
 state=hit['status'] if hit else 'UNMATCHED_OR_AMBIGUOUS'
 key=hit['dwelling_key'] if hit else k
 counts[state]+=1
 g=guides.get(key,{}) if hit else {}
 lo,hi=g.get('guide_low'),g.get('guide_high')
 comparison='NO_CURRENT_REA_NUMERIC_GUIDE' if lo is None or hi is None else 'WITHIN_LATEST_REA_GUIDE' if lo<=r['current_price']<=hi else 'DIFFERS_FROM_LATEST_REA_GUIDE'
 p=dict(provider='DropBee',address=r['address'],observed_on=r['checked_on'],source=r['dropbee_url'],status=STATUS,
  summary=dict(first_listed_price=r['first_listed_price'],first_listed_date=r.get('first_listed_date'),provider_current_price=r['current_price'],reduction_aud=r['total_drop'],reduction_pct=r['total_drop_pct'],basis=r.get('price_source') or 'reported_property_page_history',price_history=r.get('price_history',[]),days_on_market=r.get('dom'),reported_availability=r.get('status'),note=r.get('note')),
  source_record=r,provenance='Owner-directed import of Grok local file; source claims not independently verified; Was/Now card may not establish original campaign price or date.',
  match_state=state,matched_address=hit['address'] if hit else None,inventory_run=run,latest_rea_guide_low=lo,latest_rea_guide_high=hi,rea_comparison=comparison)
 sig=hashlib.sha256(dump([key,STATUS,r]).encode()).hexdigest()
 changed=c.execute('insert or ignore into monitor_supplementary_provider_evidence values(?,?,?,?,?,?,?)',(sig,key,'DropBee',r['checked_on'],r['dropbee_url'],STATUS,dump(p))).rowcount
 if changed:inserted.append(sig)
 if hit:
  c.execute('insert or replace into monitor_active_field_coverage values(?,?,?,?,?)',(run,key,FIELD,STATUS,dump(p)))
  matched.append(key)
  if comparison=='DIFFERS_FROM_LATEST_REA_GUIDE':diffs.append([r['address'],r['current_price'],lo,hi])
 summaries.append(p)
assert len(summaries)+len(errors)==len(source['properties'])
receipt=dict(imported_at=stamp,source_file=str(SRC),source_sha256=digest,source_rows=len(source['properties']),inserted=len(inserted),matched=len(matched),match_counts=dict(counts),invalid=errors,unmatched=[p['address'] for p in summaries if p['match_state']=='UNMATCHED_OR_AMBIGUOUS'],differing_rea_guides=diffs,with_timeline=sum(bool(p['summary']['price_history']) for p in summaries),with_first_date=sum(bool(p['summary']['first_listed_date']) for p in summaries),inserted_fingerprints=inserted,inventory_run=run,backup=str(backup))
(backup/'receipt.json').write_text(json.dumps(receipt,indent=2,ensure_ascii=False))
assert all(c.execute('select count(*) from monitor_supplementary_provider_evidence where fingerprint=?',(sig,)).fetchone()[0]==1 for sig in inserted)
c.commit()
print(json.dumps({k:v for k,v in receipt.items() if k not in ('inserted_fingerprints','differing_rea_guides')},indent=2));print('guide differences',len(diffs),'sample',diffs[:5])
print('readback',c.execute("select count(*) from monitor_active_field_coverage where run_at=? and field=?",(run,FIELD)).fetchone()[0])
print('total provider imported',c.execute("select count(*) from monitor_supplementary_provider_evidence where status=?",(STATUS,)).fetchone()[0])
c.close()
