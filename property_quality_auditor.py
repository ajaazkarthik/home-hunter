"""Read-only independent quality audit and human/second-agent benchmark workflow."""
import argparse,collections,datetime,gzip,hashlib,html,json,math,random,sqlite3
from pathlib import Path
from contextlib import closing
import property_quality_rules as rules
import hazard_reconciliation as hz
import address_scope_recovery as addr_scope
from listing_facts import address_key
ROOT=Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
AGE=ROOT/'data/building_age_cache.sqlite'
OUT=ROOT/'reports/property_quality_audit'
AUDIT=ROOT/'data/property_quality_audit.sqlite'
def ro(p):return sqlite3.connect(p.resolve().as_uri()+'?mode=ro',uri=True)
def now():return datetime.datetime.now().astimezone().isoformat()
def canonical(v):return json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':'))
def digest(v):return hashlib.sha256(canonical(v).encode()).hexdigest()
def write(p,v):
 p.parent.mkdir(parents=True,exist_ok=True);t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(v,ensure_ascii=False,indent=2));t.replace(p)
def audit_db():
 c=sqlite3.connect(AUDIT)
 c.executescript("""CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,created_at TEXT,review_id TEXT,blind_digest TEXT,result TEXT);
 CREATE TABLE IF NOT EXISTS judgments(id INTEGER PRIMARY KEY,run_id TEXT,dwelling_key TEXT,reviewer TEXT,verdict TEXT,evidence TEXT,observed_at TEXT);
 CREATE TABLE IF NOT EXISTS benchmarks(id INTEGER PRIMARY KEY,dwelling_key TEXT,address TEXT,verdict TEXT,evidence TEXT,observed_at TEXT);""")
 return c
def records(c,q,args=()):return {k:json.loads(v) for k,v in c.execute(q,args)}
def evidence(c,age,run,doc):
 hazard_cache=hz.current(c)
 scoped=addr_scope.load(c)
 cards=records(c,'select listing_id,payload from monitor_search_cards where run_at=?',(run,))
 recovery=records(c,"select dwelling_key,payload from monitor_site_address_evidence where status='EXACT_MATCH'")
 repair=records(c,'select dwelling_key,payload from monitor_school_catchment_repair')
 schools=records(c,"select listing_id,payload from monitor_listing_schools where run_at=? and payload is not null",(run,))
 captures=collections.defaultdict(list)
 for k,lid,url,dt,cov,source,sha,text in c.execute('select dwelling_key,listing_id,url,captured_at,coverage,source,document_digest,description from monitor_listing_detail_captures order by captured_at desc'):
  captures[k].append(dict(listing_id=lid,url=url,date=dt,coverage=cov,source=source,digest=sha,description=text))
 ages=collections.defaultdict(list)
 for k,p in age.execute('select key,payload from observations'):ages[k].append(json.loads(p))
 allout=collections.defaultdict(list)
 for table in ('monitor_site_context_evidence','monitor_extra_site_context'):
  for k,f,p in c.execute('select dwelling_key,field,payload from '+table):allout[k].append((f,json.loads(p)))
 for k,d in doc['dossiers'].items():
  ids=[str(v['listing_id']) for v in d['campaigns']];cs=[cards[i] for i in ids if i in cards]
  point=None;point_ref=None
  locations={}
  for n in d['notes']:
   p=n.get('summary')
   if n.get('check')=='parcel' and isinstance(p,dict) and p.get('lat') is not None and p.get('lon') is not None and str(p.get('verification','')).startswith('ADDRESS_POINT_MATCHED') and (not p.get('address') or address_key(p['address'])==k):
    locations[(p['lon'],p['lat'])]=n
  if len(locations)==1:point=list(next(iter(locations)));point_ref=next(iter(locations.values())).get('source')
  elif k in recovery:point=recovery[k].get('xy');point_ref=recovery[k].get('source')
  overlay_point=point
  if not point and k in repair:point=(repair[k].get('point') or {}).get('xy');point_ref='School-only repaired location; not legal title'
  ov={}
  if overlay_point:
   for f,p in allout[k]:
    if list((p.get('point') or {}).get('xy') or [])==list(overlay_point):
     if f not in ov or p.get('checked_at','')>ov[f].get('checked_at',''):ov[f]=p
  cap=next((v for v in captures[k] if str(v['listing_id']) in ids and v['coverage']=='VISIBLE_MAIN_LISTING'),None)
  if not cap:cap=next((v for v in captures[k] if str(v['listing_id']) in ids),None)
  desc=cap['description'] if cap else (d['market'].get('listing_text') or '')
  desc=desc if isinstance(desc,str) else ('' if desc is None else str(desc))
  refs=[dict(year=v.get('year'),reference=v.get('reference'),level=v.get('level')) for v in ages[k] if v.get('level') in ('reported','confirmed') and v.get('year')]
  ba=d.get('building_age') or {}
  if ba.get('year'):refs.append(dict(year=ba['year'],reference='Canonical dossier building-age evidence',level=ba.get('status')))
  # Explicit property-built statement, not renovation, extension or approval date.
  import re
  for m in re.finditer(r'\b(?:property built|year built|construction year)\s*[: ]\s*((?:19|20)\d\d)\b',desc,re.I):
   refs.append(dict(year=int(m[1]),reference=(cap or {}).get('url'),level='reported'))
  years={r['year'] for r in refs if isinstance(r['year'],int) and 1700<=r['year']<=int(run[:4])};year=next(iter(years)) if len(years)==1 and ba.get('status')!='CONFLICT' else None
  f=d['fields'];hazards=[dict(check=n['check'],status=n['summary'].get('status'),source=n.get('source'),date=n.get('date')) for n in d['notes'] if n.get('check') in ('flood','bushfire') and isinstance(n.get('summary'),dict)]
  hz_status=hz.resolve(d,k,hazard_cache)
  hazards=[dict(check=f,status='MAPPED AT ADDRESS POINT' if z['code']=='H' else 'NO INTERSECTION AT ADDRESS POINT — NOT CLEARED' if z['code']=='N' else 'UNKNOWN',source=(z.get('fresh') or {}).get('source') or (z.get('archived_map') or {}).get('source'),date=(z.get('fresh') or {}).get('checked_at') or (z.get('archived_map') or {}).get('date'),conflict=z['conflict']) for f,z in hz_status.items()]
  sc=next((schools[i] for i in ids if schools.get(i)),{}) or {}
  yield k,dict(address=d['address'],kind=d.get('category'),cards=cs,availability=d['availability'],address_point=point,address_ref=point_ref,address_location=scoped.get(k,{}),commute=f.get('commute',{}).get('value'),commute_ref=f.get('commute',{}).get('source'),year=year,year_refs=refs,blockers=d['blockers'],hazards=hazards,description=desc,description_ref={key:v for key,v in (cap or {}).items() if key!='description'},full_description=bool(cap and cap['coverage']=='VISIBLE_MAIN_LISTING'),school=sc,nearby_crime=d.get('nearby_crime_hotspots') or {},overlays=ov,area_comparables=(d['market'].get('independent_market') or {}).get('valuation'),owner_flags=d.get('review_flags',[]))
def sample(keys,rank,blind,seed):
 rng=random.Random(seed);out={}
 def take(label,ks,n=10):
  for k in [k for k in ks if k not in out][:n]:out[k]=label
 groups=lambda g:sorted([k for k in keys if rank[k]['group']==g],key=lambda k:rank[k]['scorerank'])
 h,t=groups('House'),groups('Townhouse')
 take('top_house',h);take('top_townhouse',t)
 middle=h[len(h)//3:2*len(h)//3]+t[len(t)//3:2*len(t)//3];rng.shuffle(middle);take('middle_rank',middle)
 lower=h[2*len(h)//3:]+t[2*len(t)//3:];rng.shuffle(lower);take('lower_rank',lower)
 held=[k for k in keys if rank[k]['group'] not in ('House','Townhouse')];rng.shuffle(held);take('held_or_excluded',held)
 rest=list(keys);rng.shuffle(rest);take('random_remaining',rest)
 return out
def sensitivity(rank):
 result={}
 for group in ('House','Townhouse'):
  pool={k:v for k,v in rank.items() if v['group']==group}
  if not pool:continue
  base=sorted(pool,key=lambda k:(pool[k]['scorerank'],k))[:10];factors=sorted(set().union(*(v['parts'] for v in pool.values())))
  scenarios=[(f,m) for f in factors for m in (.8,1.2)];counts=collections.Counter();overlaps=[]
  for f,m in scenarios:
   order=sorted(pool,key=lambda k:(-sum(v*(m if p==f else 1) for p,v in pool[k]['parts'].items()),pool[k]['hi'] or 10**10,pool[k]['a']))[:10]
   counts.update(order);overlaps.append(len(set(base)&set(order)))
  result[group]=dict(scenarios=len(scenarios),worst_top10_overlap=min(overlaps),mean_top10_overlap=round(sum(overlaps)/len(overlaps),2),baseline=[dict(key=k,address=pool[k]['a'],top10_frequency=round(counts[k]/len(scenarios),3)) for k in base])
 return result
def integrity(c,packets):
 # Check archived response bytes against recorded digests, not live factual correctness.
 refs=set()
 for e in packets:
  for q in e['overlays'].values():
   for f in ('document_digest','id_query_digest'):
    if q.get(f):refs.add(q[f])
   for m in q.get('matches',[]):
    if m.get('document_digest'):refs.add(m['document_digest'])
   for m in q.get('nearest',[]):
    if m.get('document_digest'):refs.add(m['document_digest'])
 result=collections.Counter()
 for sha in refs:
  row=c.execute('select response_gzip,uncompressed_bytes from monitor_site_source_documents where digest=?',(sha,)).fetchone()
  if not row:result['not_in_site_document_store']+=1;continue
  try:b=gzip.decompress(row[0]);ok=len(b)==row[1] and hashlib.sha256(b).hexdigest()==sha
  except Exception:ok=False
  result['digest_verified' if ok else 'digest_mismatch']+=1
 return dict(result)
def run():
 stamp=now()
 with closing(ro(DB)) as c,closing(ro(AGE)) as age:
  c.execute('BEGIN');age.execute('BEGIN')
  s=dict(c.execute('select name,value from monitor_state'));rid=s['inventory_review_id'];run_at=s['current_search_run']
  if rid!=s['published_review_id']:raise RuntimeError('Inventory and published review mismatch')
  raw=c.execute('select json_gzip,document_digest from monitor_documents join monitor_reviews on digest=document_digest where review_id=?',(rid,)).fetchone()
  doc=json.loads(gzip.decompress(raw[0]));assert doc['inventory_run']==run_at
  packets=dict(evidence(c,age,run_at,doc))
  blind={k:rules.assess(v) for k,v in packets.items()}
  seal=digest(blind);blind_file=OUT/'sealed'/f'{rid[:8]}-{seal[:12]}.json'
  # Commit blind results to separate artifact before ever querying the rank table.
  blind_record=dict(review=rid,inventory_run=run_at,blind_digest=seal,assessments=blind)
  write(blind_file,blind_record)
  rank=records(c,'select dwelling_key,assessment from monitor_home_decisions where review_id=? and version=?',(rid,'family-v2'))
  if set(rank)!=set(blind):raise RuntimeError('Rank snapshot does not cover same dossiers')
  rank_seal=digest(rank);run_id=rid[:8]+'-'+seal[:10]+'-'+rank_seal[:10];folder=OUT/run_id
  write(folder/'blind_assessments.json',blind_record)
  active=[k for k,e in packets.items() if e['availability']=='Observed in REA sale search; availability not independently verified']
  chosen=sample(active,rank,blind,int(rid[:12],16))
  # A reviewer sees no ranking, original score, sample strata or original disposition.
  order=list(chosen);random.Random(int(rid[-12:],16)).shuffle(order)
  write(folder/'reviewer_blind_packet.json',[dict(key=k,evidence=packets[k]) for k in order])
  top=[k for k,v in chosen.items() if v.startswith('top_')]
  hard=[k for k in rank if rank[k]['group'] in ('House','Townhouse') and blind[k]['hard']]
  missed=[k for k in active if rank[k]['group'] not in ('House','Townhouse') and blind[k]['verdict']=='DESKTOP_CANDIDATE']
  disagreements=[dict(key=k,address=packets[k]['address'],rank_group=rank[k]['group'],rank=rank[k]['scorerank'],sample=chosen.get(k),verdict=blind[k]['verdict'],hard=blind[k]['hard'],review=blind[k]['review'],positive=blind[k]['positive'],unknown=blind[k]['unknown']) for k in dict.fromkeys(list(chosen)+hard+missed)]
  neutral_violations=[]
  for k,r in rank.items():
   for f,z in r.get('overlay_ranking',{}).get('fields',{}).items():
    if z.get('evidence') in ('unavailable_neutral','partial_context') and z.get('points')!=0:neutral_violations.append([k,f,z['points']])
  # Audit the intake boundary separately; records omitted from the dossier are not silently ignored.
  intake=dict(c.execute('select reason,count(*) from monitor_intake_gate where run_at=? group by reason',(run_at,)))
  result=dict(id=run_id,created_at=stamp,review=rid,inventory_run=run_at,blind_digest=seal,rank_digest=rank_seal,all_dossiers=len(blind),active=len(active),sample=len(chosen),sample_strata=dict(collections.Counter(chosen.values())),desktop_verdicts=dict(collections.Counter(blind[k]['verdict'] for k in active)),top20_desktop_verdicts=dict(collections.Counter(blind[k]['verdict'] for k in top)),hard_exclusion_candidates=hard,possible_missed_candidates=missed,neutral_violations=neutral_violations,integrity=integrity(c,[packets[k] for k in chosen]),sensitivity=sensitivity(rank),intake_counts=intake,disagreements=disagreements,external_source_verification='NOT_PERFORMED',physical_inspection='NOT_PERFORMED',true_precision=None,true_missed_opportunity_rate=None,benchmark_accuracy=None,quality_status='PENDING_INDEPENDENT_SOURCE_AND_HUMAN_REVIEW')
  write(folder/'comparison.json',result)
  with closing(audit_db()) as a,a:a.execute('INSERT OR IGNORE INTO runs VALUES(?,?,?,?,?)',(run_id,stamp,rid,seal,canonical(result)))
  report(result,folder)
  write(OUT/'latest.json',dict(id=run_id,path=str(folder),summary={k:v for k,v in result.items() if k not in ('disagreements','sensitivity','hard_exclusion_candidates','possible_missed_candidates')}))
  print(json.dumps({k:v for k,v in result.items() if k not in ('disagreements','sensitivity','hard_exclusion_candidates','possible_missed_candidates')},indent=2));print('Hard conflicts',len(hard),'possible missed',len(missed),'report',folder/'report.html')
def report(r,folder):
 e=lambda v:html.escape(str(v))
 rows=[]
 for v in r['disagreements']:
  rows.append('<tr>'+''.join('<td>'+e(x)+'</td>' for x in (v['address'],v['sample'] or 'additional flag',v['rank_group'],v['rank'],v['verdict'],'; '.join(v['hard']+v['review']),' ; '.join(v['positive'])))+'</tr>')
 body='<h1>Independent property quality audit</h1><p>Archived evidence only — no live availability, building inspection, independently established market value or externally adjudicated suitability. Do not interpret automated agreement as real recommendation quality.</p>'
 body+='<h2>Initial desktop findings</h2><p>'+e(r['quality_status'])+'</p><pre>'+e(json.dumps({k:v for k,v in r.items() if k not in ('disagreements','sensitivity','hard_exclusion_candidates','possible_missed_candidates')},indent=2))+'</pre>'
 body+='<p>Possible hard conflicts: '+str(len(r['hard_exclusion_candidates']))+'; possible missed candidates: '+str(len(r['possible_missed_candidates']))+'. All require independent source and contextual review.</p><h2>Weight sensitivity ±20% one factor at a time</h2><pre>'+e(json.dumps(r['sensitivity'],indent=2))+'</pre>'
 body+='<h2>Stratified sample and extra disagreement leads</h2><table><thead><tr>'+''.join('<th>'+x+'</th>' for x in ('Address','Sample','Original group','Rank','Blind verdict','Concerns','Strengths'))+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table><p>Independent reviewer: open reviewer_blind_packet.json without viewing this comparison. Record source URLs, actual quoted evidence, review date, confidence and suitability; never guess. Unreviewed properties do not count as validated.</p>'
 (folder/'report.html').write_text('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Property quality audit</title><style>body{font:15px system-ui;max-width:1250px;margin:24px auto;padding:0 16px;color:#18302d}table{border-collapse:collapse;width:100%}td,th{border-bottom:1px solid #ccc;text-align:left;padding:8px;vertical-align:top}th{background:#e2eeea}pre{white-space:pre-wrap;background:#f3f5f5;padding:16px}</style>'+body)
def main():
 p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True);sub.add_parser('run')
 j=sub.add_parser('judge');j.add_argument('run_id');j.add_argument('key');j.add_argument('verdict',choices=['SUITABLE','UNSUITABLE','UNCERTAIN']);j.add_argument('--reviewer',required=True);j.add_argument('--evidence',required=True)
 b=sub.add_parser('benchmark');b.add_argument('key');b.add_argument('address');b.add_argument('verdict',choices=['ACCEPTED','REJECTED','UNCERTAIN']);b.add_argument('--evidence',required=True)
 sub.add_parser('status');sub.add_parser('performance');a=p.parse_args()
 if a.cmd=='run':return run()
 if a.cmd=='performance':
  from recommendation_outcome_agent import performance
  with closing(ro(DB)) as c:q=performance(c)
  with closing(audit_db()) as c:q['family_suitability_feedback']={'inspection_or_owner_benchmarks':c.execute('select count(*) from benchmarks').fetchone()[0],'independent_judgments':c.execute('select count(*) from judgments').fetchone()[0],'scope':'Separate from sale price; no automatic suitability labels.'}
  write(OUT/'outcome_performance_current.json',q);print(json.dumps(q,indent=2));return
 with closing(audit_db()) as c,c:
  if a.cmd=='judge':
   if not a.evidence.strip():raise ValueError('Evidence required')
   row=c.execute('select result from runs where id=?',(a.run_id,)).fetchone()
   if not row or a.key not in {v['key'] for v in json.loads(row[0])['disagreements']}:raise ValueError('Unknown audit run/property')
   c.execute('insert into judgments(run_id,dwelling_key,reviewer,verdict,evidence,observed_at) values(?,?,?,?,?,?)',(a.run_id,a.key,a.reviewer,a.verdict,a.evidence,now()))
  elif a.cmd=='benchmark':
   if not a.evidence.strip():raise ValueError('Actual inspection or owner decision evidence required')
   c.execute('insert into benchmarks(dwelling_key,address,verdict,evidence,observed_at) values(?,?,?,?,?)',(a.key,a.address,a.verdict,a.evidence,now()))
  else:
   latest=json.loads((OUT/'latest.json').read_text());rid=latest['id']
   r=json.loads((Path(latest['path'])/'comparison.json').read_text())
   judgments={}
   for key,reviewer,verdict in c.execute('select dwelling_key,reviewer,verdict from judgments where run_id=? order by id',(rid,)):
    judgments.setdefault(key,{})[reviewer]=verdict
   resolved={key:next(iter(set(v.values()))) if len(set(v.values()))==1 else 'UNCERTAIN' for key,v in judgments.items()}
   top={v['key'] for v in r['disagreements'] if str(v['sample']).startswith('top_')}
   sampled={v['key'] for v in r['disagreements'] if v['sample']}
   reviewed_top=collections.Counter(resolved[k] for k in top if k in resolved)
   reviewed_sample=collections.Counter(resolved[k] for k in sampled if k in resolved)
   # Unknown or disputed verdicts cannot count as validated suitability.
   decisive=reviewed_top['SUITABLE']+reviewed_top['UNSUITABLE']
   print(json.dumps(dict(run=rid,reviewer_judgments=dict(reviewed_sample),sample_reviewed=sum(reviewed_sample.values()),sample_size=len(sampled),top20_reviewed=sum(reviewed_top.values()),top20_verdicts=dict(reviewed_top),top20_suitability_fraction=reviewed_top['SUITABLE']/len(top) if decisive==len(top) and top else None,owner_benchmarks=c.execute('select count(*) from benchmarks').fetchone()[0],quality_status='REVIEW_REQUIRED' if decisive!=len(top) or len(resolved.keys()&sampled)!=len(sampled) else 'JUDGMENTS_AVAILABLE_FOR_OWNER_REVIEW',note='Reviewer verdicts are recorded claims; inspect citations and resolve disagreements. Stratified samples do not establish a population missed-opportunity rate.'),indent=2))
if __name__=='__main__':main()
