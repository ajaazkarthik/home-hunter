"""Versioned owner-editable acquisition filters; purchase policy remains independent."""
import json,os,hashlib,datetime,tempfile,fcntl,math
from pathlib import Path
from contextlib import ExitStack
ROOT=Path(__file__).resolve().parent
PATH=ROOT/'data/search_twice_weekly/search_criteria.json'
POLICY=ROOT/'data/rea_master_owner_policy_current.json'
MAX_DISCOVERY_MINUTES=180
BASE_RADIUS_KM=80
MIN_POPULATION=300
def discovery_radius(minutes):return max(BASE_RADIUS_KM,math.ceil(BASE_RADIUS_KM*minutes/90))
KEYS=('max_price','min_beds','min_baths','min_cars','max_commute_minutes','crime_limit_multiple_of_nsw','types','only_with_price')
DEFAULT={'max_price':1000000,'min_beds':3,'min_baths':1,'min_cars':1,'max_commute_minutes':90,'crime_limit_multiple_of_nsw':3.91,'types':['house','townhouse'],'only_with_price':True}
def validate(d):
 # Older saved criteria predate this setting; their collector always enabled it.
 d=dict(d);d.setdefault('only_with_price',True)
 if set(d)!=set(KEYS):raise ValueError('Unexpected or missing search criteria')
 p=json.loads(POLICY.read_text())
 cap=p['max_purchase_price_aud'];travel=max(p['type_policies'][t]['journey_minutes_each_way'] for t in ('house','townhouse'))
 ranges={'max_price':(100000,cap),'min_beds':(3,6),'min_baths':(1,4),'min_cars':(1,4),'max_commute_minutes':(15,MAX_DISCOVERY_MINUTES)}
 for k,(lo,hi) in ranges.items():
  if type(d[k]) is not int or not lo<=d[k]<=hi:raise ValueError(f'{k}: choose {lo} to {hi}')
 v=d['crime_limit_multiple_of_nsw']
 if type(v) not in (float,int) or not .1<=v<=3.91:raise ValueError('Crime collection ceiling: choose 0.10 to 3.91 times NSW average')
 if type(d['only_with_price']) is not bool:raise ValueError('Price display filter must be on or off')
 if d['types'] not in (['house'],['townhouse'],['house','townhouse']):raise ValueError('Choose houses, townhouses or both')
 return {k:d[k] for k in KEYS}
def read():
 if not PATH.exists():return dict(DEFAULT)
 return validate(json.loads(PATH.read_text())['criteria'])
def digest(d):return hashlib.sha256(json.dumps(d,sort_keys=True).encode()).hexdigest()
def atomic(path,data):
 fd,tmp=tempfile.mkstemp(dir=path.parent,prefix='.'+path.name)
 try:
  with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
  os.replace(tmp,path)
 finally:
  if os.path.exists(tmp):os.unlink(tmp)
def save(d,expected,confirmed):
 if confirmed!='yes':raise ValueError('Confirm before saving criteria')
 d=validate(d)
 # Lock both collection runners while saving. A running search always retains one consistent scope.
 with ExitStack() as stack:
  for path in (ROOT/'data/search_twice_weekly/.twice_weekly.lock',ROOT/'data/.weekly_refresh.lock'):
   f=stack.enter_context(path.open('a'))
   try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
   except BlockingIOError:raise ValueError('A collection run is active. Save after it finishes.')
  old=read()
  if digest(old)!=expected:raise ValueError('Criteria changed since page loaded. Reload before editing.')
  if d==old:return 'No changes needed. Existing search criteria retained.'
  folder=ROOT/'backups/search_criteria_changes';folder.mkdir(exist_ok=True)
  ts=datetime.datetime.now().astimezone().isoformat(timespec='microseconds')
  receipt={'at':ts,'previous':old,'criteria':d,'digest':digest(d),'applies':'next scheduled main search'}
  backup=folder/(datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.json')
  atomic(backup,json.dumps(receipt,indent=2).encode())
  atomic(PATH,json.dumps({'updated_at':ts,'criteria':d},indent=2).encode())
  if read()!=d:raise RuntimeError('Saved criteria verification failed; previous criteria in '+str(backup))
  return 'Saved. The next main property search uses these filters automatically; existing inventory and purchase policy are unchanged until the next completed run.'
