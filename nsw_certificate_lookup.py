"""Bounded personal NSW open-data certificate lookup, no account or automatic schedule.
Only council/date filters are qualified; require full pagination and exact address+postcode.
Certificate records are not certified construction years. No automatic age gate update.
"""
import argparse, datetime, json, re, time, urllib.request
from listing_facts import address_key
BASE='https://api.apps1.nsw.gov.au/eplanning/data/v0/'
SOURCE='https://www.planningportal.nsw.gov.au/opendata/dataset/online-pcc-data-api'
def fetch(endpoint,council,start,end,page,size=1000):
    if endpoint not in ('OC','OnlineCC','OnlineDA','OnlineCDC'):
        raise ValueError('unsupported endpoint')
    f={'filters':{'CouncilName':[council],'LodgementDateFrom':start,'LodgementDateTo':end}}
    req=urllib.request.Request(BASE+endpoint,headers={'PageSize':str(size),'PageNumber':str(page),'filters':json.dumps(f),'Accept':'application/json'})
    with urllib.request.urlopen(req,timeout=25) as res:
        return json.loads(res.read(12_000_000))
def postcode(a):
    m=re.search(r'\b(\d{4})\s*$',a or '')
    return m.group(1) if m else None
def exact(address,loc):
    full=loc.get('FullAddress','')
    return bool(postcode(address) and postcode(address)==str(loc.get('Postcode') or postcode(full)) and address_key(address)==address_key(full))
def lookup(endpoint,council,year,addresses,max_pages=4):
    if not 2019<=year<=datetime.date.today().year or not 1<=max_pages<=4 or not addresses or any(not postcode(a) for a in addresses):
        raise ValueError('requires explicit council, supported year, full addresses with postcode, and at most 4 pages')
    start,end=f'{year}-01-01',f'{year}-12-31'
    matches={a:[] for a in addresses};seen=set();expected=None;total=None
    for page in range(1,max_pages+1):
        d=fetch(endpoint,council,start,end,page)
        if d.get('PageNumber')!=page or type(d.get('TotalCount')) is not int or type(d.get('TotalPages')) is not int:
            raise ValueError('invalid pagination')
        if expected is None:expected,total=d['TotalPages'],d['TotalCount']
        elif expected!=d['TotalPages'] or total!=d['TotalCount']:raise ValueError('feed changed during scan')
        for row in d['Application']:
            ident=row.get('PlanningPortalApplicationNumber')
            if not ident or ident in seen:raise ValueError('missing or duplicate ID')
            seen.add(ident)
            if row.get('Council',{}).get('CouncilName')!=council or not start<=row.get('LodgementDate','')<=end:
                raise ValueError('server filter validation failed')
            for a in addresses:
                if any(exact(a,loc) for loc in row.get('Location',[])):
                    matches[a].append({k:row.get(k) for k in ('PlanningPortalApplicationNumber','LodgementDate','DeterminationDate','ApplicationStatus','DevPurpose','DevelopmentType','Location')})
        if page>=expected:break
        time.sleep(.35)
    complete=len(seen)==total and page>=expected
    return {'source':SOURCE,'endpoint':endpoint,'council':council,'year':year,'total':total,'scanned':len(seen),'complete':complete,'matches':matches,'status':'CERTIFICATE_RECORDS_NOT_BUILD_YEAR','note':'No match in a bounded scan is not proof of absence. OC determination does not establish final issuance or current dwelling completion.'}
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('endpoint',choices=['OC','OnlineCC','OnlineDA','OnlineCDC']);p.add_argument('council');p.add_argument('year',type=int);p.add_argument('addresses',nargs='+');a=p.parse_args()
    print(json.dumps(lookup(a.endpoint,a.council,a.year,a.addresses),indent=2))
if __name__=='__main__':main()
