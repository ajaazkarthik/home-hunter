"""Private property school evidence. Local-only lookup after one-time data import.
Never interpret ICSEA/FOEI as an academic rating or infer catchment from school suburb.
"""
import csv,json,sqlite3,pathlib,re,math,statistics,functools,datetime,zipfile,xml.etree.ElementTree as ET
from collections import defaultdict,Counter
from contextlib import closing
from listing_facts import address_key
ROOT=pathlib.Path(__file__).resolve().parent
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
DIR=ROOT/'data/school_metrics'
MASTER='https://data.nsw.gov.au/data/dataset/78c10ea3-8d04-4c9c-b255-bbf8547e37e7/resource/3e6d5f6a-055c-440d-a690-fc0537c31095/download/master_dataset.csv'
STATE='https://www.acara.edu.au/reporting/national-report-on-schooling-in-australia/naplan-national-results'
PARTIAL='https://twohelixes.com/datasets/nsw_schools'
FINDER='https://schoolfinder.education.nsw.gov.au/'
def norm(x):return ' '.join(re.sub(r'[^a-z0-9 ]',' ',str(x or '').casefold()).split())
def num(x):
 try:
  n=float(x);return n if math.isfinite(n) else None
 except (ValueError,TypeError):return None
def locality(a):return re.sub(r'\s+(?:NSW\s+)?\d{4}$','',str(a).split(',')[-1].strip(),flags=re.I)
def usable_address(a):
 return bool(re.match(r'^\s*(?:unit\s+)?\d[\w /–—-]*\s+[^,]+,\s*[A-Za-z]',str(a or ''),re.I)) and 'address available' not in str(a).lower()
def stage(s):
 return ['primary'] if s in ('Primary School','Infants School') else ['secondary'] if s=='Secondary School' else ['primary','secondary'] if s=='Central/Community School' else []
def state_benchmarks(p):
 ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
 with zipfile.ZipFile(p) as z:
  strings=[''.join(x.itertext()) for x in ET.fromstring(z.read('xl/sharedStrings.xml'))]
  out=[]
  with z.open('xl/worksheets/sheet3.xml') as f:
   for _,row in ET.iterparse(f,events=['end']):
    if row.tag!=ns+'row':continue
    cells={}
    for c in row:
     v=c.find(ns+'v')
     if v is not None:cells[re.sub(r'\d+','',c.attrib['r'])]=strings[int(v.text)] if c.get('t')=='s' else v.text
    if cells.get('D')=='New South Wales' and cells.get('E')==cells.get('F')=='All' and cells.get('A') in ('2025','2026'):
     if num(cells.get('K')) is not None:out.append(dict(year=int(cells['A']),grade=int(cells['B']),domain=cells['C'].lower(),mean=round(float(cells['K']),1),strong_pct=round(float(cells['T']),1),population='NSW all sectors, all students',source=STATE))
    row.clear()
 assert len(out)==40,(len(out),'expected 2 years x 4 grades x 5 domains')
 return out
def import_data():
 rows=list(csv.DictReader((DIR/'master.csv').open(encoding='utf-8-sig')))
 assert len(rows)>2000 and len({x['School_code'] for x in rows})==len(rows)
 benches=state_benchmarks(DIR/'naplan_state_2026.xlsx')
 b={(x['year'],x['grade'],x['domain']):x for x in benches}
 partial=list(csv.DictReader((DIR/'naplan_partial_2025.csv').open(encoding='utf-8-sig')))
 idx=defaultdict(list)
 for x in partial:
  if x['sector']=='Government' and x['results_status']=='collected':idx[norm(x['school_name']),norm(x['suburb']),x['postcode']].append(x)
 means={}
 for t in ('primary','secondary'):
  ss=[num(x['ICSEA_value']) for x in rows if stage(x['Level_of_schooling'])==[t] and num(x['ICSEA_value']) is not None and num(x['ICSEA_value'])>0]
  ff=[num(x['FOEI_Value']) for x in rows if stage(x['Level_of_schooling'])==[t] and num(x['FOEI_Value']) is not None and num(x['FOEI_Value'])>=0]
  means[t]=dict(icsea_mean=round(statistics.mean(ss),1),icsea_n=len(ss),foei_mean=round(statistics.mean(ff),1),foei_n=len(ff),basis='Unweighted mean across NSW government schools of same level with published values; background, not academic performance')
 schools={}
 for x in rows:
  st=stage(x['Level_of_schooling'])
  if not st:continue
  q=dict(code=x['School_code'],name=x['School_name'],suburb=x['Town_suburb'].strip(),postcode=x['Postcode'],level=x['Level_of_schooling'],subtype=x['School_subtype'],stages=st,website=x['Website'],lat=num(x['Latitude']),lon=num(x['Longitude']),icsea=num(x['ICSEA_value']),foei=num(x['FOEI_Value']),enrolment=num(x['latest_year_enrolment_FTE']),selective=x['Selective_school'],opportunity_class=x['Opportunity_class'],data_date=x['Date_extracted'],source=MASTER,naplan=[],academic_status='UNAVAILABLE_NOT_IN_PARTIAL_DATA')
  hits=idx.get((norm(q['name']),norm(q['suburb']),q['postcode']),[])
  if len(hits)==1:
   h=hits[0]
   for grade in (5,9):
    if ('primary' if grade==5 else 'secondary') not in st:continue
    for domain in ('reading','numeracy'):
     v=num(h.get(domain+'_y'+str(grade)));bb=b.get((2025,grade,domain))
     if v is not None and bb:q['naplan'].append(dict(year=2025,grade=grade,domain=domain,score=v,nsw_mean=bb['mean'],difference=round(v-bb['mean'],1),benchmark_population=bb['population'],source=h['source_url'],secondary_source=PARTIAL))
   if q['naplan']:q['academic_status']='REPORTED_2025_SECONDARY_SOURCE'
  schools[q['code']]=q
 # A few individual public profiles reviewed separately; keep exact school name/locality and source.
 manual=DIR/'targeted_public_scores.json'
 if manual.exists():
  for x in json.loads(manual.read_text()):
   hits=[s for s in schools.values() if norm(s['name'])==norm(x['name']) and norm(s['suburb'])==norm(x['suburb'])]
   if len(hits)!=1:continue
   s=hits[0]
   for domain in ('reading','numeracy'):
    bb=b[(x['year'],x['grade'],domain)];v=x[domain]
    s['naplan']=[n for n in s['naplan'] if (n['year'],n['grade'],n['domain'])!=(x['year'],x['grade'],domain)]
    s['naplan'].append(dict(year=x['year'],grade=x['grade'],domain=domain,score=v,nsw_mean=bb['mean'],difference=round(v-bb['mean'],1),benchmark_population=bb['population'],source=x['source'],secondary_source='Individual public profile; not independently verified'))
   s['academic_status']='REPORTED_SECONDARY_SOURCE'
 # Preserve previous independently obtained school proficiency evidence only when comparable.
 for x in json.loads((ROOT/'data/school_performance_evidence.json').read_text()).get('schools',[]):
  hits=[s for s in schools.values() if norm(s['name'])==norm(x['name'])]
  if len(hits)!=1:continue
  s=hits[0]
  for domain in ('reading','numeracy'):
   v=num(x.get('year5_'+domain+'_strong_and_exceeding_pct'));bb=b.get((x.get('year'),5,domain))
   if v is not None and bb:s.setdefault('proficiency',[]).append(dict(year=x['year'],grade=5,domain=domain,strong_pct=v,nsw_strong_pct=bb['strong_pct'],difference_pp=round(v-bb['strong_pct'],1),benchmark_population=bb['population'],source=x['source']))
 with closing(sqlite3.connect(DB,timeout=30)) as c, c:
  c.executescript("""
CREATE TABLE IF NOT EXISTS monitor_school_profiles(code TEXT PRIMARY KEY, name TEXT, suburb TEXT, postcode TEXT, level TEXT, icsea REAL, foei REAL, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_school_benchmarks(year INTEGER,grade INTEGER,domain TEXT,mean REAL,strong_pct REAL,payload TEXT NOT NULL,PRIMARY KEY(year,grade,domain));
CREATE TABLE IF NOT EXISTS monitor_school_background_benchmarks(stage TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_school_suburb_options(suburb_key TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_listing_schools(run_at TEXT,listing_id TEXT,address TEXT,status TEXT,payload TEXT NOT NULL,PRIMARY KEY(run_at,listing_id));
""")
  for s in schools.values():c.execute('INSERT OR REPLACE INTO monitor_school_profiles VALUES(?,?,?,?,?,?,?,?)',(s['code'],s['name'],s['suburb'],s['postcode'],s['level'],s['icsea'],s['foei'],json.dumps(s)))
  for x in benches:c.execute('INSERT OR REPLACE INTO monitor_school_benchmarks VALUES(?,?,?,?,?,?)',(x['year'],x['grade'],x['domain'],x['mean'],x['strong_pct'],json.dumps(x)))
  for t,x in means.items():c.execute('INSERT OR REPLACE INTO monitor_school_background_benchmarks VALUES(?,?)',(t,json.dumps(x)))
 print('SCHOOL IMPORT',len(schools),'academic',sum(bool(s['naplan']) for s in schools.values()),'benchmarks',len(benches),means,flush=True)
 load.cache_clear()
@functools.lru_cache(maxsize=1)
def load():
 if not DB.exists():return {},{},{}
 with closing(sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True)) as c:
  try:
   schools={k:json.loads(v) for k,v in c.execute('SELECT code,payload FROM monitor_school_profiles')}
   b={k:json.loads(v) for k,v in c.execute('SELECT stage,payload FROM monitor_school_background_benchmarks')}
   opts={k:json.loads(v) for k,v in c.execute('SELECT suburb_key,payload FROM monitor_school_suburb_options')}
   return schools,b,opts
  except sqlite3.OperationalError:return {},{},{}
STANDARD_ID='NSW_NAPLAN_RN_V1'
STANDARD=dict(id=STANDARD_ID,name='Academic comparison index',nsw_reference=100,primary_grade=5,secondary_grade=9,
 formula='50 × (school reading / NSW reading + school numeracy / NSW numeracy)',
 benchmark_population='NSW all sectors, all students',year_selection='Latest complete matched assessment-year pair; never mix years or grades',
 missing_rule='Unavailable if either domain is missing, conflicting, invalid or lacks same-year benchmark; no ICSEA or proficiency substitution',
 applicability='Senior-only campuses have no Year 9 result; no score assigned',
 caveat='Derived academic comparison, not an official overall school-quality rating; different years are relative to their own statewide cohort.')
def index_values(naplan):
 # Require a complete, unambiguous pair. One score per year/grade, no imputation.
 by=defaultdict(lambda:defaultdict(list))
 for n in naplan:
  if n.get('domain') in ('reading','numeracy'):
   by[(n['year'],n['grade'])][n['domain']].append(n)
 out=[]
 for (year,grade),v in sorted(by.items()):
  if not all(d in v for d in ('reading','numeracy')):continue
  pair={}
  for domain in ('reading','numeracy'):
   values={(num(n.get('score')),num(n.get('nsw_mean'))) for n in v[domain]}
   if len(values)!=1:break
   a,b=next(iter(values))
   if a is None or b is None or a<=0 or b<=0:break
   pair[domain]=(a,b)
  if len(pair)!=2:continue
  val=round(50*sum(a/b for a,b in pair.values()),1)
  out.append(dict(year=year,grade=grade,index=val,nsw=100,basis=STANDARD['formula']))
 return out
def standard_score(s,t):
 grade=STANDARD['primary_grade'] if t=='primary' else STANDARD['secondary_grade']
 base=dict(standard_id=STANDARD_ID,grade=grade,score=None,nsw_reference=100,year=None,reading=None,numeracy=None,nsw_reading=None,nsw_numeracy=None,sources=[],status='UNAVAILABLE')
 if not s:return base|dict(status='PROFILE_NOT_MATCHED')
 if t=='secondary' and re.search(r'year 11 to year 12|year 11.year 12',s.get('subtype',''),re.I):return base|dict(status='NOT_APPLICABLE_SENIOR_CAMPUS')
 rows=[n for n in s.get('naplan',[]) if n.get('grade')==grade]
 pairs=index_values(rows)
 if not pairs:return base|dict(status='INCOMPLETE_OR_CONFLICTING_PAIR' if rows else 'UNAVAILABLE')
 latest=pairs[-1];year=latest['year']
 rr=[n for n in rows if n['year']==year and n['domain']=='reading'];nn=[n for n in rows if n['year']==year and n['domain']=='numeracy']
 return base|dict(score=latest['index'],year=year,reading=rr[0]['score'],numeracy=nn[0]['score'],nsw_reading=rr[0]['nsw_mean'],nsw_numeracy=nn[0]['nsw_mean'],sources=sorted({str(n[k]) for n in rr+nn for k in ('source','secondary_source') if n.get(k)}),status='AVAILABLE_REPORTED')
def persist_standard():
 schools,_,_=load()
 if not schools:return
 with closing(sqlite3.connect(DB,timeout=30)) as c,c:
  c.executescript("""
CREATE TABLE IF NOT EXISTS monitor_school_rating_standard(id TEXT PRIMARY KEY,payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS monitor_school_standard_scores(school_code TEXT NOT NULL,stage TEXT NOT NULL,standard_id TEXT NOT NULL,score REAL,benchmark REAL NOT NULL,assessment_year INTEGER,grade INTEGER NOT NULL,status TEXT NOT NULL,payload TEXT NOT NULL,PRIMARY KEY(school_code,stage,standard_id));
""")
  c.execute('INSERT OR REPLACE INTO monitor_school_rating_standard VALUES(?,?)',(STANDARD_ID,json.dumps(STANDARD)))
  for code,s in schools.items():
   for t in s['stages']:
    x=standard_score(s,t);c.execute('INSERT OR REPLACE INTO monitor_school_standard_scores VALUES(?,?,?,?,?,?,?,?,?)',(code,t,STANDARD_ID,x['score'],x['nsw_reference'],x['year'],x['grade'],x['status'],json.dumps(x)))
@functools.lru_cache(maxsize=1)
def current_state_note():
 with closing(sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True)) as c:
  vals=list(c.execute("SELECT year,grade,domain,mean FROM monitor_school_benchmarks WHERE grade IN (5,9) AND domain IN ('reading','numeracy') ORDER BY year DESC,grade,domain"))
 if not vals:return ''
 y=vals[0][0];return str(y)+' NSW averages: '+', '.join('Y'+str(g)+' '+d+' '+str(v) for yy,g,d,v in vals if yy==y)+'.'
@functools.lru_cache(maxsize=1)
def area_centres():
 out=defaultdict(list)
 for x in json.loads((ROOT/'data/search_twice_weekly/search_area.json').read_text())['suburbs']:
  if x.get('lat') is not None and x.get('lon') is not None:out[norm(x['suburb'])].append(x)
 return out
def new_suburb_options(sub,t,schools):
 found=[dict(code=s['code'],basis='School physically in suburb; verify catchment') for s in schools.values() if t in s['stages'] and norm(s['suburb'])==sub]
 if found:return found
 c=area_centres().get(sub,[])
 if len(c)!=1:return []
 x=c[0]
 cand=[s for s in schools.values() if t in s['stages'] and s['lat'] is not None and s['lon'] is not None and s['selective']!='Fully Selective']
 def dist(s):return math.hypot((s['lat']-x['lat'])*111,(s['lon']-x['lon'])*111*math.cos(math.radians(x['lat'])))
 return [dict(code=s['code'],basis='Nearest to suburb centre, NOT confirmed catchment',distance_km=round(dist(s),1)) for s in sorted(cand,key=dist)[:2]]
def compact(s,t):
 _,b,_=load();return dict(code=s['code'],name=s['name'],suburb=s['suburb'],level=s['level'],website=s['website'],icsea=s['icsea'],foei=s['foei'],background_benchmark=b.get(t),data_date=s['data_date'],naplan=[x for x in s['naplan'] if x['grade']==(5 if t=='primary' else 9)],proficiency=[x for x in s.get('proficiency',[]) if x['grade']==(5 if t=='primary' else 9)],comparison_index=index_values([x for x in s['naplan'] if x['grade']==(5 if t=='primary' else 9)]),standard_score=standard_score(s,t),academic_status=('NOT_APPLICABLE_SENIOR_CAMPUS' if t=='secondary' and re.search(r'year 11 to year 12|year 11.year 12',s.get('subtype',''),re.I) else s['academic_status']),selective=s['selective'],opportunity_class=s['opportunity_class'])
def build_options(review):
 schools,_,_=load();area=json.loads((ROOT/'data/search_twice_weekly/search_area.json').read_text())['suburbs'];centres=defaultdict(list)
 for x in area:
  if x.get('lat') is not None and x.get('lon') is not None:centres[norm(x['suburb'])].append(x)
 catch=defaultdict(lambda:defaultdict(set))
 for d in review['dossiers'].values():
  sch=(d.get('market') or {}).get('schools') or {}
  if not isinstance(sch,dict):continue
  for t in ('primary','secondary'):
   for x in sch.get(t,[]):
    if x.get('school_code') in schools:catch[norm(locality(d['address']))][t].add(x['school_code'])
 allsub={norm(x['suburb']) for x in json.loads((ROOT/'data/search_twice_weekly/search_latest.json').read_text())['cards'] if x.get('suburb')}
 allsub.update(norm(locality(d['address'])) for d in review['dossiers'].values())
 with closing(sqlite3.connect(DB,timeout=30)) as c, c:
  for sub in sorted(allsub):
   v={}
   for t in ('primary','secondary'):
    local=[s for s in schools.values() if t in s['stages'] and norm(s['suburb'])==sub]
    ids={s['code'] for s in local}|catch[sub][t]
    if ids:
     v[t]=[dict(code=k,basis='School physically in suburb' if k in {s['code'] for s in local} else 'Catchment observed at another address in this suburb; verify') for k in sorted(ids)]
    elif len(centres[sub])==1:
     x=centres[sub][0];cand=[s for s in schools.values() if t in s['stages'] and s['lat'] is not None and s['lon'] is not None and s['selective']!='Fully Selective']
     def dist(s):return math.hypot((s['lat']-x['lat'])*111,(s['lon']-x['lon'])*111*math.cos(math.radians(x['lat'])))
     cand.sort(key=dist);v[t]=[dict(code=s['code'],basis='Nearest to suburb centre, NOT confirmed catchment',distance_km=round(dist(s),1)) for s in cand[:2]]
    else:v[t]=[]
   c.execute('INSERT OR REPLACE INTO monitor_school_suburb_options VALUES(?,?)',(sub,json.dumps(v)))
 load.cache_clear()
@functools.lru_cache(maxsize=1)
def repaired_catchments():
 with closing(sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True)) as c:
  if not c.execute("select 1 from sqlite_master where type='table' and name='monitor_school_catchment_repair'").fetchone():return {}
  return {k:json.loads(v) for k,v in c.execute('select dwelling_key,payload from monitor_school_catchment_repair')}
def for_address(address,catchment=None):
 if not usable_address(address):return None
 schools,_,opts=load()
 if not schools:return None
 sub=norm(locality(address));out=dict(standard_id=STANDARD_ID,scope='Exact catchment where available; otherwise suburb options, not enrolment entitlement',suburb=locality(address),primary=[],secondary=[],academic_note='Standard NSW=100 academic comparison: equal-weight reading and numeracy, Year 5 primary / Year 9 secondary, latest complete same-year pair. ' + current_state_note() + ' NSW benchmark includes all sectors. ICSEA is background only; no score when data is missing. Third-party school results are reported, not independently verified; not an official overall quality rating.',finder=FINDER)
 for t in ('primary','secondary'):
  exact=(catchment or {}).get(t,[]) if isinstance(catchment,dict) else []
  repair=repaired_catchments().get(address_key(address),{}) if not exact else {}
  if repair:exact=repair['catchments'].get(t,[])
  if exact:
   for x in exact:
    s=schools.get(str(x.get('school_code')))
    if s:out[t].append(dict(**compact(s,t),basis='Official mapped catchment',grades=x.get('grades'),catchment_repair_source=repair.get('source'),catchment_point=repair.get('point')))
    else:out[t].append(dict(code=x.get('school_code'),name=x.get('school'),basis='Official mapped catchment; school profile not matched',naplan=[],standard_score=standard_score(None,t)))
  else:
   choices=opts.get(sub,{}).get(t,[])
   # New suburb: pure local master lookup, no external work.
   if not choices:choices=new_suburb_options(sub,t,schools)
   for x in choices:
    s=schools.get(x['code'])
    if s:out[t].append(dict(**compact(s,t),basis=x['basis'],distance_km=x.get('distance_km')))
 return out
def sync_inventory(review,root=ROOT):
 if root.resolve()!=ROOT.resolve() or not DB.exists():return
 schools,_,_=load()
 if not schools:return
 persist_standard()
 build_options(review)
 search=json.loads((ROOT/'data/search_twice_weekly/search_latest.json').read_text())
 idx=defaultdict(list)
 for d in review['dossiers'].values():idx[address_key(d['address'])].append(d)
 counts=Counter()
 with closing(sqlite3.connect(DB,timeout=30)) as c, c:
  for r in search['cards']:
   addr=r.get('address');matches=idx[address_key(addr)] if usable_address(addr) else []
   catch=(matches[0].get('market') or {}).get('schools') if len(matches)==1 else None
   q=for_address(addr,catch)
   status='SKIPPED_NO_USABLE_ADDRESS' if q is None else 'SCHOOL_OPTIONS' if q['primary'] or q['secondary'] else 'NO_SCHOOL_MATCH'
   c.execute('INSERT OR REPLACE INTO monitor_listing_schools VALUES(?,?,?,?,?)',(search['run_at'],r['listing_id'],addr,status,json.dumps(q)))
   counts[status]+=1
   if q:
    counts['both_stages']+=bool(q['primary'] and q['secondary'])
    counts['academic_at_least_one']+=any(s.get('naplan') or s.get('proficiency') for t in ('primary','secondary') for s in q[t])
    counts['exact_catchment']+=any(s.get('basis')=='Official mapped catchment' for t in ('primary','secondary') for s in q[t])
 print('SCHOOL INVENTORY',dict(counts),flush=True)
 return dict(counts)
def stage_text(q,t):
 if not q:return 'Not assessed (no usable address)'
 parts=[]
 for s in q.get(t,[]):
  x=s.get('standard_score') or standard_score(None,t);b=s.get('background_benchmark') or {}
  score=(f"{x['score']:.1f} (NSW = 100; {x['year']} Year {x['grade']})" if x['score'] is not None else 'N/A — '+{'NOT_APPLICABLE_SENIOR_CAMPUS':'senior-only campus; no Year 9 NAPLAN','INCOMPLETE_OR_CONFLICTING_PAIR':'incomplete or conflicting reading/numeracy pair','PROFILE_NOT_MATCHED':'school profile not matched'}.get(x['status'],'academic results unavailable'))
  txt=s['name']+' ['+s['basis']+']; Academic comparison: '+score
  if x['score'] is not None:txt+=f"; Reading {x['reading']:g} vs NSW {x['nsw_reading']:g}; Numeracy {x['numeracy']:g} vs NSW {x['nsw_numeracy']:g}"
  else:txt+='; Reading/Numeracy comparison: N/A'
  txt+='; ICSEA (background only): '+(f"{s['icsea']:g}" if s.get('icsea') is not None else 'N/A')+' vs NSW public '+(f"{b['icsea_mean']:g}" if b.get('icsea_mean') is not None else 'N/A')
  parts.append(txt)
 return ' | '.join(parts) if parts else 'No school identified; academic comparison: N/A; verify NSW School Finder'
def render_text(q):
 if not q:return ''
 return 'Primary: '+stage_text(q,'primary')+' | Secondary: '+stage_text(q,'secondary')
if __name__=='__main__':
 import sys
 if '--import' in sys.argv:import_data()
 p=max((ROOT/'reports/housing_reviews').glob('*/review.json'),key=lambda p:p.stat().st_mtime)
 sync_inventory(json.loads(p.read_text()))
