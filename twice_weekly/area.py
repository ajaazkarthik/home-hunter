#!/usr/bin/env python3
"""Search area: NSW suburbs whose planned public-transport trip to Parramatta is <= 90 min.

Sources
- Suburb centre points: australian_postcodes.csv (Matthew Proctor, already cached by discover_suburbs.py).
- Population: ABS 2021 Census GCP DataPack, G01 by Suburbs and Localities (SAL), NSW.
- Travel time: TfNSW Trip Planner API with the owner's own key (~/.config/nsw-first-home-hunter),
  arrive Parramatta station by 08:30 on the next weekday; shortest proposed journey, including the
  first walk from the suburb centre. Planned timetable, not live traffic, and from the suburb centre,
  not each house (each home's own address is geocoded later for schools only).
Cached for 30 days because timetables change slowly. Usage: area.py [--refresh]
"""
import argparse, csv, datetime, io, json, math, sys, time, urllib.parse, urllib.request, zipfile
import xml.etree.ElementTree as ET
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, SRC, ROOT, PARRAMATTA, SEARCH, TZ, norm, save, load, stamp, now
import commute_official
from search_criteria import discovery_radius, MIN_POPULATION
from functools import lru_cache

OUT = DATA / 'search_area.json'
ABS_ZIP = SRC / 'abs_2021_gcp_sal_nsw.zip'
ABS_URL = 'https://www.abs.gov.au/census/find-census-data/datapacks/download/2021_GCP_SAL_for_NSW_short-header.zip'
POSTCODES = ROOT / 'data' / 'discovery_sources' / 'australian_postcodes.csv'
TRIP = 'https://api.transport.nsw.gov.au/v1/tp/trip'
RADIUS_KM = 80

def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))

def xlsx_rows(zf, member, sheet_no):
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
    inner = zipfile.ZipFile(io.BytesIO(zf.read(member)))
    shared = [''.join(t.text or '' for t in si.iter('{%s}t' % ns['m']))
              for si in ET.fromstring(inner.read('xl/sharedStrings.xml')).findall('m:si', ns)]
    sheet = ET.fromstring(inner.read(f'xl/worksheets/sheet{sheet_no}.xml'))
    for row in sheet.iter('{%s}row' % ns['m']):
        vals = []
        for c in row.findall('m:c', ns):
            v = c.find('m:v', ns)
            val = v.text if v is not None else ''
            if c.get('t') == 's' and val != '':
                val = shared[int(val)]
            vals.append(val)
        yield vals

@lru_cache(maxsize=1)
def population():
    """{normalised suburb name: (SAL code, official name, persons 2021)} for NSW."""
    if not ABS_ZIP.exists():
        ABS_ZIP.write_bytes(urllib.request.urlopen(urllib.request.Request(ABS_URL, headers={'User-Agent': 'Mozilla/5.0'}), timeout=120).read())
    zf = zipfile.ZipFile(ABS_ZIP)
    names = {}
    for vals in xlsx_rows(zf, 'Metadata/2021Census_geog_desc_1st_2nd_3rd_release.xlsx', 6):
        if len(vals) >= 4 and vals[0] == 'SAL' and str(vals[1]).startswith('SAL1'):
            names[vals[1]] = vals[3]   # columns: ASGS_Structure, Census_Code_2021, AGSS_Code_2021, Census_Name_2021
    g01 = [n for n in zf.namelist() if n.endswith('2021Census_G01_NSW_SAL.csv')][0]
    out = {}
    for r in csv.DictReader(io.TextIOWrapper(zf.open(g01), encoding='utf-8-sig')):
        code = r['SAL_CODE_2021']
        if code in names:
            out[norm(names[code])] = (code, names[code], int(r['Tot_P_P']))
    if len(out) < 4000:
        raise RuntimeError(f'ABS SAL population looks incomplete ({len(out)} suburbs)')
    return out

def next_weekday():
    d = now().date() + datetime.timedelta(days=1)
    while d.weekday() > 4:
        d += datetime.timedelta(days=1)
    return d

def trip_minutes(lat, lon, day, key):
    q = {'outputFormat': 'rapidJSON', 'coordOutputFormat': 'EPSG:4326', 'depArrMacro': 'arr',
         'itdDate': day.strftime('%Y%m%d'), 'itdTime': '0830', 'type_origin': 'coord',
         'name_origin': f'{lon:.6f}:{lat:.6f}:EPSG:4326', 'type_destination': 'coord',
         'name_destination': f'{PARRAMATTA[1]:.6f}:{PARRAMATTA[0]:.6f}:EPSG:4326', 'TfNSWTR': 'true'}
    req = urllib.request.Request(TRIP + '?' + urllib.parse.urlencode(q),
                                 headers={'Authorization': 'apikey ' + key, 'Accept': 'application/json',
                                          'User-Agent': 'NSWFirstHomeHunter/1.0 personal research'})
    with urllib.request.urlopen(req, timeout=30) as f:
        payload = json.load(f)
    best = None
    for s in commute_official.summaries(payload):
        arr = datetime.datetime.fromisoformat(s['planned_arrival'])
        if arr.astimezone(TZ).time() <= datetime.time(8, 31):  # must actually arrive by 08:30
            if best is None or s['planned_minutes'] < best['planned_minutes']:
                best = s
    return best

def trip_with_fallback(lat, lon, day, key):
    """Suburb centre first. Rural or new-estate centres can sit far from any stop, so when no journey arrives
    by 08:30 try four points about 1.5 km away and keep the shortest (labelled in the row)."""
    best = trip_minutes(lat, lon, day, key)
    if best:
        return best, 'suburb centre'
    tries = []
    for dlat, dlon in ((0.0135, 0), (-0.0135, 0), (0, 0.0163), (0, -0.0163)):
        time.sleep(0.25)
        b = trip_minutes(lat + dlat, lon + dlon, day, key)
        if b:
            tries.append(b)
    if tries:
        return min(tries, key=lambda b: b['planned_minutes']), 'point 1.5 km from suburb centre'
    return None, 'suburb centre and 4 nearby points'

@lru_cache(maxsize=8)
def candidates(radius):
    if not ABS_ZIP.exists() or not POSTCODES.exists():
        raise RuntimeError('Local candidate source missing; restore the cached source first.')
    pop=population();cands={}
    with POSTCODES.open(encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            if r['state']!='NSW' or not r['lat'] or r['type']!='Delivery Area':continue
            lat,lon=float(r['Lat_precise'] or r['lat']),float(r['Long_precise'] or r['long'])
            d=km((lat,lon),PARRAMATTA)
            if d>radius:continue
            n=norm(r['locality']);p=pop.get(n)
            if not p or p[2]<MIN_POPULATION:continue
            if n not in cands or d<cands[n]['distance_raw']:
                cands[n]=dict(suburb=p[1].split(' (')[0],postcode=r['postcode'],lat=lat,lon=lon,
                  sal_code=p[0],population_2021=p[2],straight_km=round(d,1),distance_raw=d)
    return sorted(cands.values(),key=lambda c:c['distance_raw'])
CACHE=DATA/'suburb_route_cache.json'
PENDING=DATA/'search_area_pending.json'
def identity(r):
    return f"{r['sal_code']}|{r['postcode']}|{r['lat']:.6f}|{r['lon']:.6f}"
def route_cache():
    old=load(OUT,{})
    doc=load(CACHE,{})
    # Destination and timetable query semantics are part of cache identity.
    anchor=list(PARRAMATTA)
    if doc.get('anchor_coords')!=anchor or doc.get('arrival')!='0830':
        doc=dict(anchor_coords=anchor,arrival='0830',rows={})
    for r in old.get('suburbs',[]):
        if r.get('status') not in ('OK','NO_JOURNEY_ARRIVING_BY_0830'):continue
        if old.get('anchor')!='Parramatta station':continue
        try:k=identity(r)
        except (KeyError,ValueError):continue
        doc['rows'].setdefault(k,dict(r,checked_at=r.get('checked_at',old['built_at']),journey_date=r.get('journey_date',old['journey_date'])))
    return doc
def fresh(row, at=None):
    try:return ( (at or now())-datetime.datetime.fromisoformat(row['checked_at'])).total_seconds()<30*86400
    except (ValueError,KeyError,TypeError):return False
def preview(minutes):
    radius=discovery_radius(minutes);rows=candidates(radius);cache=route_cache()['rows']
    result=[]
    for c in rows:
        r=cache.get(identity(c),{});valid=fresh(r)
        result.append(dict(c,pt_minutes=r.get('pt_minutes') if valid else None,status=r.get('status') if valid else 'PENDING_ROUTE',journey_date=r.get('journey_date') if valid else None))
    return dict(radius=radius,candidates=len(rows),qualified=sum(r['pt_minutes'] is not None and r['pt_minutes']<=minutes for r in result),
      measured=sum(r['pt_minutes'] is not None for r in result),no_journey=sum(r['status']=='NO_JOURNEY_ARRIVING_BY_0830' for r in result),
      pending=sum(r['status']=='PENDING_ROUTE' for r in result),rows=result)
def build(refresh=False,retry_missing=False):
    minutes=SEARCH['max_commute_minutes'];radius=discovery_radius(minutes)
    cands=candidates(radius);cache=route_cache();entries=cache['rows'];day=next_weekday()
    todo=[c for c in cands if refresh or not fresh(entries.get(identity(c),{})) or retry_missing and entries.get(identity(c),{}).get('status')!='OK']
    # Persist each result and resume on a later run. Never replace a complete area with partial results.
    completed=set()
    if todo:
        key=commute_official.load_api_key()
        if not key:raise RuntimeError('TfNSW key missing; cannot expand or refresh discovery area')
        save(CACHE,cache)
        errors=0;start=time.monotonic()
        for i,c in enumerate(todo):
            if time.monotonic()-start>35*60:break
            try:
                best,how=trip_with_fallback(c['lat'],c['lon'],day,key)
                entries[identity(c)]=dict(c,pt_minutes=best['planned_minutes'] if best else None,
                  pt_legs=best['number_of_legs'] if best else None,status='OK' if best else 'NO_JOURNEY_ARRIVING_BY_0830',
                  measured_from=how,checked_at=stamp(),journey_date=day.isoformat())
                completed.add(identity(c));errors=0;save(CACHE,cache)
            except Exception as ex:
                errors+=1
                print('AREA route unavailable',c['suburb'],type(ex).__name__,flush=True)
                if errors>=3:break
            time.sleep(.25)
            if i%25==0:print('AREA progress',i+1,len(todo),flush=True)
    pending=[c for c in cands if not fresh(entries.get(identity(c),{})) or ((refresh or retry_missing) and c in todo and identity(c) not in completed)]
    if pending:
        save(PENDING,dict(checked_at=stamp(),radius_km=radius,commute_minutes=minutes,candidates=len(cands),pending=len(pending),suburbs=[c['suburb'] for c in pending]))
        raise RuntimeError(f'Discovery incomplete: {len(pending)} routes pending. Cached work saved; previous completed area preserved. Next run resumes.')
    rows=[]
    for c in cands:
        r=dict(entries[identity(c)]);r['within_90']=r['pt_minutes'] is not None and r['pt_minutes']<=minutes
        rows.append(r)
    doc=dict(built_at=stamp(),journey_date=max(r['journey_date'] for r in rows),anchor='Parramatta station',
      anchor_coords=list(PARRAMATTA),method=SEARCH['commute_mode']+'; suburb representative point or labelled nearby fallback; mixed cached journey dates',
      population_source=ABS_URL,candidates=len(rows),within_90=sum(r['within_90'] for r in rows),
      configured_max_commute_minutes=minutes,radius_km=radius,minimum_population=MIN_POPULATION,
      coverage_status='COMPLETE_CANDIDATE_CHECK',suburbs=rows)
    save(CACHE,cache);save(OUT,doc)
    if PENDING.exists():PENDING.unlink()
    return doc

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--refresh', action='store_true')
    ap.add_argument('--retry-missing', action='store_true')
    a = ap.parse_args()
    d = build(a.refresh, a.retry_missing)
    print('AREA candidates', d['candidates'], 'within configured limit', d['within_90'], 'journey date', d['journey_date'])
