"""Private personal research benchmark; not a formal valuation or a clone of Proplo.
VG mirror attribution and dated sample; no sharing of derived dataset outside authorized private users.
"""
import collections,datetime as dt,functools,hashlib,json,math,pathlib,sqlite3,statistics
from contextlib import closing
import property_size as ps
from listing_facts import address_key
from twice_weekly.sales import split_address
ROOT=ps.ROOT
VG=ROOT/'data/search_twice_weekly/vg_sales.sqlite'
SOURCE='NSW Valuer-General Property Sales Information via existing local mirror; CC BY-NC-ND 4.0; personal noncommercial analysis only'
URL='https://www.nsw.gov.au/housing-and-construction/land-values-nsw/how-to-find-property-sales-information'
VERSION='NSW_HOUSE_COMPARABLE_V1'
TODAY=lambda:dt.date.today().isoformat()
SCHEMA="""CREATE TABLE IF NOT EXISTS monitor_independent_market(dwelling_key TEXT,field TEXT,version TEXT,status TEXT,payload TEXT,PRIMARY KEY(dwelling_key,field,version));
CREATE TABLE IF NOT EXISTS monitor_market_model_validation(version TEXT PRIMARY KEY,payload TEXT);"""
def ro(path):return sqlite3.connect('file:'+str(path.resolve())+'?mode=ro',uri=True)
@functools.lru_cache(maxsize=1)
def meta():
 return json.loads((ROOT/'data/search_twice_weekly/vg_sales_meta.json').read_text())
def age(date,days):return (dt.date.fromisoformat(date)-dt.timedelta(days=days)).isoformat()
def sale_identity(row):return (row[0],row[1],row[2],row[3])
def candidates(c,sub,area,asof,exclude):
 # Settlement date is used as a conservative availability proxy; actual publication date unavailable.
 # No subject sales, vacant land, strata, unknown area or future contracts/settlements.
 rows=c.execute("""SELECT unit,house,street_base,street_type,street,contract,settlement,price,area,legal
 FROM sales WHERE suburb=? AND purpose='Residence' AND strata=0 AND unit='' AND area BETWEEN ? AND ?
 AND contract>=? AND contract<? AND settlement>=contract AND settlement<? AND price>0
 ORDER BY contract DESC,settlement DESC,house,street_base""",(sub,area*.75,area*1.25,age(asof,365),asof,asof)).fetchall()
 out=[];seen=set()
 for r in rows:
  k=sale_identity(r)
  if k==exclude or k in seen or not r[1] or not r[2]:continue
  seen.add(k)
  score=abs(math.log(r[8]/area))+.35*(dt.date.fromisoformat(asof)-dt.date.fromisoformat(r[5])).days/365
  out.append((score,r))
 out.sort(key=lambda x:(x[0],x[1][5],x[1][1],x[1][2]))
 return [dict(address=(r[1]+' '+r[4]),contract=r[5],settlement=r[6],price_aud=r[7],land_m2=r[8],legal=r[9]) for _,r in out[:20]]
def qtile(v,p):
 x=sorted(v);i=(len(x)-1)*p;j=int(i);return x[j]+(x[min(j+1,len(x)-1)]-x[j])*(i-j)
def benchmark(c,sub,area,asof,exclude):
 comps=candidates(c,sub,area,asof,exclude);q={'status':'INSUFFICIENT_COMPARABLES','version':VERSION,'source':SOURCE,'source_url':URL,'data_latest_contract':meta()['latest_contract'],'as_of':asof,'land_m2':area,'comparison_count':len(comps),'comparables':comps,'method':'Same suburb, non-strata Residence, area 75–125%, preceding 365 days, settlement before cutoff, latest per other address, up to 20 nearest by area/recency. No guide or provider input. No bedroom/condition adjustment. Range is empirical interquartile range, not confidence interval.'}
 if len(comps)>=5:
  v=[x['price_aud'] for x in comps];q.update(status='COMPARABLE_BENCHMARK',median_aud=round(statistics.median(v)),p25_aud=round(qtile(v,.25)),p75_aud=round(qtile(v,.75)))
 return q
def valuation(d):
 m=d.get('market',{});a=(m.get('property_size') or {}).get('land') or {};parts=split_address(d['address'])
 if d.get('category')!='house' or str(d.get('fields',{}).get('type',{}).get('value','')).lower()!='house' or not parts or parts[0] or a.get('status')!='AVAILABLE' or not a.get('m2') or not 80<=a['m2']<=1500 or (m.get('strata_plan') or {}).get('status')=='MATCHED':
  return {'status':'NOT_QUALIFIED','version':VERSION,'reason':'Requires exact non-unit house with usable land area and no matched strata plan; strata residence data mixes apartments/townhouses.'}
 u,h,st,sub=parts
 with closing(ro(VG)) as c:return benchmark(c,sub,a['m2'],TODAY(),(u,h,*st))
@functools.lru_cache(maxsize=1)
def area_map():
 z=collections.defaultdict(set)
 for a in json.loads((ROOT/'data/search_twice_weekly/search_area.json').read_text())['suburbs']:
  z[a['suburb'].casefold()].add((str(a.get('postcode') or ''),str(a.get('sal_code') or '')))
 return z
def rent(d):
 m=d.get('market',{});sub=m.get('suburb','');pairs=area_map()[sub.casefold()];pcs={x[0] for x in pairs if x[0]}
 raw=str(d.get('fields',{}).get('type',{}).get('value','')).lower();typ={'house':'H','townhouse':'T'}.get(raw)
 lay=d.get('fields',{}).get('layout',{}).get('value') or [];beds=lay[0] if lay else None
 from official_rent_benchmarks import PERIOD,URL as RENT_URL
 q=dict(status='NO_MATCHING_GROUP',period=PERIOD,source=RENT_URL,scope='Postcode/type/bedroom bond lodgements, T includes terrace/semi; not individual rental appraisal')
 if len(pcs)==1 and typ and type(beds) is int:
  pc=next(iter(pcs));q.update(postcode=pc,dwelling_type=typ,bedrooms=beds)
  with closing(ro(ps.DB)) as c:v=c.execute('SELECT sample_count,median_weekly_aud FROM monitor_rent_benchmarks WHERE period=? AND postcode=? AND dwelling_type=? AND bedrooms=?',(PERIOD,pc,typ,beds)).fetchone()
  if v:
   q['sample_count']=v[0];q['status']='THIN_SAMPLE' if v[0]<10 else 'BENCHMARK_AVAILABLE'
   if v[0]>=10:q['median_weekly_aud']=v[1]
 return q
def demographics(d):
 sub=d.get('market',{}).get('suburb','');codes={x[1] for x in area_map()[sub.casefold()] if x[1]}
 if len(codes)==1:
  with closing(ro(ps.DB)) as c:r=c.execute('SELECT payload FROM monitor_abs_seifa_2021 WHERE sal_code=?',(next(iter(codes)),)).fetchone()
  if r:
   q=json.loads(r[0])
   if q['name'].casefold()==sub.casefold():return dict(q,status='AREA_MATCH')
 return {'status':'NO_UNIQUE_MATCH','reference_year':2021,'suburb':sub,'scope':'Historical locality-level statistics only'}
def growth(d):
 sub=d.get('market',{}).get('suburb','').casefold()
 if d.get('category')!='house' or str(d.get('fields',{}).get('type',{}).get('value','')).lower()!='house':return {'status':'NOT_QUALIFIED','reason':'No reliable townhouse/apartment split in source'}
 # lag buffer; fixed end month from dataset, equal-length calendar years.
 latest=dt.date.fromisoformat(meta()['latest_contract']);end=(latest-dt.timedelta(days=90)).replace(day=1)
 prev=end.replace(year=end.year-1);old=prev.replace(year=prev.year-1)
 q={'status':'THIN_SAMPLE','source':SOURCE,'source_url':URL,'end_exclusive':str(end),'periods':[],'scope':'Suburb non-strata Residence 80–1500 m²; changing mix, not repeat-sales growth'}
 with closing(ro(VG)) as c:
  for start,stop in ((old,prev),(prev,end)):
   vs=[x[0] for x in c.execute("SELECT price FROM sales WHERE suburb=? AND strata=0 AND unit='' AND purpose='Residence' AND area BETWEEN 80 AND 1500 AND contract>=? AND contract<? AND settlement>=contract AND settlement<? AND price>0",(sub,str(start),str(stop),TODAY()))]
   q['periods'].append({'start':str(start),'end_exclusive':str(stop),'count':len(vs),'median_aud':statistics.median(vs) if len(vs)>=15 else None})
 a,b=[x['median_aud'] for x in q['periods']]
 if a and b:q.update(status='AVAILABLE',median_change_pct=round((b/a-1)*100,2))
 return q
def fields(d):return {'valuation':valuation(d),'rent':rent(d),'demographics':demographics(d),'growth':growth(d)}
def report_rows(values):
 out=[]
 for f,label in [('valuation','Independent comparable-sales benchmark'),('rent','Official rental bond benchmark'),('growth','Suburb house median change'),('demographics','ABS 2021 locality context')]:
  q=values[f];v=q['status'].replace('_',' ').title()
  if f=='valuation' and q.get('median_aud') is not None:
   v=f"AUD {q['median_aud']:,.0f}; observed middle 50% AUD {q['p25_aud']:,.0f}–{q['p75_aud']:,.0f}; {q['comparison_count']} sales; cached through {q['data_latest_contract']}. Not formal valuation; condition and bedrooms unadjusted."
  elif f=='rent' and q.get('median_weekly_aud') is not None:v=f"AUD {q['median_weekly_aud']:,.0f}/week; {q['sample_count']} lodgements; {q['period']}; postcode/type/bedrooms, not actual subject rent."
  elif f=='growth' and q.get('median_change_pct') is not None:v=f"{q['median_change_pct']:+.2f}%; 12-month median vs prior 12 months, ending before {q['end_exclusive']}; mix not repeat-sales growth."
  elif f=='demographics' and q.get('status')=='AREA_MATCH':v=f"2021 IRSD decile {q['irsd_national_decile']}, IRSAD {q['irsad_national_decile']}, economic resources {q['ier_national_decile']}, education/occupation {q['ieo_national_decile']}; area statistics, not safety or individual traits."
  out.append(dict(label=label,value=v,source=q.get('source_url') or q.get('source')))
 return out
def persist(d,values):
 with sqlite3.connect(ps.DB,timeout=30) as c:
  c.executescript(SCHEMA)
  for f,q in values.items():c.execute('INSERT OR REPLACE INTO monitor_independent_market VALUES(?,?,?,?,?)',(address_key(d['address']),f,VERSION,q['status'],json.dumps(q,ensure_ascii=False)))
def backtest():
 # Fixed chronological holdout of 500 deterministic hash-selected eligible sales
 # from active suburbs, Jul–Sep 2026, exact other-address exclusion.
 subs=sorted({d['market']['suburb'].casefold() for d in ps.current_review()['dossiers'].values() if d.get('market',{}).get('suburb')})
 with closing(ro(VG)) as c:
  rows=c.execute("SELECT suburb,unit,house,street_base,street_type,contract,price,area,settlement FROM sales WHERE purpose='Residence' AND strata=0 AND unit='' AND area BETWEEN 80 AND 1500 AND contract>='2026-07-01' AND contract<'2026-10-01' AND settlement>=contract AND settlement<=? AND price>0",(TODAY(),)).fetchall()
  rows=[r for r in rows if r[0] in subs and r[2] and r[3]]
  rows.sort(key=lambda r:hashlib.sha256(repr(r).encode()).digest());rows=rows[:500]
  errors=[];covered=0;by=[]
  for r in rows:
   sub,u,h,base,st,date,price,area,settled=r
   q=benchmark(c,sub,area,date,(u,h,base,st))
   if q['status']!='COMPARABLE_BENCHMARK':continue
   e=(q['median_aud']/price-1)*100;errors.append(e);covered+=q['p25_aud']<=price<=q['p75_aud']
  q=dict(version=VERSION,period='2026-07-01 to 2026-09-30',sample=len(rows),predicted=len(errors),median_absolute_percentage_error=round(statistics.median(map(abs,errors)),2),median_signed_error_pct=round(statistics.median(errors),2),within_10_pct=round(sum(abs(x)<=10 for x in errors)/len(errors)*100,2),empirical_iqr_coverage_pct=round(covered/len(errors)*100,2),limitations='Retrospective mirror; settlement date proxy for publication, no bedrooms/condition, no Proplo historical predictions, sample not independent external validation.')
 with sqlite3.connect(ps.DB) as c:
  c.executescript(SCHEMA);c.execute('INSERT OR REPLACE INTO monitor_market_model_validation VALUES(?,?)',(VERSION,json.dumps(q)))
 return q
if __name__=='__main__':
 print('BACKTEST',json.dumps(backtest()),flush=True)
 d=next(d for d in ps.current_review()['dossiers'].values() if d['address']=='5 Stephen Street, Blacktown')
 v=fields(d);persist(d,v);print('CASE',json.dumps(v),flush=True)
