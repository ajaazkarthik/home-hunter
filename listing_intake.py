"""Read private listing submissions, with a disposition for each input."""
import datetime
import csv
import io
import json
import re
from pathlib import Path

from listing_facts import address_key

ADDRESS_LINE = re.compile(r'^\s*(?:unit\s+)?\d[\w /–—-]*\s+[^,\n]+,\s*[a-z][a-z .\x27–-]+(?:\s+\d{4})?\s*$', re.I)
TYPES = re.compile(r'^(?:house|townhouse|villa|duplex(?:/semi-detached)?|apartment|unit|semi-detached|residential land|acreage)$', re.I)


def pasted_card(text):
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    addresses = [i for i, line in enumerate(lines) if ADDRESS_LINE.fullmatch(line)]
    if len(addresses) != 1:
        return {'raw': text, 'intake_note': 'Provide one complete address and locality per card.'}
    pos = addresses[0]
    row = dict(address=lines[pos], full_card_text=text)
    for line in lines:
        if re.match(r'https?://', line):
            row['url'] = line
        if re.search(r'\$\s*[\d,.]+|^contact agent$|^auction$', line, re.I):
            row['price'] = line
        if TYPES.fullmatch(line.lstrip('• ').strip()):
            row['type'] = line.lstrip('• ').strip()
        if re.match(r'^(sold\b|under (?:offer|contract)\b|withdrawn\b|off market\b)',line,re.I):
            row['availability'] = line
    counts = []
    for line in lines[pos+1:]:
        if not re.fullmatch(r'\d{1,2}', line):
            break
        counts.append(int(line))
        if len(counts) == 3:
            break
    if counts:
        row['layout'] = counts
    return row


def text_rows(text):
    lines = [v.strip() for v in text.splitlines() if v.strip()]
    if not lines:
        return []
    if all(re.fullmatch(r'https?://[^\s,]+',v) for v in text.split()):
        return [dict(url=v) for v in text.split()]
    if re.search(r'^\s*Add notes\s*$', text, re.M):
        return [pasted_card(s) for s in re.split(r'^\s*Add notes\s*$',text,flags=re.M) if s.strip() and not s.lstrip().startswith("singleMarkerPin")]
    if all(ADDRESS_LINE.fullmatch(l) or l.startswith(('https://','http://')) for l in lines):
        return [dict(url=l) if l.startswith(('http://','https://')) else dict(address=l) for l in lines]
    chunks = [s for s in re.split(r'\n\s*\n(?=\s*(?:\d[^\n]+,|https?://))',text) if s.strip()]
    if len(chunks) > 1 and all(ADDRESS_LINE.fullmatch(s.strip().splitlines()[0]) for s in chunks):
        return [pasted_card(s) for s in chunks]
    indices = [i for i,l in enumerate(lines) if ADDRESS_LINE.fullmatch(l)]
    if len(indices) > 1 and indices[0] == 0:
        return [pasted_card('\n'.join(lines[a:b])) for a,b in zip(indices,indices[1:]+[len(lines)])]
    if not indices and all(re.match(r'^\d[\w /–—-]*\s+.+\s+[A-Za-z]',l) for l in lines):
        return [dict(address=l) for l in lines]
    if len(indices) == 1:
        return [pasted_card(text)]
    return [dict(raw=l, intake_note='Provide the listing address, including suburb, or its individual link.') for l in lines]


def read_input(path):
    path = Path(path)
    text = path.read_text(encoding='utf-8-sig')
    if path.suffix.lower() == '.csv':
        return list(csv.DictReader(io.StringIO(text)))
    if path.suffix.lower() != '.json':
        return text_rows(text)
    data = json.loads(text)
    date = ''
    if isinstance(data, dict):
        date = data.get('captured_at') or data.get('observed_on') or ''
        data = data.get('properties',data.get('listings',data.get('results',[data])))
    if not isinstance(data,list):
        raise ValueError('Expected a listing or list of listings')
    rows = []
    for item in data:
        if isinstance(item, str):
            rows.extend(text_rows(item) or [dict(raw=item)])
        elif isinstance(item,dict):
            rows.append({**item,'observed_on':item.get('observed_on') or date, '_input_file':path.name})
        else:
            rows.append(dict(raw=str(item)))
    return rows


def listing_fields(raw):
    text = raw.get('full_card_text') or ''
    parsed = pasted_card(text) if text else {}
    row = dict(parsed)
    if text or raw.get('description'):
        row['full_card_text']=text or str(raw['description'])
    for name, keys in dict(address=('address',), url=('url','listing_url','source_url','canonical_url','prior_reference_href'),
                           type=('type','property_type','dwelling_type','propertyType'),
                           price=('price','displayed_price_text','price_text','guide'),
                           availability=('availability','listing_status_text','status'), year=('year','year_built'),
                           observed_on=('observed_on','source_date','listing_source_date','seen'), layout=('layout',)).items():
        for k in keys:
            if raw.get(k) not in (None,''):
                row[name] = raw[k]
                break
    if 'price' not in row and raw.get('guide_low') and raw.get('guide_high'):
        row['price'] = f"${raw['guide_low']}–${raw['guide_high']}"
    if not row.get('layout'):
        row['layout'] = [raw.get('beds',raw.get('bedrooms')),raw.get('bathrooms',raw.get('baths')),raw.get('parking',raw.get('car_spaces'))]
    if isinstance(row['layout'],str):
        row['layout'] = row['layout'].split('/')
    if isinstance(row['layout'],(list,tuple)):
        row['layout'] = [int(n) if str(n).isdigit() else None for n in [*row['layout'],None,None,None][:3]]
    else:
        row['layout'] = [None]*3
    if isinstance(row.get('address'),str) and raw.get('suburb') and ',' not in row['address']:
        row['address'] += ', ' + str(raw['suburb'])
    status=str(row.get('availability',''))
    sold=bool(re.match(r'^sold\b',status,re.I))
    sold_value=raw.get('sold_price_aud',raw.get('sold_price'))
    if sold and sold_value is None:
        sold_value=row.get('price')
    if sold:
        row.pop('price',None)
    if sold or sold_value is not None or raw.get('sale_date'):
        from listing_facts import price_parse
        if re.fullmatch(r'\d{1,3}(?:,\d{3})+',str(sold_value)):
            sold_value='$'+sold_value
        parsed=price_parse(sold_value)
        reported=parsed['lower_aud'] if len(parsed['amounts_aud'])==1 and parsed['upper_limit_known_from_ad'] else None
        day=str(raw.get('sale_date') or '')
        if not day:
            m=re.search(r'\b(\d{1,2} [a-z]{3,9} \d{4})\b',status,re.I)
            if m:
                for fmt in ('%d %b %Y','%d %B %Y'):
                    try:
                        day=datetime.datetime.strptime(m[1],fmt).date().isoformat()
                        break
                    except ValueError:pass
        try:
            parts=day.split('-')
            check_day=(day+'-01-01' if len(parts)==1 else day+'-01' if len(parts)==2 else day)
            if datetime.date.fromisoformat(check_day)>datetime.date.today():
                day=''
        except ValueError:
            day=''
        row['sale_observation']=dict(amount=reported,date=day,kind='Reported sale',source=str(raw.get('sale_source') or row.get('url') or raw.get('_input_file') or 'Submitted listing'),detail='Sale reported; settlement unverified')
    return row
