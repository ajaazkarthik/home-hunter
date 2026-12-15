"""Personal first-home supplementary lookup. One explicit Proplo address, no scheduled batch."""
import argparse,datetime,fcntl,json,os,pathlib,subprocess,uuid
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
ROUTER=pathlib.Path.home()/'.local/bin/browser-route'
URL='https://proplo.com.au/value/'
def validate_receipt(receipt,street,suburb,postcode):
    rows=receipt.get('results',[])
    if receipt.get('closed') is not True or len(rows)!=1:
        raise ValueError('UNCLOSED_OR_AMBIGUOUS_RESULT')
    r=rows[0]
    if (r.get('route'),r.get('reason'),r.get('task'),r.get('status'))!=('LIGHTPANDA_HEADLESS','SUCCESS','EXACT_ADDRESS_VALUATION',200):
        raise ValueError('NO_QUALIFIED_RESULT')
    if r.get('address','').casefold()!=(street+', '+suburb).casefold() or r.get('stableSamples',0)<4:
        raise ValueError('ADDRESS_OR_STABILITY_MISMATCH')
    lo,mid,hi=(r.get(k) for k in ('low','mid','high'))
    if any(type(x) is not int for x in (lo,mid,hi)) or not 0<lo<=mid<=hi:
        raise ValueError('INVALID_RANGE')
    return dict(address=f'{street}, {suburb} NSW {postcode}',provider='Proplo',source=URL,
                as_of=datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(),
                status='RETRIEVED_INDICATIVE',low=lo,mid=mid,high=hi,route=r['route'],
                notes='Personal exact-address model estimate; four stable readings. Not a sale, survey, formal valuation or purchase clearance.')
def save(item,path=None):
    path=path or ROOT/'data/free_valuation_observations.json'
    lock=path.with_suffix('.lock')
    with lock.open('a+') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        d=json.loads(path.read_text())
        d.setdefault('records',[]).append(item)
        d.setdefault('attempts',[]).append({k:item[k] for k in ('address','as_of','status')})
        d['generated']=item['as_of']
        tmp=path.with_name(path.name+'.personal.tmp')
        tmp.write_text(json.dumps(d,indent=2)+'\n')
        os.replace(tmp,path)
def save_attempt(address,status,path=None):
    """Record a failed lookup (attempts only) so scheduled runs skip it until the reuse window passes."""
    path=path or ROOT/'data/free_valuation_observations.json'
    lock=path.with_suffix('.lock')
    with lock.open('a+') as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        d=json.loads(path.read_text())
        d.setdefault('attempts',[]).append(dict(address=address,as_of=datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(),status=status))
        tmp=path.with_name(path.name+'.personal.tmp')
        tmp.write_text(json.dumps(d,indent=2)+'\n')
        os.replace(tmp,path)
def lookup(street,suburb,postcode):
    job='personal-proplo-'+uuid.uuid4().hex
    subprocess.run([str(ROUTER),'api',job,URL,'UNAVAILABLE','NO_AUTHORIZED_API_FOR_TASK'],check=True,capture_output=True,text=True,timeout=10)
    r=subprocess.run([str(ROUTER),'proplo-valuation',job,street,suburb,postcode],check=True,capture_output=True,text=True,timeout=60)
    return validate_receipt(json.loads(r.stdout),street,suburb,postcode)
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('provider',choices=['proplo']);p.add_argument('street');p.add_argument('suburb');p.add_argument('postcode')
    a=p.parse_args(argv)
    try:
        item=lookup(a.street,a.suburb,a.postcode);save(item)
        print(json.dumps(item));return 0
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        print(json.dumps({'status':'NO_NEW_EVIDENCE','reason':type(e).__name__,'prior_evidence':'preserved'}));return 2
if __name__=='__main__':raise SystemExit(main())
