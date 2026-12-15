"""Single durable source-health and evidence-coverage report. No fabricated freshness."""
import csv,datetime,email.utils,hashlib,json,pathlib,sqlite3
from zoneinfo import ZoneInfo
from buyer_dashboard import page,E,detail_table
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';R=ROOT/'reports';TZ=ZoneInfo('Australia/Sydney')
def now():return datetime.datetime.now(TZ).isoformat(timespec='seconds')
def date_value(x):
 if not x:return None
 try:return datetime.date.fromisoformat(str(x)[:10])
 except ValueError:
  try:return email.utils.parsedate_to_datetime(str(x)).date()
  except (TypeError,ValueError):return None
def source_date(doc,spec):
 q=spec.get('date')
 if q=='latest_email':
  dates=[date_value(x.get('source_email_ts')) for x in doc.get('candidates',[])]
  return max((x for x in dates if x),default=None)
 if q=='mirror_date':return date_value(doc.get('provenance',{}).get('updated_by_mirror'))
 if q=='park_date':return max((d for d in [date_value(r.get('verified')) for r in doc.get('parks',[])] if d),default=None)
 return date_value(doc.get(q))
def inspect(spec):
 row={**spec};p=D/spec['file'] if spec.get('file') else None
 if not p or not p.exists():return {**row,'status':'BLOCKED / NO DATA','coverage_date':None}
 try:
  raw=p.read_bytes();doc=json.loads(raw);day=source_date(doc,spec)
  age=(datetime.datetime.now(TZ).date()-day).days if day else None
  status='RECENT SNAPSHOT' if age is not None and 0<=age<=spec['period_days'] else 'STALE / UNDATED'
  notes=[]
  if spec['id']=='free_spatial':
   sources=doc.get('sources',{});notes=[f'{k}: {v.get("status")} · {v.get("retrieved_at","query")}' for k,v in sources.items()]
   if not sources or any(v.get('status')!='FETCHED' for v in sources.values()):status='PARTIAL / SOURCE ERROR'
  if spec['id']=='bowerbird':
   notes=[f"{doc.get('source_rows',0)} exported localities; {doc.get('matched_properties',0)} property matches; retrieved {doc.get('retrieved_at','unknown')}"]
   if not doc.get('matched_properties'):status='NO USABLE MATCHES'
  if spec['id']=='propertylookup':
   n=sum(r.get('status')=='RETRIEVED' for r in doc.get('rows',[]))
   errors=sum(r.get('status')=='FAILED' for r in doc.get('rows',[]))
   notes=[f'{n} verified profiles; {errors} unsuccessful addresses']
   if errors:status='PARTIAL / LOOKUP ERRORS'
  if spec['id']=='buildingtrace':
   n=sum(r.get('status')=='BUILDING_RETRIEVED' for r in doc.get('rows',[]))
   m=sum(r.get('status')=='NO_MATCH' for r in doc.get('rows',[]))
   c=sum(r.get('status')=='CONTROL_RETRIEVED' for r in doc.get('rows',[]))
   notes=[f'{n} actual property building matches; {m} no-match; {c} positive control']
   if not n:status='TESTED / SUBJECT COVERAGE LIMITED'
  if spec['id']=='openlandfabric':
   n=sum(x.get('status') in ('EXACT_ADDRESS_POINT','BUILDING_POINT_ONLY') for x in doc.get('rows',[]))
   notes=[f'{n}/{len(doc.get("rows",[]))} candidate address matches']
   if not n:status='NO MATCHES'
  if spec['id']=='nsw_strata':
   notes=[f'{len(doc.get("rows",[]))} corroborated schemes']
   if not doc.get('rows'):status='NO VERIFIED SCHEMES'
  if spec['id']=='building_orders':
   notes=[f'{len(doc.get("rows",[]))} keyword searches; no defect clearance']
   status='GUIDED SEARCH / REVIEW REQUIRED'
  if spec['id']=='instant_reports':status='BLOCKED / NO VERIFIED REPORT'
  if spec['id']=='knest':status='PREVIEW ONLY / SIGNUP REQUIRED FOR FULL REPORT'
  if spec['id']=='builder':
   sources=doc.get('sources',{})
   notes=[f"{k}: {x.get('status')}, {x.get('cards',0)} cards, observed {x.get('checked_on','unknown')}" for k,x in sources.items()]
   if not sources or any(x.get('status')!='FETCHED_PARSED' for x in sources.values()):status='PARTIAL / SOURCE ERROR'
  if spec['id']=='transit':
   n=sum(bool(x.get('am')) and bool(x.get('pm')) for x in doc.get('results',[]));notes.append(f'{n} addresses with both planned itineraries')
   if not n:status='BLOCKED / NO USABLE JOURNEYS'
  if spec['id']=='parcel':
   entries=doc.get('properties',[]);n=sum(bool(x.get('cadastre_parcels')) for x in entries);notes.append(f'{n}/{len(entries)} addresses with parcel records')
   if not n:status='BLOCKED / NO PARCEL DATA'
  if spec['id']=='rail_hazard':
   n=sum(x.get('rail',{}).get('walk_minutes') is not None for x in doc.get('rows',[]));notes.append(f'{n} address routes')
   if not n:status='BLOCKED / NO WALK ROUTES'
  if spec['id']=='rea_alerts':status='CHATGPT-GUIDED GMAIL IMPORT — check last evidence date'
  if spec['mode']=='Dated observations':status='DATED RESEARCH — '+status
  if spec['mode']=='Dated source-linked observations':status='DATED RESEARCH — '+status
  return {**row,'status':status,'coverage_date':str(day) if day else None,'age_days':age,'sha256':hashlib.sha256(raw).hexdigest(),'notes':notes}
 except (ValueError,OSError,TypeError) as e:return {**row,'status':'INVALID SOURCE FILE','coverage_date':None,'notes':[str(e)[:180]]}
def run():
 specs=json.loads((ROOT/'source_registry.json').read_text());sources=[inspect(x) for x in specs]
 rows=list(csv.DictReader((R/'buyer_summary.csv').open())) if (R/'buyer_summary.csv').exists() else []
 required=['construction_category','year_built_age','bowerbird_median_2025','bowerbird_ptal','propertylookup_status','buildingtrace_status','openlandfabric_status','strata_scheme','building_orders_status','knest_preview','land','last_sale','guide_change','suburb_ytd','flood','bushfire','rail_station','rail_walk','commute','schools','school_catchment','parks','nearby_amenities','theft','crime','crime_hotspots','ownership_fees','title','tenancy','avm']
 missing=[x for x in required if not rows or x not in rows[0]]
 counts={x:sum(bool(r.get(x)) and not r[x].lower().startswith(('unknown','route unknown','not yet verified')) for r in rows) for x in required}
 counts['propertylookup_status']=sum(x.get('propertylookup_status','').startswith('Retrieved') for x in rows)
 counts['buildingtrace_status']=sum(x.get('buildingtrace_status','').startswith('Record found') for x in rows)
 result={'generated':now(),'sources':sources,'rows':len(rows),'field_coverage_nonunknown_not_certified':counts,'missing_required_columns':missing}
 p=D/'pipeline_health_current.json';t=p.with_suffix('.tmp');t.write_text(json.dumps(result,indent=2)+'\n');t.replace(p)
 db=sqlite3.connect(D/'pipeline_evidence.sqlite')
 db.execute('CREATE TABLE IF NOT EXISTS source_receipts (run_at TEXT, source_id TEXT, coverage_date TEXT, status TEXT, sha256 TEXT, PRIMARY KEY(run_at,source_id))')
 db.executemany('INSERT OR REPLACE INTO source_receipts VALUES (?,?,?,?,?)',[(result['generated'],x['id'],x.get('coverage_date'),x['status'],x.get('sha256')) for x in sources]);db.commit();db.close()
 body='<p><a href="buyer_dashboard.html">← Dashboard</a></p><h1>Data-source freshness and evidence coverage</h1><p>Run: '+E(result['generated'])+'. Source dates are not the dashboard generation date. Recent retrieval is not legal or agent verification.</p><section>'+detail_table(['Source','Collection mode','Last evidence date','Status','Coverage / limitations'],[[x['name'],x['mode'],x.get('coverage_date'),x['status'],x['coverage']+'; '+'; '.join(x.get('notes',[]))] for x in sources])+'</section><section><h2>Data field coverage (not proof of accuracy)</h2>'+detail_table(['Field','Rows with non-unknown data','Total rows'],[[k,v,len(rows)] for k,v in counts.items()])+'</section>'
 (R/'pipeline_health.html').write_text(page('Data source freshness',body),encoding='utf8')
 print('HEALTH',len(sources),'sources',len(rows),'rows','missing columns',missing)
 if missing:raise SystemExit(1)
 return result
if __name__=='__main__':run()
