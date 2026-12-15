"""Normalize reviewed public reports; never infer title, building safety or value from registration."""
import json,re,datetime,urllib.parse,pathlib
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent; D=ROOT/'data'
def load(n):return json.loads((D/n).read_text())
def write(n,d):
 p=D/n;t=p.with_suffix('.tmp');t.write_text(json.dumps(d,indent=2)+'\n');t.replace(p)
def retain_reports(entries,previous):
 # Keep dated full observations when regenerating the older public previews.
 rows=[r for r in previous if r.get('status')=='FULL_FREE_REPORT_RETRIEVED']+entries
 return list({(r['address'],r['checked_on'],r['status'],r['source']):r for r in rows}.values())
def run():
 raw=load('five_source_live_results.json')+load('five_source_additional_results.json')
 if (D/'five_source_guided_observations.json').exists():raw+=load('five_source_guided_observations.json')
 geo={r['address']:r for r in load('openlandfabric_evidence.json')['rows']}
 strata=[];orders=[];knest=[]
 for r in raw:
  name=r['name'];a=r['address'];t=r.get('text','')
  if name=='strata':
   match=re.search(r'\b(SP\d+)\s*\n([^\n]+).*?Registered on\s*\n(\d{1,2} \w{3} \d{4})\s*\n(Active|Inactive).*?(\d+) Lots\s*\n•\s*\n(\d+)\s*\nresidential',t,re.S|re.I)
   if not match:continue
   sp,displayed,registered,status,total,residential=match.groups();g=geo.get(a,{})
   if sp!=str(g.get('legal_parcel_id','')).split('/')[-1]:continue
   # Candidate scheme from geocoder, corroborated exact street/suburb in public register.
   street=a.split(',')[0].split('/')[-1].split(' ',1)[-1].upper().replace('AVENUE','AV').replace('ROAD','RD').replace('STREET','ST')
   suburb=a.split(',')[1].strip().upper()
   if street not in displayed.upper() or suburb not in displayed.upper():continue
   reporting=re.search(r'Annual reporting completed on\s*(\d{1,2} \w{3} \d{4})',t)
   strata.append(dict(address=a,status='SCHEME_MATCHED',scheme=sp,registered_address=displayed,registration_date=datetime.datetime.strptime(registered,'%d %b %Y').date().isoformat(),scheme_status=status,total_lots=int(total),residential_lots=int(residential),annual_reporting=reporting.group(1) if reporting else None,checked_on=r['checked_on'],source=r['url'],note='Scheme corroborated; individual registered lot/title, defects and exact construction year not verified.'))
  elif name=='orders' and t:
   q=r.get('query') or dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.get('url','')).query)).get('keyword')
   if not q:continue
   no='Sorry, no results found for your search' in t
   count=re.search(r'Showing \d+ - \d+ of (\d+) results',t)
   orders.append(dict(address=a,query=q,result='NO_RESULTS_FOR_KEYWORD' if no else 'RESULTS_REQUIRE_MANUAL_REVIEW' if count else 'UNVERIFIED',result_count=0 if no else int(count.group(1)) if count else None,checked_on=r['checked_on'],source=r['url'],note='Keyword-specific search of current in-force orders only; not a property clearance or historic defects search.'))
  elif name=='knest' and 'Report preview' in t and '16 Tyler St, Jordan Springs NSW 2747' in t:
   # Preview values only; avoid treating derived ratings as independent engineering or market estimates.
   knest.append(dict(address=a,status='PREVIEW_RETRIEVED',checked_on=r['checked_on'],source=r['url'],land_m2=129,layout='3/2/2',land_value_display='269K',backyard_aspect='East',street_type='Local Road',noise='No major road or railway nearby; low aircraft noise (provider preview)',nearest_bus='Jordan Springs Shopping Centre, 190 m',nearest_supermarket='Woolworths Jordan Springs, 173 m',nearest_park='Unnamed Park, 150 m; Wianamatta Regional Park, 320 m',risk_note='Very small block and narrow frontage; price positioning data insufficient',note='Full report, detailed hazard checks, sale comparables and 3D terrain require signup. Preview is a provider assessment, not verified noise measurement, survey or valuation.'))
 now=datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat()
 write('nsw_strata_observations.json',{'generated':now,'evidence_date':max((x['checked_on'] for x in strata),default=None),'rows':list({x['address']:x for x in strata}.values())})
 write('nsw_building_order_observations.json',{'generated':now,'evidence_date':max((x['checked_on'] for x in orders),default=None),'rows':list({(x['address'],x['query']):x for x in orders}.values())})
 if (D/'knest_observations.json').exists():knest=retain_reports(knest,load('knest_observations.json')['rows'])
 write('knest_observations.json',{'generated':now,'evidence_date':max((x['checked_on'] for x in knest),default=None),'rows':knest})
 instant=[r for r in raw if r['name']=='instant']
 write('instant_property_reports_attempts.json',{'generated':now,'rows':[dict(address=r['address'],status='FORM_FAILED_NO_REPORT',checked_on=r['checked_on'],source='https://instantpropertyreports.com.au/',error=r.get('error','No validated report')) for r in instant]})
 print('NORMALIZED',len(strata),len(orders),len(knest),len(instant))
if __name__=='__main__':run()
