"""Adapted from D:/workspace/repo/home-search REA/Domain JSON readers.
Offline, permission-gated imports only. No browser evasion or portal network calls.
"""
import argparse,datetime,json,re,pathlib,sqlite3,urllib.parse
from html.parser import HTMLParser
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/'data'
DROP=DATA/'authorized_listing_drops'
INBOX=DATA/'legacy_listing_imports'
PERMISSION='OWNER_AUTHORIZED_FIRST_PARTY_ALERT_OR_AGENT_FEED'
def walk(node,source):
    # Adapted from _find_listings_in_next_data / _walk_for_listings.
    if isinstance(node,list):
        for item in node:yield from walk(item,source)
    elif isinstance(node,dict):
        if source=='domain':
            raw=node.get('listingModel') or node
            valid=isinstance(raw,dict) and (raw.get('id') or node.get('id')) and raw.get('address') and (raw.get('features') or raw.get('propertyFeatures'))
        else:
            valid=(node.get('listingId') or node.get('id')) and (node.get('address') or node.get('propertyAddress')) and (node.get('features') or node.get('propertyFeatures'))
        if valid:yield node
        else:
            for value in node.values():
                if isinstance(value,(dict,list)):yield from walk(value,source)
def guide(value):
    if isinstance(value,(int,float)) and not isinstance(value,bool):return (int(value),int(value)) if 50000<=value<=100000000 else (None,None)
    s=str(value or '').strip()
    if re.search(r'contact|auction|from|starting|offers over|above|\bPOA\b',s,re.I):return None,None
    matches=re.findall(r'\$\s*([\d,]+(?:\.\d+)?)\s*([km])?|\b([\d,]+(?:\.\d+)?)\s*([km])\b',s,re.I)
    vals=[]
    for a,b,c,d in matches:
        v=float((a or c).replace(',',''))*{'k':1000,'m':1000000,'':1}[(b or d).lower()]
        if 50000<=v<=100000000:vals.append(int(v))
    if len(vals)==1 and re.search(r'[-–]|\bto\b',s,re.I):return None,None
    return (min(vals),max(vals)) if 1<=len(vals)<=2 else (None,None)
def tags(r):
    t=' '.join(str(r.get(k) or '') for k in ('headline','description','propertyType','listingType','category','displayPrice')).casefold()
    out=[]
    for name,pattern in [('DECEASED_ESTATE',r'deceased estate|executor(?:s)? sale'),('MORTGAGEE',r'mortgagee in possession|mortgagee sale'),('HOUSE_LAND',r'house\s*(?:and|&)\s*land|house.land package'),('NEW_HOME',r'brand.new|newly built|turnkey'),('MOTIVATED_VENDOR',r'must be sold|urgent sale|motivated vendor')]:
        if re.search(pattern,t):out.append(name)
    return out
def normalize(node,source,observed):
    r=(node.get('listingModel') or node) if source=='domain' else node
    addr=r.get('address') or r.get('propertyAddress') or {}
    if isinstance(addr,dict):
        street=' '.join(str(addr.get(k) or '') for k in ('streetNumber','streetName')).strip() or addr.get('streetAddress') or addr.get('street') or ''
        full=addr.get('displayAddress') or addr.get('full') or f"{street}, {addr.get('suburb') or addr.get('locality') or ''} {addr.get('state') or ''} {addr.get('postcode') or ''}"
    else:full=str(addr)
    full=re.sub(r',\s*NSW\s*,?\s*',' NSW ',str(full),flags=re.I)
    full=' '.join(full.split())
    if not re.fullmatch(r'.{4,125},\s*[^,]+\s+NSW\s+\d{4}',full,re.I):return None
    status=str(r.get('status') or r.get('listingStatus') or '').casefold()
    if re.search(r'sold|withdrawn|under.offer|under.contract|off.market|leased|(?<!cur)rent',status+' '+str(r.get('listingType') or '').casefold()):return None
    url=r.get('listingUrl') or r.get('url') or r.get('canonicalUrl') or node.get('url') or ''
    host='www.domain.com.au' if source=='domain' else 'www.realestate.com.au'
    if url.startswith('/'):url='https://'+host+url
    u=urllib.parse.urlparse(url)
    if u.scheme!='https' or u.hostname not in {host,host.removeprefix('www.')} or u.path in ('','/') or '/sale/' in u.path or '/buy/' in u.path or '/property-profile/' in u.path:return None
    url=urllib.parse.urlunparse((u.scheme,u.netloc,u.path,'','',''))
    f=r.get('features') or r.get('propertyFeatures') or {}
    try:beds=int(f.get('beds') or f.get('bedrooms') or r.get('bedrooms') or 0);baths=int(f.get('baths') or f.get('bathrooms') or r.get('bathrooms') or 0)
    except (ValueError,TypeError):return None
    price=r.get('price') or r.get('displayPrice')
    if isinstance(price,dict):
        price_text=price.get('displayPrice') or price.get('displayValue') or price.get('display') or price.get('value')
        lo,hi=guide(price_text)
        if not price_text and isinstance(price.get('min'),(int,float)) and isinstance(price.get('max'),(int,float)) and 50000<=price['min']<=price['max']<=100000000:lo,hi=int(price['min']),int(price['max'])
    else:lo,hi=guide(price)
    typ=str(r.get('propertyType') or node.get('propertyType') or 'Unknown')
    type_map={'house':'House','townhouse':'Townhouse','villa':'Villa','unit':'Apartment','apartment':'Apartment','unitapartment':'Apartment','duplex':'Duplex'}
    typ=type_map.get(typ.casefold().replace(' ',''),'Unknown')
    flags=tags(r)
    if 'HOUSE_LAND' in flags:typ='House and land package' # not occupied or total cost verified
    return dict(address=full,beds=beds,bathrooms=baths,parking=f.get('carSpaces') or f.get('parkingSpaces'),type=typ,low=lo,high=hi,source_url=url,source_name=source+' authorised snapshot',checked_on=observed,status='SOURCE_SNAPSHOT_NOT_AGENT_CONFIRMED',notes='; '.join(flags+['Historical/snapshot evidence; verify availability, price, title and total costs.']),listing_id=source+'-'+str(r.get('listingId') or r.get('id') or node.get('id')),opportunity_tags=flags)
class Embedded(HTMLParser):
    def __init__(self):super().__init__();self.active=False;self.parts=[];self.blobs=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='script' and (a.get('id')=='__NEXT_DATA__' or a.get('type')=='application/json'):
            self.active=True;self.parts=[]
    def handle_data(self,data):
        if self.active:self.parts.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.active:
            self.active=False
            try:self.blobs.append(json.loads(''.join(self.parts)))
            except ValueError:pass
def parse(raw,source,observed):
    if source not in ('rea','domain'):raise ValueError('Unsupported source')
    try:blobs=[json.loads(raw)]
    except ValueError:
        p=Embedded();p.feed(raw);blobs=p.blobs
    rows={}
    for b in blobs:
        for n in walk(b,source):
            try:r=normalize(n,source,observed)
            except (TypeError,ValueError,AttributeError):continue
            if r:rows.setdefault(r['listing_id'],r)
    return list(rows.values())
def run():
    INBOX.mkdir(exist_ok=True)
    count=0
    for f in sorted(list(INBOX.glob('*.json'))+list(INBOX.glob('*.html')))[:100]:
        if f.name.endswith('.receipt.json') or f.stat().st_size>20_000_000:continue
        receipt=f.with_suffix('.receipt.json')
        if not receipt.is_file():continue
        a=json.loads(receipt.read_text())
        if a.get('permission')!=PERMISSION or not a.get('authorization_reference') or a.get('source') not in ('rea','domain'):continue
        observed=datetime.date.fromisoformat(a['observed_on']).isoformat()
        if observed>datetime.datetime.now(ZoneInfo('Australia/Sydney')).date().isoformat():continue
        rows=parse(f.read_text(),a['source'],observed)
        if not rows:continue
        DROP.mkdir(exist_ok=True)
        (DROP/('legacy_'+f.stem+'.json')).write_text(json.dumps({'permission':PERMISSION,'source_type':'owner_alert','received_on':observed,'listings':rows},indent=2))
        count+=len(rows)
    print('LEGACY_AUTHORISED_SNAPSHOT_ROWS',count)
    return count
if __name__=='__main__':run()
