"""Bounded incremental screening of current shortlisted address points.
Prefer official geocodes. Open Land Fabric G-NAF is a separate, labelled fallback.
Do not replace authoritative title/cadastre evidence. Keep existing usable evidence on errors.
"""
import csv,datetime,json,pathlib,sys,time
from zoneinfo import ZoneInfo
from concurrent.futures import ThreadPoolExecutor
from hazard_rail import hazard,rail,station_feed
from commute_official import load_api_key,call_api,query_parameters,summaries,next_weekday,PARRAMATTA_BENCHMARK
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';TZ=ZoneInfo('Australia/Sydney')
def load(n):return json.loads((D/n).read_text())
def save(n,o):
 p=D/n;t=p.with_suffix('.tmp');t.write_text(json.dumps(o,indent=2)+'\n');t.replace(p)
def now():return datetime.datetime.now(TZ).isoformat(timespec='seconds')
def key(s):return ''.join(c for c in s.casefold() if c.isalnum())
def points():
 shortlist=[r for r in csv.DictReader((ROOT/'reports/buyer_summary.csv').open()) if 'shortlist' in r['tier'].lower()]
 official={key(x['address']):x for x in load('nsw_official_parcels_current.json')['properties']}
 fabric={key(x['address']):x for x in load('openlandfabric_evidence.json')['rows']}
 out=[]
 for row in shortlist:
  a=row['address'];o=official.get(key(a),{});f=fabric.get(key(a),{})
  if str(o.get('verification','')).startswith('ADDRESS_POINT_MATCHED') and isinstance(o.get('lat'),(int,float)) and isinstance(o.get('lon'),(int,float)):
   out.append({**o,'address':a,'coordinate_source':'NSW Spatial Services'})
  elif f.get('status') in ('EXACT_ADDRESS_POINT','BUILDING_POINT_ONLY') and isinstance(f.get('lat'),(int,float)) and isinstance(f.get('lon'),(int,float)):
   out.append(dict(address=a,lat=f['lat'],lon=f['lon'],verification='GNAF_BUILDING_POINT_ONLY' if f['status']=='BUILDING_POINT_ONLY' else 'GNAF_EXACT_ADDRESS_POINT',coordinate_source='Open Land Fabric G-NAF',source=f.get('source')))
 return out
def main():
 from free_spatial_sources import archive,school_matches,crime_matches,poi,SCHOOL,HOT
 ps=points();prior=load('candidate_enrichment_current.json') if (D/'candidate_enrichment_current.json').exists() else {'rows':[]}
 current={x['address']:x for x in prior.get('rows',[])}
 hr=load('hazard_rail_current.json');old_h={key(r['address']):r for r in hr['rows']}
 sp=load('free_spatial_evidence.json');old_s={key(r['address']):r for r in sp['rows']}
 tr=load('tfnsw_commute_evidence.json');old_t={key(r['address']):r for r in tr['results']}
 # Reuse still-current government archive data and successful same-point evidence; fetch missing fallback points.
 school,sm=archive('catchments',SCHOOL);hot,hm=archive('hotspots',HOT)
 sch=school_matches(school,ps);cr=crime_matches(hot,ps);stations,rs=station_feed();token=load_api_key()
 today=datetime.datetime.now(TZ).date()
 def fresh(s,days=7):
  try:return 0<=(today-datetime.date.fromisoformat(str(s)[:10])).days<=days
  except (ValueError,TypeError):return False
 def one(i,p):
  a=p['address'];prior=current.get(a,{});oldh=old_h.get(key(a),{});oldt=old_t.get(key(a),{});olds=old_s.get(key(a),{})
  if prior.get('lat')!=p['lat'] or prior.get('lon')!=p['lon']:prior={}
  o={'address':a,'lat':p['lat'],'lon':p['lon'],'coordinate_source':p['coordinate_source'],'address_scope':p['verification'],'school_catchments':sch[i],'crime_hotspots':cr[i],'school_source_date':sm.get('retrieved_at'),'crime_source_date':hm.get('retrieved_at')}
  existing=prior.get('hazard_rail') or (oldh if p['coordinate_source']=='NSW Spatial Services' and oldh.get('lat')==p['lat'] and oldh.get('lon')==p['lon'] else {})
  if existing.get('rail',{}).get('walk_minutes') is not None and fresh(existing.get('flood',{}).get('checked_on')) and fresh(existing.get('bushfire',{}).get('checked_on')):h=existing
  else:
   h=hazard(p);h['rail']=rail(h,stations);time.sleep(1.1)
  o['hazard_rail']=h
  pp=prior.get('poi') or (olds.get('poi',{}) if p['coordinate_source']=='NSW Spatial Services' else {})
  o['poi']=pp if pp.get('status')=='FETCHED' and fresh(pp.get('checked_on'),14) else poi(p)
  # Reuse the prior independently checked route only for the same official point; fresh missing point queries.
  tt=prior.get('transport') or (oldt if p['coordinate_source']=='NSW Spatial Services' and oldh.get('lat')==p['lat'] and oldh.get('lon')==p['lon'] else {})
  if tt.get('am') and tt.get('pm') and fresh(tt.get('checked_on') or tr.get('checked_on')):o['transport']=tt
  else:
   t={'address':a,'checked_on':now(),'journey_date':next_weekday().isoformat(),'am':[],'pm':[],'coordinate_source':p['coordinate_source']}
   if token:
    for name,orig,dest,tm in [('am',(p['lat'],p['lon']),PARRAMATTA_BENCHMARK,'0730'),('pm',PARRAMATTA_BENCHMARK,(p['lat'],p['lon']),'1730')]:
     try:t[name]=summaries(call_api(query_parameters(orig,dest,next_weekday(),tm),token))
     except Exception as e:t[name+'_error']=type(e).__name__
   else:t['error']='NO_KEY'
   o['transport']=t
  print('ENRICH',a,'source',p['coordinate_source'],'rail',h['rail'].get('walk_minutes'),'AMPM',[(z,min([v['planned_minutes'] for v in o['transport'].get(z,[])],default=None)) for z in ('am','pm')],flush=True)
  return o
 # two workers; bounded public lookups, existing sources mostly cached.
 with ThreadPoolExecutor(max_workers=2) as pool:
  for o in pool.map(lambda i:one(i,ps[i]),range(len(ps))):
   current[o['address']]=o
   save('candidate_enrichment_current.json',{'generated':now(),'sources':{'school':sm,'crime':hm,'rail':rs},'rows':list(current.values()),'limitations':'G-NAF fallback is a separate source, building points only for units; no legal title/clearance. Reuse actual source dates.'})
 print('ENRICH_COMPLETE',len(ps),flush=True)
if __name__=='__main__':main()
