"""Join local evidence to exact dwellings and perform bounded official-source checks."""
import csv
from collections import defaultdict
from datetime import datetime
import json
import re
from zoneinfo import ZoneInfo

from listing_facts import address_key, link_key
from listing_intake import listing_fields

TZ = ZoneInfo('Australia/Sydney')


def today():
    return datetime.now(TZ).date().isoformat()


def read(path):
    return json.loads(path.read_text())


class EvidenceIndex:
    def __init__(self,root):
        self.root = root
        self.facts = defaultdict(list)
        self.notes = defaultdict(list)
        self.links = defaultdict(set)
        self.aliases = {}
        self.data = root/'data'
        self.policy = read(self.data/'rea_master_owner_policy_current.json')['type_policies']
        self.overlay = read(self.data/'buyer_negotiation_overlay_current.json')
        curated = read(self.data/'reviewed_property_findings.json')
        for r in curated:
            key = address_key(r['address'])
            for alias in r.get('aliases',[]):
                self.aliases[address_key(alias)] = key
            for i in r.get('ids',[]):
                self.links['realestate.com.au/'+i].add(key)
        self.load_sources(curated)
        meta=self.data/'valuer_general/mirror_source_state.json'
        self.mirror_date=read(meta).get('last_modified','') if meta.exists() else ''
        from price_history import add_archive_sources
        self.historical_guides,self.historical_sales=add_archive_sources(self)

    def key(self,address):
        k = address_key(address)
        return self.aliases.get(k,k)

    def add(self,r,source,date):
        k = self.key(r['address'])
        row = {**r,'source':source,'date':str(date or '')[:10]}
        self.facts[k].append(row)
        if url := link_key(r.get('url')):
            self.links[url].add(k)

    def note(self,address,check,summary,source,date,severity='evidence',**details):
        self.notes[self.key(address)].append(dict(check=check,summary=summary,source=source,date=str(date or '')[:10],severity=severity,**details))

    def load_sources(self,curated):
        src = 'data/rea_master_screening_current.json'
        for r in read(self.root/src)['records']:
            day = r['source_capture_date']
            self.add(dict(address=r['address'],url=r['url'],type=r['card_dwelling_type'] or r['category'],
                          price=r['price']['raw'],layout=[r['listed_bedrooms'],r['listed_bathrooms'],r['listed_carspaces']],
                          year=r['published_year_built'],availability=r['listing_status']),src,day)
            for issue in r['screening_exclusions_or_holds']:
                if any(word in issue.lower() for word in ('title','detached','bathroom descriptions','tenancy','condition','renovation','hazard','bushfire','duplex','legal bathroom','price/auction terms')):
                    self.note(r['address'],'prior screening',issue,src,day,'review')
            c = r['commute_evidence']
            if c['am_minutes'] and c['pm_minutes']:
                self.add(dict(address=r['address'],commute=[c['am_minutes'],c['pm_minutes']]),src,c['date'])
        for file in (self.data/'watchlist.csv', self.root/'reports/buyer_summary.csv'):
            with file.open() as f:
                for r in csv.DictReader(f):
                    if not r.get('address'):
                        continue
                    if file.name=='watchlist.csv':
                        self.add(listing_fields(r),str(file.relative_to(self.root)),r.get('listing_source_date') or r.get('seen'))
                    else:
                        for field in ('year_built_age','last_sale','guide_change','crime','theft','crime_hotspots','school_catchment','parks','ownership_fees','title','tenancy','flood','bushfire','strata_scheme','building_orders_status','avm','nearby_amenities'):
                            val = r.get(field)
                            if val and not val.lower().startswith(('unknown','not applicable','not checked')):
                                self.note(r['address'],field,val,str(file.relative_to(self.root)),r.get('evidence_date'))
        src='data/rea_saved_search_alerts_latest.json'
        for r in read(self.root/src)['candidates']:
            self.add(listing_fields({**r,'type':r.get('reported_type')}),src,r.get('source_email_ts'))
        for f in sorted(self.data.glob('rea_saved_collection_snapshot_*.json')):
            d=read(f)
            for r in d['properties']:
                if 'displayed_price_text' in r:
                    fact=listing_fields(r)
                    if re.match(r'sold\b',str(fact.get('availability','')),re.I):
                        fact.pop('price',None)
                    self.add(fact,str(f.relative_to(self.root)),d['captured_at'])
        for name in ('west_ryde_rydalmere_targeted_20261125','dean_park_targeted_20261126','rea_saved_delta_background_20261126'):
            src='data/'+name+'.json'
            data=read(self.root/src)
            for r in data if isinstance(data,list) else data['rows']:
                l=r.get('listing') or {}
                a=r.get('address') or l.get('address')
                if not a:
                    continue
                day='2026-11-'+name[-2:]
                if l:
                    self.add(listing_fields({**l,'price':l.get('advertised_price')}),src,day)
                if r.get('am') and r.get('pm'):
                    self.add(dict(address=a,commute=[min(i['planned_minutes'] for i in r[k]) for k in ('am','pm')]),src,day)
                for field in ('schools','hotspots','flood','bushfire','targeted_note'):
                    if val:=r.get(field):
                        if field=='schools':
                            val=', '.join(x['school'] for x in val.get('primary',[])+val.get('secondary',[]))
                        elif field=='hotspots':
                            val=', '.join(k+': '+', '.join(v['mapped_density']) for k,v in val.items() if v.get('mapped_density')) or 'No intersections in tested contours'
                        elif isinstance(val,dict):
                            val=val.get('status','')
                        hold=field=='targeted_note' and ('HOLD' in str(r.get('targeted_decision')) or 'EXCLUDE FLOOD' in str(r.get('targeted_decision')))
                        self.note(a,field,val,src,day,'review' if hold else 'evidence')
        for r in curated:
            self.add({k:r[k] for k in ('address','type','year','commute','price') if k in r},r['source'],r['date'])
            for f in r['findings']:
                self.note(r['address'],source=r['source'],date=r['date'],**f)
        for name in ('cribbin_43_due_diligence_20261208','kingswood_157_bringelly_risk_review_20261130'):
            src='data/'+name+'.json'; d=read(self.root/src)
            for field in ('crime','school','planning','sale','comp_prices','lot'):
                if d.get(field):
                    self.note(d['address'],field,d[field],src,d['checked_on'])
        src='data/nsw_building_order_observations.json'
        for r in read(self.root/src)['rows']:
            self.note(r['address'],'orders',f"Search {r['query']} — {r['result']}. {r['note']}",r['source'],r['checked_on'],'review')
        for name,field,key in [('nsw_official_parcels_current','parcel','properties'),('hazard_rail_current','hazards','rows'),('candidate_enrichment_current','spatial','rows')]:
            src='data/'+name+'.json'
            data=read(self.root/src)
            for r in data[key]:
                if field=='parcel':
                    self.note(r['address'],field,r,src,r.get('queried_on'),'unavailable' if r.get('error') else 'evidence')
                elif field=='hazards':
                    for hazard in ('flood','bushfire'):
                        v=r.get(hazard) or {}
                        state=v.get('status','')
                        if v.get('checked_on') or state.startswith('MAPPED AT'):
                            self.note(r['address'],hazard,v,src,v.get('checked_on'),'hold' if state.startswith('MAPPED AT') else 'evidence')
                else:
                    for field_key,date_key,check in [('school_catchments','school_source_date','school_catchment'),('crime_hotspots','crime_source_date','crime_hotspots')]:
                        v=r.get(field_key)
                        if v:
                            self.note(r['address'],check,v,src,r.get(date_key))
        self.crime={x['suburb'].casefold():x for x in read(self.data/'crime_percapita_2026.json')['rows']}


_STATIONS=None
def _stations():
    global _STATIONS
    if _STATIONS is None:
        from hazard_rail import station_feed
        _STATIONS=station_feed()[0]
    return _STATIONS


def official_checks(address, fields=None, cached_point=None):
    """One exact-address lookup. No portal requests, no bulk property discovery."""
    from nsw_official_parcels import query_dwelling, ADDRESS
    from hazard_rail import hazard
    import commute_official as transit
    notes=[]
    def record(check,value,source,severity='evidence'):
        notes.append(dict(check=check,summary=value,source=source,date=today(),severity=severity))
    wanted=set(fields or ('parcel','flood','bushfire','station','commute'))
    if cached_point and 'parcel' not in wanted:
        p=cached_point
    else:
        try:
            p=query_dwelling(address)
        except (OSError,RuntimeError,ValueError) as exc:
            record('parcel','Official address lookup unavailable: '+type(exc).__name__,ADDRESS,'unavailable')
            return notes
        record('parcel',p,ADDRESS)
    if not p.get('lat') or not p.get('lon'):
        return notes
    for k,v in (hazard(p).items() if wanted & {'flood','bushfire'} else []):
        if k in wanted and k in ('flood','bushfire'):
            state=v.get('status','')
            record(k,v,v.get('source','NSW planning'), 'hold' if state.startswith('MAPPED AT') else 'unavailable' if 'UNKNOWN' in state else 'evidence')
    if 'station' in wanted:
        try:
            from hazard_rail import rail
            s=rail({'lat':p['lat'],'lon':p['lon']},_stations())
            record('station',s,'TfNSW GTFS stations; OSM walking route','evidence' if s.get('station') else 'unavailable')
        except Exception as exc:
            record('station','Station lookup unavailable: '+type(exc).__name__,'TfNSW GTFS stations','unavailable')
    if 'commute' not in wanted:return notes
    loc=(p['lat'],p['lon'])
    day=transit.next_weekday()
    key=transit.load_api_key()
    if not key:
        record('commute','TfNSW access unavailable',transit.API,'unavailable')
    else:
        try:
            times=[]
            for start,end,time in [(loc,transit.PARRAMATTA_BENCHMARK,'0730'),(transit.PARRAMATTA_BENCHMARK,loc,'1730')]:
                trips=transit.summaries(transit.call_api(transit.query_parameters(start,end,day,time),key))
                if not trips:raise ValueError('No journey')
                times.append(trips[0]['planned_minutes'])
            record('commute',dict(minutes=times,journey_date=day.isoformat(),scope='Planned public transport to central Parramatta, fastest returned each way'),transit.API)
        except (OSError,RuntimeError,ValueError) as exc:
            record('commute','Route lookup unavailable: '+type(exc).__name__,transit.API,'unavailable')
    return notes
