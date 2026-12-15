"""Permitted on-demand source operations for the canonical building age cache.
Public APIs only; no portal scraping. Certificate windows shared across properties.
"""
import datetime,hashlib,io,json,math,os,pathlib,sqlite3,tempfile,time,urllib.request
import building_age as age
from nsw_official_parcels import query,arc
from nsw_certificate_lookup import fetch,exact
ROOT=age.ROOT
WINDOWS=ROOT/'data/building_age_certificate_windows'
IMAGES=ROOT/'evidence/building_age_images'
def atomic(path,obj):
 path.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:json.dump(obj,f);tmp=f.name
 os.replace(tmp,path)
def certificate_window(endpoint,council,year,root=WINDOWS):
 if endpoint not in ('OC','OnlineCC','OnlineDA','OnlineCDC') or not 2019<=year<=int(age.today()[:4]):raise ValueError('unsupported certificate query')
 name=hashlib.sha256(f'{endpoint}|{council}|{year}'.encode()).hexdigest()
 path=root/(name+'.json')
 if path.exists():return json.loads(path.read_text()),True
 start,end=f'{year}-01-01',f'{year}-12-31';seen=set();rows=[];total=None;pages=None
 for page in range(1,5):
  d=fetch(endpoint,council,start,end,page)
  if d.get('PageNumber')!=page or type(d.get('TotalCount')) is not int or type(d.get('TotalPages')) is not int:raise ValueError('pagination validation failed')
  if total is None:total,pages=d['TotalCount'],d['TotalPages']
  elif (total,pages)!=(d['TotalCount'],d['TotalPages']):raise ValueError('changed dataset')
  for row in d['Application']:
   ident=row.get('PlanningPortalApplicationNumber')
   if not ident or ident in seen or row.get('Council',{}).get('CouncilName')!=council or not start<=str(row.get('LodgementDate') or '')[:10]<=end:raise ValueError('scope or uniqueness validation failed')
   seen.add(ident);rows.append({k:row.get(k) for k in ('PlanningPortalApplicationNumber','LodgementDate','DeterminationDate','ApplicationStatus','DevPurpose','DevelopmentType','Location')})
  if page>=pages:break
  time.sleep(.35)
 result=dict(endpoint=endpoint,council=council,year=year,checked_on=age.today(),total=total,scanned=len(rows),complete=len(rows)==total and page>=pages,rows=rows)
 # incomplete windows are retained as evidence but NOT called fully searched; no blind repeat.
 atomic(path,result);return result,False
def certificate(c,endpoint,council,year,addresses,root=WINDOWS):
 sid={'OC':'oc','OnlineCC':'cc','OnlineDA':'da','OnlineCDC':'cdc'}[endpoint]
 eligible=[a for a in addresses if age.assess(age.records(c,a),address=a)['status']!='CONFIRMED']
 if not eligible:return {'cached_confirmed':len(addresses),'network':False,'matches':{}}
 d,cached=certificate_window(endpoint,council,year,root)
 out={}
 for a in eligible:
  if not age.pc(a):raise ValueError('full exact address with postcode required')
  hits=[r for r in d['rows'] if any(exact(a,l) for l in r.get('Location') or [])]
  summary=dict(council=council,year=year,scanned=d['scanned'],total=d['total'],complete=d['complete'],matches=hits,note='Certificate record/determination not verified final issue or construction year; no-match restricted to this window.')
  age.add(c,a,sid,'EVIDENCE' if hits else 'NO_MATCH' if d['complete'] else 'UNAVAILABLE','https://www.planningportal.nsw.gov.au/opendata/dataset/online-pcc-data-api',summary,d['checked_on'])
  out[a]=len(hits)
 c.commit();return dict(network=not cached,matches=out,complete=d['complete'],scanned=d['scanned'],total=d['total'])
def latest(c,a,sid):
 return next((r for r in reversed(age.records(c,a)) if r['source']==sid),None)
def due(r):
 if not r:return True
 return r['status']=='UNAVAILABLE' and (datetime.date.fromisoformat(age.today())-datetime.date.fromisoformat(r['observed_on'])).days>=30
def parcel_and_strata(c,a):
 if age.assess(age.records(c,a),address=a)['status']=='CONFIRMED':return {'status':'CACHED_CONFIRMED'}
 r=latest(c,a,'parcel')
 if r and r['status']=='EVIDENCE' and isinstance(r['detail'],dict):d=r['detail']
 elif r and not due(r):return {'status':'CACHED_SOURCE','record':r}
 else:
  # Never replace unit with building number for legal identity.
  try:d=query(a)
  except Exception as e:return age.add(c,a,'parcel','UNAVAILABLE','NSW Spatial Services',type(e).__name__)
  if not d.get('official_address') or __import__('listing_facts').address_key(d['official_address'])!=age.key(a):
   return age.add(c,a,'parcel','NO_MATCH','NSW Spatial Services',d)
  if not d.get('verification','').startswith('ADDRESS_POINT_MATCHED'):return age.add(c,a,'parcel','NO_MATCH','NSW Spatial Services',d)
  age.add(c,a,'parcel','EVIDENCE',d.get('source_address_layer') or 'NSW Spatial Services',d)
 plans={x.get('planlabel') for x in d.get('cadastre_parcels',[]) if x.get('planlabel')}
 if len(plans)==1 and (due(latest(c,a,'strata')) or (next(iter(plans)).startswith('SP') and latest(c,a,'strata') and latest(c,a,'strata')['status']=='NO_MATCH')):
  plan=next(iter(plans))
  if plan.startswith('SP') and plan[2:].isdigit():
   u='https://portal.spatial.nsw.gov.au/server/rest/services/StrataHub/FeatureServer/0/query'
   try:
    rows=arc(u,{'where':'plannumber='+plan[2:],'outFields':'plannumber,registrationdate,address,lottotal,planlabel','returnGeometry':'false'}).get('features',[])
    x=rows[0]['attributes'] if len(rows)==1 else None
    if x and x.get('planlabel')==plan:
     reg=x.get('registrationdate');x['registered']=datetime.datetime.fromtimestamp(reg/1000,datetime.timezone.utc).date().isoformat() if reg else None
     x['plan']=plan;x['match']='Exact official address point and cadastral plan joined to StrataHub plan number';age.add(c,a,'strata','EVIDENCE',u,x)
    else:age.add(c,a,'strata','NO_MATCH',u,'Exact SP not uniquely returned: '+plan)
   except Exception as e:age.add(c,a,'strata','UNAVAILABLE',u,type(e).__name__)
  elif plan.startswith('DP') and '/' not in a.split(',')[0]:age.add(c,a,'strata','NOT_APPLICABLE','NSW official cadastre','DP '+plan+'; no SP at matched point; title not certified.')
 c.commit();return d
def sales(c,a):
 if age.assess(age.records(c,a),address=a)['status']=='CONFIRMED' or not due(latest(c,a,'sales')):return
 path=ROOT/'data/valuer_general/subject_suburbs_sales.sqlite'
 if not path.exists():return age.add(c,a,'sales','UNAVAILABLE',str(path),'Local historical mirror missing')
 from sale_archive import parts,lot_key
 p=parts(a);r=latest(c,a,'parcel')
 if not p:return age.add(c,a,'sales','UNAVAILABLE',str(path),'Exact street address not parsed')
 lots=set()
 if r and isinstance(r['detail'],dict):
  for x in r['detail'].get('cadastre_parcels',[]):
   l=x.get('lotnumber');plan=x.get('planlabel')
   if l and plan:lots.add(f'{l}/{plan}')
 if len(lots)!=1:return age.add(c,a,'sales','UNAVAILABLE',str(path),'Exact subject lot/plan not uniquely verified; no inference.')
 lot=next(iter(lots));suburb,num,unit,street,postcode=p
 with sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True) as db:
  raw=db.execute('SELECT property_address,contract_date,settlement_date,nature_code,legal,price,postcode,is_ordinary_sale FROM sales WHERE lower(suburb)=? AND house_number=?',(suburb.lower(),num)).fetchall()
 rows=[dict(address=x[0],contract=x[1],settlement=x[2],nature=x[3],lot=x[4],price=x[5]) for x in raw if lot_key(x[4])==lot and (not postcode or postcode==str(x[6])) and x[7] and x[3] in ('V','R')]
 return age.add(c,a,'sales','EVIDENCE' if rows else 'NO_MATCH',str(path.relative_to(ROOT)),{'matched_lot':lot,'transactions':rows,'note':'Local mirror incomplete; vacant/residence sale dates not construction dates.'})
def imagery(c,a,years=(1986,1991,1998,2004,2013)):
 if age.assess(age.records(c,a),address=a)['status']=='CONFIRMED':return {'status':'CACHED_CONFIRMED'}
 if latest(c,a,'imagery'):return {'status':'CACHED_SOURCE','record':latest(c,a,'imagery')}
 r=latest(c,a,'parcel')
 if not r or not isinstance(r['detail'],dict) or not r['detail'].get('lat') or not r['detail'].get('lon'):return {'status':'PENDING','reason':'Exact address point required'}
 from PIL import Image,ImageDraw,ImageStat
 path=IMAGES/(hashlib.sha256(age.key(a).encode()).hexdigest()[:20]+'_'+str(years[0])+'_'+str(years[-1])+'.jpg')
 meta=path.with_suffix('.json')
 if path.exists() and meta.exists():return {'status':'AWAITING_VISUAL_REVIEW','file':str(path),'cached':True,'coverage':json.loads(meta.read_text())}
 lat,lon=r['detail']['lat'],r['detail']['lon'];z=18;sz=160;n=2**z;x=(lon+180)/360*n*256;y=(1-math.asinh(math.tan(math.radians(lat)))/math.pi)/2*n*256;left,top=int(x)-sz//2,int(y)-sz//2
 years=tuple(years)+('mosaic',);out=Image.new('RGB',(sz*len(years),sz+20),'white');draw=ImageDraw.Draw(out);coverage={}
 for j,year in enumerate(years):
  im=Image.new('RGB',(sz,sz),'#aaaaaa');ok=bad=0
  for ix in range(left//256,(left+sz-1)//256+1):
   for iy in range(top//256,(top+sz-1)//256+1):
    u=f'https://portal.spatial.nsw.gov.au/tileservices/Hosted/HistoricalImagery{year}/MapServer/tile/{z}/{iy}/{ix}' if year!='mosaic' else f'https://maps.six.nsw.gov.au/arcgis/rest/services/public/NSW_Imagery/MapServer/tile/{z}/{iy}/{ix}'
    try:
     with urllib.request.urlopen(u,timeout=10) as res:tile=Image.open(io.BytesIO(res.read(2_000_000))).convert('RGB')
     if max(ImageStat.Stat(tile).stddev)<2:raise ValueError('blank')
     im.paste(tile,(ix*256-left,iy*256-top));ok+=1
    except Exception:bad+=1
  d=ImageDraw.Draw(im);mid=sz//2;d.line((mid-8,mid,mid+8,mid),fill='red');d.line((mid,mid-8,mid,mid+8),fill='red')
  out.paste(im,(j*sz,20));draw.text((j*sz+2,2),f'{year} {ok}/{ok+bad}',fill='black');coverage[str(year)]=dict(usable=ok,missing=bad)
 path.parent.mkdir(parents=True,exist_ok=True);out.save(path,quality=92);atomic(meta,coverage)
 return {'status':'AWAITING_VISUAL_REVIEW','file':str(path),'cached':False,'coverage':coverage}
