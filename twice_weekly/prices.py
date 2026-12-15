"""Parse REA price text into (low, high) dollars. Returns (None, None) when no usable figure.

Examples: "$880,000" -> (880000, 880000); "Price Guide $900k - $970k" -> (900000, 970000);
"$1.05m" -> (1050000, 1050000); "Offers over $800,000" -> (800000, None means open top -> high=low);
"Auction" / "Contact agent" -> (None, None). Figures outside $150k-$5m are ignored (phone numbers,
land sizes, rents)."""
import re

TOKEN = re.compile(r'\$?\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k|m|mil|million)?\b', re.I)

def _val(num, unit, ref=None):
    v = float(num.replace(',', ''))
    u = (unit or '').lower()
    if u == 'k':
        v *= 1_000
    elif u.startswith('m'):
        v *= 1_000_000
    elif v < 10_000 and ref:          # "$880 - 920k" style shorthand: borrow the other side's scale
        v *= ref
    return v

import sys as _s, pathlib as _p
_s.path.insert(0, str(_p.Path(__file__).resolve().parent.parent))
from listing_facts import price_parse as _framework_parse

def parse(text):
    """Framework parser (listing_facts.price_parse) first; this module's shorthand reader ('$880 - 920k') as fallback."""
    r = _framework_parse(text)
    local = _parse_local(text)
    if local[0] and r['upper_aud'] == local[1] and (r['lower_aud'] or 9e9) > local[0]:
        return local          # shorthand range the framework parser reads as a single figure
    if r['lower_aud'] and r['lower_aud'] >= 150_000:
        return r['lower_aud'], r['upper_aud']
    return local

def _parse_local(text):
    if not text:
        return None, None
    t = text.replace('–', '-').replace('—', '-')
    vals = []
    found = list(TOKEN.finditer(t))
    units = [m.group(2) for m in found if m.group(2)]
    scale = 1_000 if units and units[-1].lower() == 'k' else (1_000_000 if units and units[-1].lower().startswith('m') else None)
    for m in found:
        if not m.group(2) and '$' not in t[max(0, m.start() - 2):m.end()] and ',' not in m.group(1):
            continue  # bare numbers without $ or thousands separator are not prices
        v = _val(m.group(1), m.group(2), scale)
        if 150_000 <= v <= 5_000_000:
            vals.append(int(round(v)))
    if not vals:
        return None, None
    return min(vals[:2]), max(vals[:2])
