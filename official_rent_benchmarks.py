"""NSW Fair Trading published bond lodgements, grouped locally; no third-party provider requests."""
import collections,datetime,hashlib,json,pathlib,sqlite3,statistics,zipfile,xml.etree.ElementTree as E
from contextlib import closing
import property_size as ps
ROOT=ps.ROOT
DATA=ROOT/'data/official_market_sources'
URL='https://www.nsw.gov.au/housing-and-construction/rental-forms-surveys-and-data/rental-bond-data'
FILES={'2026-09':'https://www.nsw.gov.au/sites/default/files/noindex/2026-10/rentalbond_lodgements_september_2026.xlsx','2026-10':'https://www.nsw.gov.au/sites/default/files/noindex/2026-11/rentalbond_lodgements_october_2026.xlsx','2026-11':'https://www.nsw.gov.au/sites/default/files/noindex/2026-12/rentalbond_lodgements_november_2026.xlsx'}
PERIOD='2026-09/2026-11'
N={'m':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
def rows(p):
 with zipfile.ZipFile(p) as z:
  ss=[''.join(t.text or '' for t in a.findall('.//m:t',N)) for a in E.fromstring(z.read('xl/sharedStrings.xml')).findall('m:si',N)]
  for row in E.fromstring(z.read('xl/worksheets/sheet1.xml')).findall('.//m:row',N):
   yield {c.attrib['r'].rstrip('0123456789'):ss[int(v.text)] if c.attrib.get('t')=='s' else v.text for c in row.findall('m:c',N) if (v:=c.find('m:v',N)) is not None}
def connect():
 c=sqlite3.connect(ps.DB,timeout=30)
 c.executescript("""CREATE TABLE IF NOT EXISTS monitor_rent_source_files(month TEXT PRIMARY KEY,url TEXT,sha256 TEXT,raw_rows INTEGER,usable_rows INTEGER,payload TEXT);
 CREATE TABLE IF NOT EXISTS monitor_rent_benchmarks(period TEXT,postcode TEXT,dwelling_type TEXT,bedrooms INTEGER,sample_count INTEGER,median_weekly_aud REAL,payload TEXT,PRIMARY KEY(period,postcode,dwelling_type,bedrooms));
 CREATE TABLE IF NOT EXISTS monitor_property_rent_context(dwelling_key TEXT PRIMARY KEY,period TEXT,status TEXT,payload TEXT);""")
 return c
def import_files():
 groups=collections.defaultdict(list)
 with closing(connect()) as c,c:
  for month,u in FILES.items():
   p=DATA/('rent_'+month.replace('-','_')+'.xlsx');raw=usable=0
   it=iter(rows(p)); title=next(it);next(it);h=next(it)
   assert list(h.values())==['Lodgement Date','Postcode','Dwelling Type','Bedrooms','Weekly Rent'],h
   for row in it:
    raw+=1
    try:
     postcode=row['B'];typ=row['C'];beds=int(row['D']);rent=float(row['E']);dt=(datetime.date(1899,12,30)+datetime.timedelta(days=int(float(row['A'])))).isoformat()
     if not (dt[:7]==month and len(postcode)==4 and postcode.isdigit() and typ in ('H','T','F') and 0<=beds<=10 and 0<rent<100000):continue
    except (KeyError,ValueError,OverflowError):continue
    groups[(postcode,typ,beds)].append(rent);usable+=1
   c.execute('INSERT OR REPLACE INTO monitor_rent_source_files VALUES(?,?,?,?,?,?)',(month,u,hashlib.sha256(p.read_bytes()).hexdigest(),raw,usable,json.dumps(dict(file=str(p.relative_to(ROOT)),source=URL,method='Published lodgements, matched month; H house, T terrace/townhouse/semi, F flat/unit; unknown/other excluded'))))
   print(month,raw,usable)
  for (pc,t,b),v in groups.items():
   c.execute('INSERT OR REPLACE INTO monitor_rent_benchmarks VALUES(?,?,?,?,?,?,?)',(PERIOD,pc,t,b,len(v),statistics.median(v),json.dumps(dict(source=URL,period=PERIOD,minimum_sample=10,scope='Postcode dwelling category and bedrooms, not property-specific rent'))))
  print('GROUPS',len(groups))
def sync():
 from listing_facts import address_key
 r=ps.current_review()
 area=json.loads((ROOT/'data/search_twice_weekly/search_area.json').read_text())['suburbs']
 pcs=collections.defaultdict(set)
 for v in area:
  if v.get('postcode'):pcs[v['suburb'].casefold()].add(str(v['postcode']))
 counts=collections.Counter()
 with closing(connect()) as c,c:
  for d in r['dossiers'].values():
   if d.get('availability')!='Observed in REA sale search; availability not independently verified':continue
   m=d['market'];sub=m.get('suburb','');p=pcs[sub.casefold()]
   typ={'house':'H','townhouse':'T'}.get(d.get('category'))
   # House-classified semi/duplex may be in government T rather than H. Exclude ambiguous types.
   raw_type=str(d.get('fields',{}).get('type',{}).get('value','')).casefold()
   if raw_type not in ('house','townhouse'):typ=None
   layout=d.get('fields',{}).get('layout',{}).get('value') or []
   beds=layout[0] if layout else None
   q=dict(status='NO_MATCHING_GROUP',source=URL,period=PERIOD,scope='Postcode/type/bedroom benchmark only; T includes terraces and semis; not an individual rent appraisal',suburb=sub)
   if len(p)==1 and typ and isinstance(beds,int):
    pc=next(iter(p));q.update(postcode=pc,dwelling_type=typ,bedrooms=beds)
    v=c.execute('SELECT sample_count,median_weekly_aud FROM monitor_rent_benchmarks WHERE period=? AND postcode=? AND dwelling_type=? AND bedrooms=?',(PERIOD,pc,typ,beds)).fetchone()
    if v:
     q['sample_count']=v[0]
     if v[0]>=10:
      q.update(status='BENCHMARK_AVAILABLE',median_weekly_aud=v[1])
      lo=d['guide'].get('lower_aud');hi=d['guide'].get('upper_aud')
      if lo and lo==hi:q['gross_yield_at_single_guide_pct']=round(v[1]*52/lo*100,2)
     else:q['status']='THIN_SAMPLE'
   c.execute('INSERT OR REPLACE INTO monitor_property_rent_context VALUES(?,?,?,?)',(address_key(d['address']),PERIOD,q['status'],json.dumps(q)))
   counts[q['status']]+=1
  print('ACTIVE',dict(counts));print('SAMPLE',c.execute("SELECT payload FROM monitor_property_rent_context WHERE dwelling_key=?",(address_key('129 Walters Road, Blacktown'),)).fetchone())
  assert c.execute('pragma quick_check').fetchone()[0]=='ok'
if __name__=='__main__':import_files();sync()
