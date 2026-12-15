"""Create a dated combined owner report from current family output and matched independent audit."""
import json,re,html,sqlite3,collections,hashlib,gzip
from pathlib import Path
from listing_facts import address_key
p=Path('reports')
latest=json.loads((p/'property_quality_audit/latest.json').read_text());a=Path(latest['path'])
raw=(p/'family_home_review_current.html').read_text()
match=re.search(r'<script type="application/json" id="data">(.*?)</script>',raw,re.S)
rows=json.loads(match.group(1));q=json.loads((a/'comparison.json').read_text());b=json.loads((a/'blind_assessments.json').read_text())['assessments']
h=json.loads((p/'hazard_reconciliation_20261215.json').read_text())
with sqlite3.connect('file:data/search_twice_weekly/listing_history.sqlite?mode=ro',uri=True) as c:
 state=dict(c.execute('select name,value from monitor_state'))
 assert h['review']==q['review']==state['inventory_review_id']
 decisions={k:json.loads(v) for k,v in c.execute('select dwelling_key,assessment from monitor_home_decisions where review_id=?',(q['review'],))}
 receipts=json.loads(gzip.decompress(Path(h['raw_archive']).read_bytes()));by_digest={}
 for r in receipts:
  digest=r.pop('digest');assert digest==hashlib.sha256(json.dumps(r,sort_keys=True).encode()).hexdigest();by_digest[digest]=r
 for k,f,z in c.execute('select dwelling_key,field,payload from monitor_hazard_reconciliation'):
  z=json.loads(z)
  if z['code'] in ('N','H'):
   r=by_digest[z['receipt']];assert r['field']==f and z['point'] in r['points']
   assert (z['code']=='H')==bool(r['response'].get('features') or r['response'].get('count'))
 assert c.execute('pragma quick_check').fetchone()[0]=='ok'
n=0
for x in rows:
 if x.get('intake'):continue
 k=address_key(x['a']);v=b[k];d=decisions[k];n+=1
 assert x['g']==d['group']
 x['data'].insert(2,['Independent audit',v['verdict'].replace('_',' ')])
 for key,label in [('hard','Auditor hard concerns'),('review','Auditor review concerns'),('positive','Auditor positive evidence'),('unknown','Auditor unresolved evidence')]:
  if v.get(key):x['data'].insert(3,[label,' · '.join(v[key])])
assert n==768 and len(rows)==1636
rows.sort(key=lambda x:(0 if x['g']=='House' else 1 if x['g']=='Townhouse' else 2 if not x.get('intake') else 3,x.get('rank') or 9999,x['g'],x['a']))
encoded=json.dumps(rows,separators=(',',':'),ensure_ascii=False).replace('<',r'\u003c')
raw=raw[:match.start(1)]+encoded+raw[match.end(1):]
def esc(x):return html.escape(str(x))
panel='<section class="web" id="independent-audit"><h2>Hazard reconciliation and independent verifier • 15 December 2026</h2><p>Inventory 14 December 10:06 AEDT. Fresh official flood and bushfire point checks on 697 dossiers at 683 distinct points using 484 successful grouped/exact queries; 71 dossiers without usable official points. Flood: 694 no hit, 3 hits; bushfire: 621 no hit, 76 hits. No disagreements with comparable archived official results. Seven newly evidenced bushfire hits now held. Four old map labels confused contract warnings with actual map intersections; contract restrictions remain separate and valid pending verification. Ermington: no point hit in either layer; contract Lot 20 SP67678 flood planning, PMF and drainage hold remains. Not parcel, council or insurance clearance.</p><p>Independent auditor screened all 768, with 60 in stratified sample. 23 desktop candidates, 371 review required, 291 outside preference among 685 active. Top 20: 9 desktop candidates and 11 review required; '+str(len(q['hard_exclusion_candidates']))+' detected hard conflicts, '+str(len(q['possible_missed_candidates']))+' possible missed leads. No independent external-source/human inspection in this audit. '+str(q['integrity']['digest_verified'])+' source digests verified; '+str(q['integrity']['not_in_site_document_store'])+' not found. All 768 individual auditor verdicts shown. 104 houses and 68 townhouses; ranks unchanged within these groups. 868 excluded intake records visible separately. No fabricated rank or hazard clearance.</p><p><strong>Possible missed leads:</strong> '+esc('; '.join(q['possible_missed_candidates']))+'.</p><p><a href="#explore">Explore all properties</a> · <a href="#audit">Ranking methodology</a></p></section>'
raw=raw.replace('<main>','<main>'+panel,1)
dest=p/'NSW_Full_Ranked_Property_Report_2026-12-15_Hazard_Corrected.html'
dest.write_text(raw);print('combined',dest,dest.stat().st_size,'verified',n,'auditor',q['id'],'receipt hashes',len(by_digest))
for x in rows:
 if '20/46 Stewart' in x['a']:print(x['a'],x['g'],[(k,v) for k,v in x['data'] if k=='Map screening' or k=='Property-specific hold'])
