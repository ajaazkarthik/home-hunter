"""Shared helpers for the twice-weekly REA search (added 12 Dec 2026, Claude Duet).

Owner request (Karthik, 12 Dec 2026): search houses and townhouses within 90 minutes of
Parramatta, min 3 bed / 1 bath / 1 car, up to $1,000,000, every Monday and Thursday; store
every result; per home record guide, price history, suburb recent sales, crime vs NSW
average, schools, condition wording and a negotiation estimate; drop homes in suburbs whose
crime rate is above the NSW average.
"""
import datetime, json, pathlib, re, urllib.request
from zoneinfo import ZoneInfo

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA = ROOT / 'data' / 'search_twice_weekly'
SRC = DATA / 'sources'
REPORTS = ROOT / 'reports' / 'twice_weekly_search'
TZ = ZoneInfo('Australia/Sydney')
PARRAMATTA = (-33.8170, 151.0034)  # Parramatta station, the framework's commute anchor (config commute_to)
UA = 'NSWFirstHomeHunter/1.0 (personal noncommercial research)'
for p in (DATA, SRC, REPORTS):
    p.mkdir(parents=True, exist_ok=True)

SEARCH = {
    'max_commute_minutes': 90,
    'commute_mode': 'public transport, TfNSW Trip Planner, arrive Parramatta station by 08:30 on the next weekday',
    'min_beds': 3, 'min_baths': 1, 'min_cars': 1, 'max_price': 1_000_000,
    'types': ['house', 'townhouse'],
    # Owner, 12 Dec 2026: keep Parramatta, Blacktown and St Marys. Parramatta (31,018 per 100k, 3.91x NSW) is the
    # highest of the three, so the limit is 3.91x the NSW average; a suburb above that is excluded.
    'crime_limit_multiple_of_nsw': 3.91,
    # Owner, 12 Dec 2026: fewer, bigger searches. Tested 13 Dec: REA regions (24 Nov method) need about 84 pages and
    # REA has no usable region for the north, east and inner suburbs; 40 suburbs per search returns exactly the same
    # homes as 12 per search (201 of 201 for the first 40) in 73 pages instead of 89. Region mode stays available.
    'mode': 'suburbs',
    'batch_size': 40,
    'regions': ['Western Sydney', 'South Western Sydney', 'Parramatta Greater Region', 'The Hills',
                'Canterbury/Bankstown', 'Inner West', 'St George', 'Sutherland Shire', 'Eastern Suburbs'],
}

# Owner-editable acquisition scope; defaults preserve the existing search.
import sys
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from search_criteria import read as read_search_criteria
SEARCH.update(read_search_criteria())

def now():
    return datetime.datetime.now(TZ)

def stamp():
    return now().isoformat(timespec='seconds')

def norm(s):
    """Normalise a suburb name: drop '(NSW)' style suffixes, case and spacing."""
    s = re.sub(r'\s*\([^)]*\)', '', str(s or ''))
    return re.sub(r'\s+', ' ', s).strip().casefold()

def get(url, limit=200_000_000, timeout=60, headers=None):
    h = {'User-Agent': UA, 'Accept': '*/*'}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(limit)

def save(path, obj):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(obj, indent=1, default=str) + '\n')
    tmp.replace(path)

def load(path, default=None):
    path = pathlib.Path(path)
    return json.loads(path.read_text()) if path.exists() else default

def money(n):
    return '' if n is None else f'${n:,.0f}'
