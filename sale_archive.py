"""Exact-dwelling matches in the private NSW PSI-derived mirror (unit field preserved)."""
import csv
import datetime
import hashlib
import io
import json
import re
import zipfile
from collections import defaultdict

from listing_facts import address_key

ARCHIVE='data/valuer_general/psi_6yr_thirdparty_20261116.zip'
# Subject lot references established by contract review in MASTER_PROPERTY_RESEARCH.md.
CONTRACT_LOTS={
    '79 Sciberras Avenue, Schofields':'19/SP95222','6/5-7 Fuller Street, Seven Hills':'6/SP74251',
    '49/47 Wentworth Avenue, Westmead':'49/SP32940','2/18-22 High Street, Granville':'2/SP53957',
    '7/18-20 Robert Street, Telopea':'7/SP50860','20/46 Stewart Street, Ermington':'20/SP67678',
    '2/56 Osborne Road, Marayong':'2/SP53100','49 Vasanta Glade, Woodcroft':'30/SP87990',
    '13 Kellaway Street, Doonside':'28/DP246741','27 Davis Road, Marayong':'5/DP243478',
}


def lot_key(text):
    match=re.fullmatch(r'(\d+[A-Z]?)\s*/+\s*(SP|DP)?\s*(\d+)',str(text or '').strip().upper())
    return f'{match[1]}/{match[2] or "DP"}{match[3]}' if match else ''


def parts(address):
    street,sep,place=address.partition(',')
    if not sep or re.search(r'\b(?:ACT|VIC|QLD|SA|WA|TAS|NT)\b',place):return None
    suburb=re.sub(r'\s+(?:NSW\s*)?(?:\d{4})?$','',place.strip(),flags=re.I).strip().upper()
    match=re.fullmatch(r'(?:Unit\s+)?(?:(\w+)\s*/\s*)?(\d+\w?(?:[-–—]\d+\w?)?)\s+(.+)',street.strip(),re.I)
    if not match:return None
    postcode=re.search(r'\b(\d{4})$',place)
    return suburb,match[2].upper().replace('–','-').replace('—','-'),(match[1] or '').upper(),address_key(match[3]),postcode[1] if postcode else ''


def prepare(index,keys):
    lots={index.key(a):lot_key(lot) for a,lot in CONTRACT_LOTS.items()}
    for key in keys:
        for note in index.notes[key]:
            v=note['summary']
            if note['check']=='sale' and isinstance(v,dict) and v.get('title_ref'):
                lots.setdefault(key,lot_key(v['title_ref']))
            if note['check']=='lot' and isinstance(v,str):
                lots.setdefault(key,lot_key(v))
    targets={}
    for key in keys:
        names=[r['address'] for r in index.facts[key]]
        names.extend(a for a,l in CONTRACT_LOTS.items() if index.key(a)==key)
        choices={p for a in names if (p:=parts(a))}
        # When more complete input includes a postcode, require agreement on it.
        codes={p[4] for p in choices if p[4]}
        choices={(*p[:4], next(iter(codes)) if len(codes)==1 else p[4]) for p in choices}
        targets[key]=dict(addresses=sorted(choices),lot=lots.get(key,''))
    return targets


def scan(archive,targets):
    by_street=defaultdict(set)
    by_lot=defaultdict(set)
    sales=defaultdict(dict)
    for key,spec in targets.items():
        for sub,num,*_ in spec['addresses']:by_street[(sub,num)].add(key)
        if spec['lot']:by_lot[spec['lot']].add(key)
    with archive.open(next(f for f in archive.namelist() if f.lower().endswith('.csv'))) as raw:
        rows=csv.reader(io.TextIOWrapper(raw,encoding='utf-8-sig',newline=''))
        cols={v:k for k,v in enumerate(next(rows))}
        suburb,number,legal=(cols[n] for n in ('Property locality','Property house number','Property legal description'))
        areas={s for s,_ in by_street}
        for r in rows:
            sub=r[suburb].strip().upper()
            if sub not in areas:continue
            num=r[number].strip().upper()
            lot=lot_key(r[legal])
            candidates=by_street.get((sub,num),set()) | by_lot.get(lot,set())
            if not candidates:continue
            def field(n):return r[cols[n]].strip()
            unit=field('Property unit number').upper()
            street=address_key(field('Property street name'))
            day=field('Settlement date')
            try:
                settled=datetime.date.fromisoformat(day)
                amount=int(field('Purchase price'))
            except ValueError:continue
            if settled>datetime.date.today() or field('% Interest of sale') not in ('','100','100.0','100.00'):continue
            if not (0<amount and field('Dealing number') and lot and field('Nature of property')=='R'
                    and field('Parcels in sale')=='1' and all(field(n).lower()=='false' for n in
                    ('Part interest flag','Date error flag','Non-market price flag'))):continue
            for key in candidates:
                spec=targets[key]
                if spec['lot'] and spec['lot']!=lot:continue
                address_match=any(sub==s and num==n and (not pc or field('Property post code')==pc) and unit==u and street==st
                                  for s,n,u,st,pc in spec['addresses'])
                if spec['lot']:
                    if not any(s==sub and (not pc or pc==field('Property post code')) for s,_,_,_,pc in spec['addresses']):continue
                    basis='matched subject lot and plan'
                elif address_match and (unit or '/SP' not in lot):
                    basis='exact street address and unit where applicable'
                else:continue
                event=dict(date=day,amount=amount,kind='Recorded settlement',source=ARCHIVE,contract=field('Contract date'),
                           lot=lot,property_id=field('Property ID'),dealing=field('Dealing number'),basis=basis)
                sales[key][(day,event['dealing'],lot,amount)]=event
    out={}
    for key in targets:
        matches=list(sales[key].values())
        ambiguous=len({(r['lot'],r['property_id']) for r in matches})>1 and not targets[key]['lot']
        out[key]=dict(sales=[] if ambiguous else matches,status='Conflicting property identities in archive' if ambiguous
                      else 'Matched in local mirror' if matches else 'No exact qualifying transaction in local mirror')
    return out


def lookup(index,keys,db):
    path=index.root/ARCHIVE
    targets=prepare(index,keys)
    try:
        with zipfile.ZipFile(path) as archive:
            members=[f for f in archive.infolist() if f.filename.lower().endswith('.csv')]
            if len(members)!=1:raise ValueError('Unexpected archive layout')
            m=members[0]
            version=f'v2:{m.filename}:{m.CRC}:{m.file_size}'
            db.execute('CREATE TABLE IF NOT EXISTS subject_sale_cache(signature TEXT PRIMARY KEY,result TEXT NOT NULL)')
            result={}; pending={}; signatures={}
            for key,spec in targets.items():
                sig=hashlib.sha256((version+json.dumps(spec,sort_keys=True)).encode()).hexdigest()
                signatures[key]=sig
                cached=db.execute('SELECT result FROM subject_sale_cache WHERE signature=?',(sig,)).fetchone()
                if cached:result[key]=json.loads(cached[0])
                else:pending[key]=spec
            if pending:
                new=scan(archive,pending)
                with db:
                    db.executemany('INSERT OR REPLACE INTO subject_sale_cache VALUES (?,?)',
                                   ((signatures[k],json.dumps(v)) for k,v in new.items()))
                result.update(new)
            return result
    except (OSError,zipfile.BadZipFile,ValueError,KeyError,csv.Error) as exc:
        return {k:dict(sales=[],status='Archive unavailable: '+type(exc).__name__) for k in keys}
