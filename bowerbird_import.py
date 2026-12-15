"""Import the public Bowerbird Analyst CSV exactly as exported.
Keep original licence/source comments; never treat suburb metrics as individual property evidence.
"""
import csv,datetime,hashlib,io,json,pathlib,re
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';C=D/'free_source_cache'
METRICS=('price_median','growth_5y','yield','crime_total','crime_change','population','ptal')
def norm(s):return ' '.join(str(s).casefold().split())
def parse(raw):
 text=raw.decode('utf-8-sig');lines=text.splitlines();meta=[l for l in lines if l.startswith('#')];data=[l for l in lines if l and not l.startswith('#')]
 rows=list(csv.DictReader(io.StringIO('\n'.join(data))))
 expected={'sal_code','suburb','postcode','council','region',*METRICS}
 if len(rows)<4000 or not expected.issubset(rows[0]):raise ValueError('Incomplete or changed Bowerbird export')
 if len({x['sal_code'] for x in rows})!=len(rows):raise ValueError('Duplicate official suburb code')
 index={}
 for x in rows:
  if not re.fullmatch(r'\d{4}',x.get('postcode','')):continue
  index.setdefault((norm(x['suburb']),x['postcode']),[]).append(x)
 return rows,index,meta
def match(index,suburb,address):
 m=re.search(r'\bNSW\s+(\d{4})\b',address,re.I)
 if not m:
  # Existing NSW alert leads sometimes omit NSW; require a postcode and exclude explicit non-NSW states.
  if re.search(r'\b(ACT|VIC|QLD|SA|WA|TAS|NT)\b',address,re.I):return None
  m=re.search(r'\b(2\d{3})\s*$',address)
 if not m:return None
 items=index.get((norm(suburb),m[1]),[])
 if len(items)!=1:return None
 row=items[0]
 # Only named, non-empty metrics as shipped; no transformations of licensed source.
 return {k:row[k] for k in ('sal_code','suburb','postcode','council','region',*METRICS)}
def load_index():
 f=C/'bowerbird_suburbs.csv'
 if not f.exists():return {},{}
 raw=f.read_bytes();rows,idx,meta=parse(raw)
 receipt=json.loads((C/'bowerbird_export_receipt.json').read_text())
 return idx,{'retrieved_at':receipt['retrieved_at'],'source':receipt['source'],'row_count':len(rows),'sha256':hashlib.sha256(raw).hexdigest(),'attribution':meta}
def main():
 idx,meta=load_index()
 if not idx:raise SystemExit('No validated Bowerbird export')
 from builder_refresh import merged_rows
 listings=json.loads((D/'property_first_candidates.json').read_text()).get('rows',[])+merged_rows()
 rows=[{'address':r['address'],'metrics':m} for r in listings if (m:=match(idx,r.get('suburb',''),r['address']))]
 result={'generated':datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(),'retrieved_at':meta['retrieved_at'],'source':meta['source'],'source_rows':meta['row_count'],'source_sha256':meta['sha256'],'attribution':meta['attribution'],'matched_properties':len(rows),'rows':rows,'limitations':'2025 suburb all-dwelling median; 2020–2025 median change; derived postcode-rent/suburb-price gross yield; recorded area crime per 1,000; PTAL area proxy. Not a property-level valuation, current listing or commute route. Original private-use CSV retained with licence. No socioeconomic demographic scoring.'}
 out=D/'bowerbird_property_evidence.json';t=out.with_suffix('.tmp');t.write_text(json.dumps(result,indent=2)+'\n');t.replace(out)
 print('BOWERBIRD',meta['row_count'],'suburbs;',len(rows),'matched property references')
if __name__=='__main__':main()
