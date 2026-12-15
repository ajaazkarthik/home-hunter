"""Shared interpretation of advertised prices and NSW dwelling identity."""
import re
from decimal import Decimal
from urllib.parse import urlsplit, urlunsplit

# A whole price token is consumed once, including its decimal and suffix.
_AMOUNT = re.compile(r'(?<![\w.])(?P<dollar>\$\s*)?(?P<number>\d{1,3}(?:,\d{3})+|\d+)(?P<decimal>\.\d+)?\s*(?P<scale>[km])?(?![\w.,]\d|[\w])', re.I)
_OPEN = re.compile(r'\b(?:offers?\s+(?:above|over|from|in excess of)|from\s+\$?|starting\s+(?:from|at)|over\s+\$|by negotiation|contact (?:the )?agent|expressions? of interest|price on application|tender)\b|\+(?:\s|$)', re.I)


def price_parse(value):
    text = str(value or '').replace('â€“', '–')
    text=text.strip()
    if isinstance(value,(int,float)) or re.fullmatch(r'\d{5,7}',text) or re.match(r'^\d{1,3}(?:,\d{3}){1,2}(?=\s*(?:[-–—]|\bto\b|$))',text,re.I):
        text = '$'+text
    amounts = []
    for match in _AMOUNT.finditer(text):
        preceding = text[:match.start()].rstrip()
        if not (match['dollar'] or match['scale'] or re.search(r'[-–—]$|\bto$', preceding, re.I)):
            continue
        number = Decimal(match['number'].replace(',', '') + (match['decimal'] or ''))
        number *= {'k': 1000, 'm': 1000000}.get((match['scale'] or '').lower(), 1)
        if 25000 <= number <= 50000000:
            amounts.append(int(number))
    amounts = sorted(set(amounts))
    auction = bool(re.search(r'\bauction\b|\bbidding\b', text, re.I))
    opened = bool(_OPEN.search(text))
    status = 'PARSED_ADVERTISED_GUIDE_NOT_CONTRACT_PRICE'
    if not amounts:
        status = 'UNKNOWN_OR_UNPARSEABLE'
    elif opened:
        status = 'OPEN_ENDED_OR_AMBIGUOUS'
    elif auction:
        status = 'AUCTION_GUIDE_NON_BINDING'
    return dict(raw=value, amounts_aud=amounts, lower_aud=min(amounts, default=None),
                upper_aud=max(amounts, default=None), upper_limit_known_from_ad=bool(amounts and not (opened or auction)),
                auction_guide=auction, open_ended=opened, status=status,
                investment_only=bool(re.search(r'investment only|investors? only|leased until', text, re.I)))


def address_key(address):
    text = str(address or '').casefold().replace('–', '-').replace('—', '-')
    text = re.sub(r'\s+(?:nsw\s+)?\d{4}\s*$|\s+nsw\s*$', '', text)
    text = re.sub(r'^unit\s+(\w+)\s*[,/]\s*', r'\1/', text)
    text = re.sub(r'\s*([/-])\s*', r'\1', text)
    short = dict(street='st', road='rd', avenue='ave', drive='dr', court='ct', place='pl',
                 crescent='cres', grove='gr', circuit='cct', parade='pde', lane='ln')
    tokens = re.findall(r"[a-z0-9]+|[/\-]", text)
    return ' '.join(short.get(t, t) for t in tokens)


def link_key(url):
    url = str(url or '').strip()
    if not url.startswith(('https://', 'http://')):
        return ''
    try:
        parts = urlsplit(url)
        host = (parts.hostname or '').lower().removeprefix('www.')
    except ValueError:
        return ''
    if host in ('realestate.com.au', 'domain.com.au'):
        match = re.search(r'-(\d{7,12})/?$', parts.path)
        if match:
            return host + '/' + match[1]
    return urlunsplit(('https', host, parts.path.rstrip('/'), parts.query, ''))

def script_json(value):
    """JSON that is safe inside a <script> block. Listing text cannot close the tag or start a comment."""
    import json
    out = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
    for a, b in (('<', '\\u003c'), ('>', '\\u003e'), ('&', '\\u0026'), ('\u2028', '\\u2028'), ('\u2029', '\\u2029')):
        out = out.replace(a, b)
    return out
