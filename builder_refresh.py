"""Low-volume public builder catalogue retrieval; dated snapshots, no portal traversal."""
import datetime,hashlib,json,pathlib,re,time,urllib.parse,urllib.request,urllib.robotparser
from html.parser import HTMLParser
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent; D=ROOT/'data'
AGENT='NSWFirstHomeHunter/1.0 (private home buyer)'
SOURCES=[
 ('firstyle_feature','Firstyle','https://www.firstyle.com.au/feature-packages/','House-and-land package','firstyle'),
 ('firstyle_catalogue','Firstyle','https://www.firstyle.com.au/packages/','House-and-land package','firstyle'),
 ('firstyle_complete','Firstyle','https://www.firstyle.com.au/complete-homes/','New home — completion unverified','firstyle'),
 ('masterton_catalogue','Masterton','https://masterton.com.au/home-and-land-packages-sydney/','House-and-land package','masterton'),
 ('crystele_catalogue','Crystele','https://crystelehomes.com.au/house-land/','House-and-land package','crystele'),
 ('domaine_southwest','Domaine','https://www.domainehomes.com.au/house-and-land-regions/south-west-sydney','House-and-land package','domaine'),
]
def today():return datetime.datetime.now(ZoneInfo('Australia/Sydney')).date().isoformat()
def atomic(p,obj):
 t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(obj,indent=2,ensure_ascii=False)+'\n');t.replace(p)
class Text(HTMLParser):
 def __init__(self):super().__init__();self.skip=0;self.items=[]
 def handle_starttag(self,t,a):
  if t in ('script','style'):self.skip+=1
 def handle_endtag(self,t):
  if t in ('script','style'):self.skip=max(0,self.skip-1)
 def handle_data(self,d):
  s=' '.join(d.split())
  if s and not self.skip:self.items.append(s)
PRICE=re.compile(r'^\$([\d,]+)\*?$')
def number(s):return int(s) if re.fullmatch(r'[1-9]',s) else None
def price(s):
 m=PRICE.fullmatch(s)
 return int(m[1].replace(',','')) if m else None
def parse_firstyle(items):
 out=[]
 # HTML inline tags vary: '| 2' and separate '|'/'2' are equivalent.
 items=[y for x in items for y in (['|',x[2:]] if re.fullmatch(r'\| [1-9]',x) else [x])]
 for i,x in enumerate(items):
  m=re.fullmatch(r'(.+?) NSW (\d{4})',x)
  if not m or i<5 or i+4>=len(items):continue
  b,ba,c=map(number,[items[i-5],items[i-3],items[i-1]])
  if not all([b,ba,c]) or items[i-4]!='|' or items[i-2]!='|':continue
  addr,house,land=items[i+1:i+4]
  lm=re.fullmatch(r'Land size:\s*([\d.]+)sqm',land)
  if not house.startswith('House size:') or not lm or not addr:continue
  p=price(items[i+4])
  # Unpriced cards are recorded, never promoted as priced matches.
  if p is None and items[i+4] not in ('Enquire','Brochure'):continue
  out.append(dict(address=f'{addr}, {x} ({house.removeprefix("House size: ") } design)',suburb=m[1],beds=b,bathrooms=ba,parking=c,land_m2=float(lm[1]),guide_low=p,guide_high=p,card_design=house,lot_address=f'{addr}, {x}'))
 return out
def parse_masterton(items):
 out=[]
 for i,x in enumerate(items):
  if x!='PACKAGE PRICE' or i<2 or i+6>=len(items):continue
  sub,lot=items[i-2:i]
  if not lot.lower().startswith('lot '):continue
  p=price(items[i+1]);b,ba,c=map(number,items[i+2:i+5])
  lm=re.fullmatch(r'([\d.]+)m',items[i+5])
  if p is None or not all([b,ba,c]) or not lm or items[i+6]!='2':continue
  lot=lot.replace(',','').strip()
  out.append(dict(address=f'{lot}, {sub} NSW (design {p})',suburb=sub,beds=b,bathrooms=ba,parking=c,land_m2=float(lm[1]),guide_low=p,guide_high=p,lot_address=f'{lot}, {sub} NSW'))
 return out
def locality_names():
 data=json.loads((D/'suburb_discovery_universe.json').read_text()) if (D/'suburb_discovery_universe.json').exists() else {}
 names={str(r.get('suburb','')).strip() for r in data.get('rows',[])}
 names.update(['South Nowra','Wilton','Austral','Huntley','Bringelly','Goulburn','North Rothbury','Lochinvar','Airds','Appin','Tahmoor'])
 return sorted((n for n in names if n),key=len,reverse=True)
def split_lot(label,names):
 for sub in names:
  if label.casefold().endswith(' '+sub.casefold()):return label[:-len(sub)].strip(),sub
 return None,None
def parse_crystele(items):
 names=locality_names();out=[]
 for i,x in enumerate(items):
  p=price(x)
  if p is None or i<2 or i+5>=len(items):continue
  lot,design=items[i-2:i]
  if not lot.lower().startswith('lot '):continue
  b,ba,c=map(number,items[i+1:i+4])
  if not all([b,ba,c]) or not re.fullmatch(r'[\d.]+ m²',items[i+4]):continue
  street,sub=split_lot(lot,names)
  if not sub:continue
  # Card area is floor area, not land size; never substitute it.
  a=f'{street}, {sub} NSW'
  out.append(dict(address=f'{a} ({design})',suburb=sub,beds=b,bathrooms=ba,parking=c,land_m2=None,guide_low=p,guide_high=p,card_design=design,lot_address=a))
 return out
def parse_domaine(items):
 names=locality_names();out=[]
 for i,x in enumerate(items):
  p=price(x)
  if p is None or i<1 or i+20>=len(items):continue
  lot=items[i-1]
  if not lot.lower().startswith('lot ') or items[i+1:i+3]!=['House Design',':']:continue
  design=items[i+3]
  try:j=items.index('Lot Size',i+4,i+19)
  except ValueError:continue
  if j+8>=len(items) or items[j+1]!=':' or items[j+3]!='2' or items[j+8]!='View Package':continue
  m=re.fullmatch(r'([\d.]+)m',items[j+2]);b=number(items[j+4]);c=number(items[j+7])
  try:ba=float(items[j+6])
  except ValueError:continue
  if not m or not b or not c or not 0<ba<=9:continue
  street,sub=split_lot(lot,names)
  if not sub:continue
  a=f'{street}, {sub} NSW'
  out.append(dict(address=f'{a} ({design})',suburb=sub,beds=b,bathrooms=ba,parking=c,land_m2=float(m[1]),guide_low=p,guide_high=p,card_design=design,lot_address=a))
 return out
def retrieve(url,limit=6_000_000):
 req=urllib.request.Request(url,headers={'User-Agent':AGENT})
 with urllib.request.urlopen(req,timeout=15) as r:
  if urllib.parse.urlsplit(r.url).hostname!=urllib.parse.urlsplit(url).hostname:raise ValueError('Unexpected host redirect')
  raw=r.read(limit+1)
 if len(raw)>limit:raise ValueError('Size limit')
 return raw
def identity(x):
 # Stable design identity where present; previous hand-researched entries matched by lot/layout/price for dedupe.
 return re.sub('[^a-z0-9]','',x['address'].split(' (')[0].lower().replace('nsw',''))
def lot_key(x):
 a=x.get('lot_address') or x['address'].split(' (')[0]
 a=re.sub(r'\b\d{4}$','',a)
 a=a.lower().replace('aquitaine','aquitane').replace('nsw','')
 a=re.sub(r'\bavenue\b','ave',a)
 return re.sub('[^a-z0-9]','',a)
def fingerprint(x):return (str(x.get('provider')).lower(),lot_key(x),x.get('beds'),x.get('bathrooms'),x.get('parking'),x.get('guide_high'))
def eligible(r):return r['guide_high'] is not None and r['guide_high']<=950000 and r['beds']>=3 and r['bathrooms']>=2 and r['parking']>=1
def run():
 path=D/'builder_catalogue_current.json';prev=json.loads(path.read_text()) if path.exists() else {'sources':{}}
 state=prev['sources'];robots={}
 for sid,provider,url,kind,parser in SOURCES:
  host=urllib.parse.urlsplit(url).scheme+'://'+urllib.parse.urlsplit(url).netloc
  old=state.get(sid,{})
  try:
   if host not in robots:
    rp=urllib.robotparser.RobotFileParser();rp.parse(retrieve(host+'/robots.txt',200000).decode(errors='replace').splitlines());robots[host]=rp
   if not robots[host].can_fetch(AGENT,url):raise ValueError('robots disallows public page')
   raw=retrieve(url);p=Text();p.feed(raw.decode(errors='replace'))
   rows={'firstyle':parse_firstyle,'masterton':parse_masterton,'crystele':parse_crystele,'domaine':parse_domaine}[parser](p.items)
   if not rows:raise ValueError('Empty parse; retain prior data and flag schema')
   rows=list({(r['address'],r.get('guide_high'),r.get('beds'),r.get('bathrooms'),r.get('parking')):r for r in rows}.values())
   for r in rows:
    r.update(type=kind,new_kind=kind,provider=provider,listing_url=url,research_date=today(),feed_screen='NEW BUILD LEAD — not purchase cleared',risk_notes='Direct public builder catalogue; availability, exact site, registration, completion and delivered cost unverified.',source_id=sid)
   state[sid]={'status':'FETCHED_PARSED','checked_on':today(),'source':url,'sha256':hashlib.sha256(raw).hexdigest(),'cards':len(rows),'priced_matches':sum(eligible(r) for r in rows),'rows':rows}
   # Persist normalized dated observation; no full copyrighted page copies.
   snap=D/'builder_snapshots';snap.mkdir(exist_ok=True)
   atomic(snap/(today()+'_'+sid+'.json'),state[sid])
  except Exception as e:state[sid]={**old,'status':'FAILED_RETAINED_PRIOR' if old.get('rows') else 'BLOCKED_OR_FAILED','attempted_on':today(),'source':url,'error':type(e).__name__+': '+str(e)[:180]}
  time.sleep(1.1)
 atomic(path,{'generated':today(),'sources':state})
 print('BUILDER',[(k,v['status'],v.get('cards',0),v.get('priced_matches',0)) for k,v in state.items()],flush=True)
 return state
def merged_rows():
 # Keep independently researched snapshot intact; suppress duplicate options when current direct data matches.
 manual=json.loads((D/'new_build_observations.json').read_text()).get('rows',[])
 path=D/'builder_catalogue_current.json'
 state=json.loads(path.read_text()).get('sources',{}) if path.exists() else {}
 live={}
 for v in state.values():
  for r in v.get('rows',[]):
   if not eligible(r):continue
   f=fingerprint(r)
   if f not in live:live[f]={**r,'source_refresh_status':v['status']}
 # Preserve existing address identities for matches so linked historical evidence stays stable.
 result=[];used=set()
 for r in manual:
  f=fingerprint(r)
  if f in live:
   updated=live[f];result.append({**r,**updated,'address':r['address'],'risk_notes':r.get('risk_notes','')+'; '+updated['risk_notes']});used.add(f)
  else:result.append({**r,'source_refresh_status':'DATED_RESEARCH_ONLY'})
 for f,r in live.items():
  if f not in used:result.append(r)
 return result
if __name__=='__main__':
 state=run()
 if any(x.get('status')!='FETCHED_PARSED' for x in state.values()):raise SystemExit(1)
