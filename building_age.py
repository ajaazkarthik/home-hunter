"""Canonical building-age checklist and persistent exact-property evidence cache.
No network on report rendering or planning. Agent-guided actions are explicitly scoped.
Do not turn a provider claim, approval, strata registration or photo into a certified year.
"""
import argparse,datetime,json,re,sqlite3, pathlib,sys
from collections import Counter
from listing_facts import address_key
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DB=ROOT/'data/building_age_cache.sqlite'
QUEUE=ROOT/'data/building_age_agent_queue_current.json'
SOURCES={
 'listing':('Existing listing facts / agent description','Read existing listing facts; individual authorised listing only, no bulk portal crawl.'),
 'cotality':('Cotality PropertyValue','Guided exact public property profile; record year or blank; no restricted extraction.'),
 'onthehouse':('OnTheHouse','Guided exact profile or public search evidence; record year or blank.'),
 'aussie':('Aussie Homes','Guided exact profile; record reported year or blank.'),
 'propertycom':('Property.com.au','Guided exact public profile; record year or blank.'),
 'domain':('Domain','Guided permitted public profile/search evidence only; no scraping or unlicensed API.'),
 'propradar':('PropRadar public property profile','Guided public exact-address profile; reported year only; no restricted extraction.'),
 'commbank':('CommBank Property Insights','Manual individual free report only; Cotality automated extraction prohibited. Do not submit contacts/consent or buy reports.'),
 'parcel':('NSW official parcel / address','Reuse exact official address point, verified DP/SP; do not use suburb centroid or range substitution.'),
 'strata':('NSW StrataHub','Use cached scheme or exact official SP lookup; registration is not build year.'),
 'oc':('NSW Planning Portal OC','Use nsw_certificate_lookup.py OC with exact postcode, verified council, relevant years from 2019. Record scanned scope, not statewide no-match.'),
 'cc':('NSW Planning Portal CC','Use nsw_certificate_lookup.py OnlineCC; approval not completion.'),
 'da':('NSW Planning Portal DA','Use documented public DA API; validate filters and scope before use.'),
 'cdc':('NSW Planning Portal CDC','Use documented public CDC API; validate filters and scope before use.'),
 'council':('Local council development register','Guided exact-property historic DA/CC/OC lookup; no paid or private records without permission.'),
 'imagery':('NSW historical imagery / Look Back NSW','Use exact parcel point and centered imagery; verify building footprint continuity, blank tiles and dates; record interval or unknown.'),
 'lrs':('NSW LRS free plan inquiry','Guided DP registration date; subdivision only, not construction.'),
 'sales':('NSW Valuer General sales history','Use existing exact lot/address residence and vacant-land transactions; no sale-date-as-build-year.'),
 'sydmap':('SydMap building-age data','Check geographic coverage; inner Sydney only, distinguish estimate from primary records.'),
}
TERMINAL={'EVIDENCE','NO_MATCH','NOT_APPLICABLE','BLOCKED','UNAVAILABLE'}
def today():return datetime.datetime.now(ZoneInfo('Australia/Sydney')).date().isoformat()
def read(p,default):
 try:return json.loads(p.read_text())
 except (OSError,ValueError):return default
def key(a):
 # Preserve unit, street and locality; postcode checked when supplied, not a separate cache per listing.
 if not isinstance(a,str) or not re.match(r'^\s*(?:unit\s+)?\d[\w /–—-]*\s+[^,]+,\s*[A-Za-z]',a,re.I):return None
 return address_key(a)
def pc(a):
 m=re.search(r'\b(\d{4})\s*$',a or '');return m[1] if m else ''
def connect(path=DB):
 c=sqlite3.connect(path,timeout=15);c.execute('PRAGMA busy_timeout=15000')
 c.execute('CREATE TABLE IF NOT EXISTS observations (key TEXT, source TEXT, fingerprint TEXT, payload TEXT, PRIMARY KEY(key,source,fingerprint))')
 c.execute('CREATE TABLE IF NOT EXISTS one_time_age_review (key TEXT PRIMARY KEY, reviewed_on TEXT NOT NULL, payload TEXT NOT NULL)')
 return c
def closed_review(c,address):
 row=c.execute('SELECT payload FROM one_time_age_review WHERE key=?',(key(address),)).fetchone()
 return json.loads(row[0]) if row else None
def add(c,address,source,status,reference,detail,observed_on=None,year=None,level='support',scope=None):
 if not key(address) or source not in SOURCES or status not in TERMINAL or not reference or not detail:raise ValueError('exact address, known source, terminal status, reference and detail required')
 day=observed_on or today()
 if datetime.date.fromisoformat(day)>datetime.date.fromisoformat(today()):raise ValueError('future evidence')
 if year is not None and (type(year) is not int or not 1700<=year<=int(today()[:4])):raise ValueError('invalid year')
 if level not in ('support','reported','confirmed'):raise ValueError('invalid level')
 if level=='confirmed' and (status!='EVIDENCE' or year is None or scope!='current dwelling' or not pc(address) or source not in ('oc','council','listing')):raise ValueError('confirmation requires reviewed primary document for current dwelling')
 if status!='EVIDENCE' and year is not None:raise ValueError('no year from failed lookup')
 row=dict(address=address,source=source,status=status,reference=reference,detail=detail,observed_on=day,year=year,level=level,scope=scope)
 # Deduplicate repeat imports; preserve original observation date and history.
 import hashlib
 fp=hashlib.sha256(json.dumps({k:v for k,v in row.items() if k!='address' and (k!='observed_on' or status=='UNAVAILABLE')},sort_keys=True).encode()).hexdigest()
 c.execute('INSERT OR IGNORE INTO observations VALUES (?,?,?,?)',(key(address),source,fp,json.dumps(row,sort_keys=True)))
 return row
def records(c,address):
 if not key(address):return []
 rows=[json.loads(x[0]) for x in c.execute('SELECT payload FROM observations WHERE key=? ORDER BY rowid',(key(address),))]
 return [r for r in rows if not(pc(address) and pc(r['address']) and pc(address)!=pc(r['address']))]
def assess(rows,kind='',address='',facts=()):
 # Existing facts are not certified; conflicting reports remain visible.
 rows=list(rows)
 for f in facts:
  y=f.get('year')
  if str(y).isdigit() and 1700<=int(y)<=int(today()[:4]):
   rows.append(dict(source='listing',status='EVIDENCE',level='reported',year=int(y),reference=f.get('source') or 'existing listing fact',detail='Recorded listing year, not a certified completion date',observed_on=f.get('date') or today(),address=address))
 years=sorted({r['year'] for r in rows if r.get('year') is not None and r.get('level') in ('reported','confirmed')})
 confirmed=sorted({r['year'] for r in rows if r.get('level')=='confirmed' and r.get('year') is not None})
 # Never silently keep old confirmed year when new contradictory/rebuild evidence appears.
 invalid=any(r.get('scope')=='rebuild or identity conflict' for r in rows) or len({pc(r.get('address','')) for r in rows if pc(r.get('address',''))})>1
 status='CONFLICT' if len(years)>1 or invalid else 'CONFIRMED' if confirmed else 'REPORTED' if years else 'UNKNOWN'
 latest={}
 for r in sorted(rows,key=lambda x:x.get('observed_on','')):latest[r['source']]=r
 # A street-address miss must not overwrite a positive exact cadastral plan join.
 positive=[r for r in rows if r['source']=='strata' and r['status']=='EVIDENCE' and isinstance(r.get('detail'),dict)]
 joined=[r for r in positive if 'cadastral plan' in str(r['detail'].get('match',''))]
 candidates=joined or positive
 plans={r['detail'].get('plan') or r['detail'].get('planlabel') for r in candidates}
 proxy=None
 if len(plans)==1 and candidates:
  r=candidates[-1];d=r['detail'];date=d.get('registered') or d.get('registration_date')
  if isinstance(date,str) and re.fullmatch(r'\d{4}-\d{2}-\d{2}',date):
   latest['strata']=r
   proxy=dict(year=int(date[:4]),registered=date,plan=next(iter(plans)),basis='NSW strata scheme registration; approximate age indicator, not construction year',flag=d.get('flag'),reference=r['reference'])
 attached=bool(re.search(r'townhouse|villa|unit|apartment|duplex|terrace|semi',kind,re.I) or '/' in address.split(',')[0])
 checklist=[]
 for sid,(label,action) in SOURCES.items():
  r=latest.get(sid);state='PENDING'
  if status=='CONFIRMED':state='CACHED_CONFIRMED'
  elif sid=='strata' and not attached and any(x.get('source')=='parcel' and 'DP' in str(x.get('detail')) and 'SP' not in str(x.get('detail')) for x in rows):state='NOT_APPLICABLE'
  elif r:
   state=r['status']
   # no-match/blocked attempts stay cached until new evidence; unavailable transient retries after 30 days.
   if state=='UNAVAILABLE':
    try:
     if (datetime.date.fromisoformat(today())-datetime.date.fromisoformat(r['observed_on'])).days>=30:state='PENDING'
    except ValueError:state='PENDING'
  extra={}
  if status!='CONFIRMED' and sid in ('oc','cc','da','cdc'):
   # A single dated negative cannot stand for the whole source. Explicit guided disposition
   # may explain why a smaller scope is sufficient (e.g. original pre-2019 build).
   windows=[x for x in rows if x['source']==sid and isinstance(x.get('detail'),dict) and isinstance(x['detail'].get('year'),int)]
   covered=sorted({x['detail']['year'] for x in windows if x['detail'].get('complete')})
   all_years=list(range(2019,int(today()[:4])+1))
   extra={'covered_years':covered,'remaining_available_years':[y for y in all_years if y not in covered]}
   if (r in windows or (r and r.get('scope')=='additional local match only')) and extra['remaining_available_years']:state='PARTIAL'
  checklist.append(dict(source=sid,name=label,status=state,action=action,observation=r,**extra))
 pending=[r['source'] for r in checklist if r['status'] in ('PENDING','PARTIAL')]
 return dict(status=status,year=years[0] if len(years)==1 and status in ('CONFIRMED','REPORTED') else None,years=years,checklist=checklist,pending=pending,
             complete=not pending,unresolved=status in ('UNKNOWN','CONFLICT'),strata_age_proxy=proxy,age_coverage=('CONFLICT' if status=='CONFLICT' else status if status!='UNKNOWN' else 'STRATA_PROXY_FLAGGED' if proxy and proxy.get('flag') else 'STRATA_PROXY' if proxy else 'UNKNOWN'),observations=rows,cache_policy='Confirmed years permanent unless contradictory or rebuild evidence; prior source outcomes retained.')
def import_existing(c,root=ROOT):
 # Only real observed rows, never mark co-mentioned providers individually checked.
 d=read(root/'data/building_age_observations_current.json',{})
 for r in d.get('rows',[]):
  a=r.get('address');p=r.get('provider','');s=r.get('summary');u=r.get('source','');day=r.get('observed_on')
  if not key(a) or not s or not u:continue
  if 'StrataHub' in p:src='strata'
  elif 'imagery' in p:src='imagery'
  elif 'profile' in p.lower():
   src=next((v for text,v in [('propertyvalue.com.au','cotality'),('onthehouse.com.au','onthehouse'),('property.com.au','propertycom'),('domain.com.au','domain'),('realestate.com.au','listing'),('aussie','aussie')] if text in u),None)
  else:continue
  if not src:continue
  y=s.get('reported_year') if isinstance(s,dict) else None
  add(c,a,src,'EVIDENCE',u,s,day,y,'reported' if y else 'support')
  if isinstance(s,dict) and s.get('prior_agent_fact_sheet'):
   add(c,a,'listing','EVIDENCE','Prior agent fact sheet in master property research',s,day,int(s['prior_agent_fact_sheet']),'reported')
 # Existing cached scheme matches preserve original date, no new network.
 strata=read(root/'data/search_twice_weekly/strata_register.json',{}).get('records',{})
 for r in strata.values():
  a=r.get('address');s=r.get('status')
  # Cache keyed by building: do not apply to a different unit as confirmed.
  if key(a) and s in ('MATCHED','NO_MATCH','AMBIGUOUS'):
   add(c,a,'strata','EVIDENCE' if s=='MATCHED' else 'NO_MATCH' if s=='NO_MATCH' else 'UNAVAILABLE',r.get('source') or 'NSW StrataHub',r,r.get('checked_on'))
 # Existing framework parcel evidence is exact-property scoped. Never use a base-building
 # result for a different unit or a number-range substituted by the old lookup route.
 checks=read(root/'data/search_twice_weekly/framework_checks.json',{})
 for a,v in checks.items():
  if not key(a):continue
  for n in v.get('notes',[]):
   d=n.get('summary')
   if n.get('check')!='parcel' or not isinstance(d,dict):continue
   if d.get('verification','').startswith('ADDRESS_POINT_MATCHED') and address_key(d.get('official_address',''))==key(a):
    add(c,a,'parcel','EVIDENCE',n.get('source') or 'NSW Spatial Services',d,n.get('date') or v.get('date') or today())
 c.commit()
def snapshot(index,keys,db_path=None,write=False):
 # Offline report reads only. Persistent cache created only by explicit stage or live review.
 root=index.root;path=db_path or root/'data/building_age_cache.sqlite'
 c=connect(path) if write else sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True) if path.exists() else None
 try:
  if write:import_existing(c,root)
  out={}
  strata_cache=read(root/'data/search_twice_weekly/strata_register.json',{}) if write else {}
  for k in keys:
   facts=index.facts[k];a=facts[-1]['address'];kind=next((str(f['type']) for f in reversed(facts) if f.get('type')),'')
   if not key(a):continue
   if write:
    from twice_weekly import strata_register
    if strata_register.is_strata(a,kind):
     sp=strata_register.cached(a,strata_cache)
     if sp and sp.get('status') in ('MATCHED','NO_MATCH','AMBIGUOUS'):
      add(c,a,'strata','EVIDENCE' if sp['status']=='MATCHED' else 'NO_MATCH' if sp['status']=='NO_MATCH' else 'UNAVAILABLE',sp.get('source') or 'NSW StrataHub',{'scope':'base building or scheme only, not individual lot or year',**sp},sp.get('checked_on'))
    for f in facts:
     y=f.get('year')
     if str(y).isdigit() and 1700<=int(y)<=int(today()[:4]):
      add(c,a,'listing','EVIDENCE',f.get('source') or 'Existing facts','Recorded listing year, not a certified completion date',f.get('date') or today(),int(y),'reported')
    for n in index.notes[k]:
     s=n.get('summary')
     if n.get('check')=='parcel' and isinstance(s,dict) and s.get('verification','').startswith('ADDRESS_POINT_MATCHED') and s.get('official_address') and address_key(s['official_address'])==address_key(a):
      add(c,a,'parcel','EVIDENCE',n.get('source') or 'NSW Spatial Services',s,n.get('date') or today())
   out[k]=assess(records(c,a) if c else [],kind,a,facts)
  if write:c.commit()
  return out
 finally:
  if c:c.close()
def queue_for(index,keys,path=QUEUE,db_path=None):
 ages=snapshot(index,keys,db_path,write=True)
 # Once a deep attempt has been recorded, preserve outstanding evidence gaps but
 # do not turn them into repeated research tasks or report-completion failures.
 with connect(db_path or index.root/'data/building_age_cache.sqlite') as c:
  for k,v in ages.items():
   prior=closed_review(c,index.facts[k][-1]['address'])
   if prior:
    v['one_time_review']=prior
    v['unsearched_sources']=v['pending']
    v['pending']=[];v['complete']=True
 out={'generated':today(),'scope':'Exact admitted dwellings only; unresolved addresses must be disclosed separately','counts':dict(Counter(a['status'] for a in ages.values())),
      'complete':all(a['complete'] for a in ages.values()),'unresolved_age_count':sum(a['unresolved'] for a in ages.values()),'age_coverage_counts':dict(Counter(a['age_coverage'] for a in ages.values())),'rows':[dict(address=index.facts[k][-1]['address'],**v) for k,v in ages.items()]}
 path.parent.mkdir(parents=True,exist_ok=True)
 import tempfile,os
 with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:json.dump(out,f,indent=1);tmp=f.name
 os.replace(tmp,path)
 return ages,out
def render(a,E):
 if not a:return ''
 head='Building age: '+a['status']+(f" {a['year']}" if a.get('year') else '')
 if a.get('strata_age_proxy'):
  proxy=a['strata_age_proxy'];head+=f" | Strata registered {proxy['year']} (age proxy, not build year)"+(' — possible re-registration' if proxy.get('flag') else '')
 return '<details open><summary><b>'+E(head)+'</b> · '+E('Cached evidence; further age research paused')+'</summary><ul>'+''.join('<li>'+E(x['name'])+' — '+E(x['status'])+(' · '+E(x['observation']['detail'])+' · '+E(x['observation']['reference']) if x.get('observation') else ' · '+E(x['action']))+'</li>' for x in a['checklist'])+'</ul></details>'
def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='cmd',required=True)
 a=sub.add_parser('plan');a.add_argument('addresses',nargs='*');a.add_argument('--input');a.add_argument('--inventory',action='store_true')
 a=sub.add_parser('record');a.add_argument('address');a.add_argument('source',choices=SOURCES);a.add_argument('status',choices=TERMINAL);a.add_argument('--reference',required=True);a.add_argument('--detail',required=True);a.add_argument('--year',type=int);a.add_argument('--level',choices=['reported','support','confirmed'],default='support');a.add_argument('--scope');a.add_argument('--date')
 a=sub.add_parser('show');a.add_argument('address')
 a=sub.add_parser('close-review',help='Record completion of one deep attempt, including unresolved outcomes');a.add_argument('address');a.add_argument('--scope',required=True)
 sub.add_parser('audit',help='Fail if the current age source queue is incomplete')
 a=sub.add_parser('sources');a.add_argument('addresses',nargs='+');a.add_argument('--images',action='store_true')
 a=sub.add_parser('certificates');a.add_argument('endpoint',choices=['OC','OnlineCC','OnlineDA','OnlineCDC']);a.add_argument('council');a.add_argument('year',type=int);a.add_argument('addresses',nargs='+')
 x=p.parse_args(argv)
 if x.cmd=='audit':
  q=read(QUEUE,{})
  print(json.dumps({'queue':str(QUEUE),'complete':bool(q.get('complete')),'counts':q.get('counts',{}),'unresolved_age_count':q.get('unresolved_age_count'),'unresolved_address_count':len(q.get('unresolved_address_inputs',[])),'pending_checks':sum(len(r.get('pending',[])) for r in q.get('rows',[]))}))
  return 0 if q.get('complete') else 2
 if x.cmd=='record':
  with connect() as c:print(json.dumps(add(c,x.address,x.source,x.status,x.reference,x.detail,x.date,x.year,x.level,x.scope)))
 elif x.cmd=='close-review':
  if not key(x.address):raise SystemExit('Exact address required')
  with connect() as c:
   assessment=assess(records(c,x.address),address=x.address)
   c.execute('INSERT OR IGNORE INTO one_time_age_review VALUES(?,?,?)',(key(x.address),today(),json.dumps(dict(address=x.address,scope=x.scope,age_status=assessment['status'],year=assessment['year'],remaining_source_gaps=assessment['pending']))))
   print(json.dumps(closed_review(c,x.address)))
 elif x.cmd=='certificates':
  from building_age_sources import certificate
  with connect() as c:
   todo=[a for a in x.addresses if not closed_review(c,a)]
   print(json.dumps(certificate(c,x.endpoint,x.council,x.year,todo) if todo else {'status':'ONE_TIME_REVIEW_CLOSED','network':False}))
 elif x.cmd=='sources':
  from building_age_sources import parcel_and_strata,sales,imagery
  with connect() as c:
   import_existing(c)
   for a in x.addresses:
    if closed_review(c,a):
     print(json.dumps({'address':a,'status':'ONE_TIME_REVIEW_CLOSED'}));continue
    if assess(records(c,a),address=a)['status']=='CONFIRMED':
     print(json.dumps({'address':a,'status':'CACHED_CONFIRMED'}));continue
    parcel=parcel_and_strata(c,a);sales(c,a);c.commit()
    print(json.dumps({'address':a,'parcel':parcel,'imagery':imagery(c,a) if x.images else 'not requested'}))
 elif x.cmd=='show':
  with connect() as c:print(json.dumps(assess(records(c,x.address),address=x.address),indent=2))
 else:
  from housing_sources import EvidenceIndex
  from listing_intake import read_input,listing_fields
  i=EvidenceIndex(ROOT);raw=[{'address':a} for a in x.addresses]
  if x.input:raw+=read_input(x.input)
  if x.inventory:raw+=read(ROOT/'data/property_first_candidates.json',{}).get('rows',[])
  keys=[];missing=[]
  for r in raw:
   f=listing_fields(r);a=f.get('address')
   if key(a):
    k=i.key(a);i.add(f,'Age plan input',f.get('observed_on') or today())
    if k not in keys:keys.append(k)
   else:missing.append(r.get('address') or r.get('url') or 'address withheld')
  if not keys:raise SystemExit('No exact addresses supplied')
  _,q=queue_for(i,keys);q['unresolved_address_inputs']=missing
  if missing:
   q['complete']=False
   from building_age_sources import atomic
   atomic(QUEUE,q)
  print(json.dumps({'counts':q['counts'],'complete':q['complete'],'queue':str(QUEUE),'properties':len(keys),'pending_checks':sum(len(r['pending']) for r in q['rows'])}))
if __name__=='__main__':raise SystemExit(main())
