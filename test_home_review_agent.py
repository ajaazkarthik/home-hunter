"""Regression tests. Only use the current central review and frozen movement records."""
import unittest
from copy import deepcopy
from unittest.mock import patch
import home_review_agent as h
import home_evidence as ev
class Review(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.j=h.extract()
  cls.rows=h.process(cls.j,h.read(h.ROOT/'home_review_baseline.json'))
  cls.policy=cls.j['policy']
  cls.byid={i:r for r in cls.rows for i in r['ids']}
  cls.pool=[x for x in cls.rows if x['group'] in ('House','Townhouse')]
 def test_identity(self):
  self.assertEqual(len(self.rows)+len(self.j['skip'])+self.j['counts']['duplicate'],sum(self.j['gate'].values()))
  self.assertEqual(len(self.rows),len(set(x['k'] for x in self.rows)))
 def test_limits(self):
  for x in self.pool:
   self.assertTrue(0<x['lo']<=x['hi']<=1000000)
   self.assertTrue(0<x['trip']<=(60 if x['ty']=='townhouse' else 90))
   self.assertTrue(all(i>=v for i,v in zip(x['b'],(3,1,1))))
   self.assertTrue(x['year'] is None or (x['year']>=1996 and x['age'] in ('CONFIRMED','REPORTED')))
   self.assertFalse(x['works'] or x['status'] or x['inactive'] or x['hold'] or x['auction'])
   self.assertGreaterEqual(len(x['condition']),2)
 def fixture(self):
  if not self.pool:self.skipTest('No eligible fixture in this inventory')
  return deepcopy(self.pool[0])
 def test_townhouse_trend_no_proxy_masquerade(self):
  import townhouse_market_trends as th
  q=th.trend('blacktown')
  self.assertEqual(q['points'],0)
  self.assertEqual(set(q['periods']),{'3','6','12'})
  for n,p in q['periods'].items():
   self.assertEqual(p['basis'],'LABELLED_RETROSPECTIVE_COHORT')
   self.assertEqual(p['change_pct'],q['labelled_periods'][n]['change_pct'])
   self.assertEqual(set(q['proxy_periods'][n]) ,{'strata_150_600_proxy','strata_180_600_proxy','direction_robust_across_area_filters'})
 def test_neighbourhood_tenure_neutral(self):
  import home_value_cost_context as vc
  x=self.fixture();x['neighbourhood_tenure']={'status':'SA1_AREA_CONTEXT','combined_share_pct':50}
  s=h.calc(x,self.policy)['score']
  self.assertEqual(x['value_cost_context']['housing']['points'],0)
  x['neighbourhood_tenure']=None
  self.assertEqual(h.calc(x,self.policy)['score'],s)
 def test_tenure_coordinate_bound(self):
  import neighbourhood_tenure as nt,sqlite3,json
  with sqlite3.connect(nt.DB) as c:
   k,raw=c.execute("select dwelling_key,payload from monitor_neighbourhood_tenure where version=? limit 1",(nt.VERSION,)).fetchone()
   q=json.loads(raw)
   self.assertEqual(nt.attach(c,k,q['point']),q)
   self.assertIsNone(nt.attach(c,k,[0,0]))
 def test_government_planning_neutral(self):
  import government_dwelling_evidence as gov
  x=self.fixture();before=x['score']
  h.calc(x,self.policy)
  self.assertEqual(x['value_cost_context']['government_planning']['points'],0)
  self.assertEqual(x['score'],before)
  self.assertEqual(gov.for_address('0 nonexistent test road, example')['status'],'NOT_RESEARCHED')
 def test_unknown_crime_neutral(self):
  x=self.fixture();x.update(crime='UNKNOWN',near=None,high=[])
  self.assertEqual(h.calc(x,self.policy)['parts']['street'],0)
 def test_unknown_strata_fee_neutral(self):
  x=self.fixture();x['ty']='townhouse';x['fee']=[None,None,None]
  a=h.calc(x,self.policy)['parts']['checks'];x['fee'][0]=0
  self.assertEqual(h.calc(x,self.policy)['parts']['checks'],a)
 def test_unverified_cost_not_zero(self):
  from home_value_cost_context import costs
  q=costs(dict(fee=[None,None,None],strata=True))
  self.assertIsNone(q['annual']['strata']['amount'])
  self.assertIsNone(q['conditional_total_range_annual'])
 def test_verified_sales_catalog(self):
  from home_value_cost_context import catalog
  q=catalog()
  self.assertTrue(any(z['price_aud']==975000 for z in q[('plumpton','house',4)]))
  self.assertTrue(all(z.get('listing_url') and z.get('sale_source') for rows in q.values() for z in rows))
 def test_old_large_home(self):
  x=self.fixture();x.update(year=1960,sqm=1500,adland=1500,val=[20,3000000,2500000,3500000])
  self.assertEqual(h.calc(x,self.policy)['group'],'Older dwelling')
 def test_unknown_year(self):
  x=self.fixture();x.update(year=2000,age='REPORTED');h.calc(x,self.policy);group=x['group'];score=x['score']
  x.update(year=None,age='UNKNOWN');h.calc(x,self.policy)
  self.assertEqual(x['group'],group);self.assertEqual(x['score'],score)
  self.assertIn(x['group'],('House','Townhouse','Title or attached'))
 def test_build_age_inclusive(self):
  x=self.fixture();x['year']=1996
  self.assertIn(h.calc(x,self.policy)['group'],('House','Townhouse'))
 def test_rebuild(self):
  x=self.fixture();x['works']=['land value only']
  self.assertEqual(h.calc(x,self.policy)['group'],'Works or land')
 def test_land_neutral(self):
  x=self.fixture();points=x['score'];x.update(sqm=790,adland=790,val=[20,3000000,2500000,3500000])
  self.assertEqual(h.calc(x,self.policy)['score'],points)
 def test_academic(self):
  x=self.fixture();x['scores']=[dict(stage='primary',exact=True,status='AVAILABLE_REPORTED',score=105)]
  self.assertGreater(h.calc(x,self.policy)['parts']['schools'],0)
  x['scores'][0]['exact']=False
  self.assertEqual(h.calc(x,self.policy)['parts']['schools'],0)
 def test_optional_school_stages(self):
  def school(stage,score,exact=True):
   return dict(stage=stage,score=score,exact=exact,status='AVAILABLE_REPORTED')
  x=self.fixture();group=x['group']
  for scores,expected in [([],0),([school('primary',110)],5),([school('secondary',90)],-5),([school('primary',110),school('secondary',None)],5),([school('primary',110),school('secondary',90)],0),([school('primary',None),school('secondary',110)],5),([school('primary',110,False)],0),([school('primary',110),school('primary',None)],5)]:
   with self.subTest(scores=scores):
    x['scores']=scores
    h.calc(x,self.policy)
    self.assertEqual(x['group'],group)
    self.assertEqual(x['parts']['schools'],expected)
    self.assertFalse(any('school' in v.lower() for v in x['reasons']))
  x['scores']=[school('primary',float('nan')),school('secondary',None)]
  self.assertEqual(h.stage_ratings(x),[None,None])
  self.assertEqual(h.school_coverage(x),'Primary: unavailable (neutral) · Secondary: unavailable (neutral)')
 def test_icsea_fallback(self):
  x=self.fixture();x['scores']=[dict(stage='primary',exact=True,status='UNAVAILABLE',score=None,icsea=1050,name='Test PS'),dict(stage='secondary',exact=True,status='UNAVAILABLE',score=None,icsea=950,name='Test HS')]
  h.calc(x,self.policy)
  self.assertEqual(x['parts']['schools'],0)
  self.assertEqual(x['school_fallback']['primary'][0]['value'],1050)
  self.assertEqual(x['school_fallback']['secondary'][0]['value'],950)
  self.assertIn('ICSEA 1050',h.school_coverage(x))
  x['scores'][0]['score']=101
  h.calc(x,self.policy)
  self.assertIsNone(x['school_fallback'])
  x['scores'][0]['score']=None;x['address_resolved']=False
  self.assertIsNone(h.icsea_fallback(x))
 def test_unresolved_address_gate(self):
  x=self.fixture();x['address_resolved']=False
  h.calc(x,self.policy)
  self.assertEqual(x['group'],'Verify first')
  self.assertIn('Exact dwelling address not verified',x['reasons'][0])
  self.assertTrue(all(r['address_resolved'] for r in self.pool))
 def test_overlay_neutral(self):
  import home_overlay_ranking as ov
  self.assertEqual(len(ov.CORE),21)
  self.assertEqual(len(set(ov.CORE+ov.OPTIONAL)),32)
  for status in ('NO_EXACT_LOCATION','SOURCE_ERROR','SOURCE_UNAVAILABLE','UNQUALIFIED','OUTDATED_SOURCE_REJECTED'):
   v=ov.assess({f:dict(status=status,matches=[dict(attributes={'OBJECTID':1})],nearest=[dict(distance_m=0)],departures_7_to_9=99,count_within_100m=99) for f in ov.CORE+ov.OPTIONAL})
   self.assertEqual(v['net'],0)
   self.assertEqual(v['core_usable'],0)
   self.assertTrue(all(z['points']==0 for z in v['fields'].values()))
  x=self.fixture();x['overlay_context']={};h.calc(x,self.policy);base=x['score'];group=x['group']
  x['overlay_context']={f:dict(status='SOURCE_ERROR') for f in ov.CORE+ov.OPTIONAL}
  h.calc(x,self.policy);self.assertEqual(x['score'],base);self.assertEqual(x['group'],group)
 def test_overlay_evidence(self):
  import home_overlay_ranking as ov
  v=ov.assess({'mapped_easement':dict(status='POINT_INTERSECTION',matches=[dict(attributes={'OBJECTID':1})]),'bus_service':dict(status='SCHEDULED_BOARDING_WITHIN_500M',departures_7_to_9=10),'floor_space_ratio':dict(status='POINT_INTERSECTION',matches=[dict(attributes={'FSR':0.2})]),'historical_fire':dict(status='POINT_INTERSECTION',matches=[dict(attributes={'fire_type':'Prescribed Burn'})]),'road_context':dict(status='MAPPED_ROAD_CONTEXT',address_street_matches=[dict(hierarchy='Arterial road')])})
  self.assertEqual(v['net'],-5)
  self.assertEqual(v['fields']['floor_space_ratio']['points'],0)
  self.assertEqual(v['fields']['historical_fire']['points'],0)
  self.assertEqual(v['fields']['mapped_easement']['points'],-3)
  self.assertEqual(v['fields']['bus_service']['points'],2)
  for x in self.rows:
   self.assertEqual(set(x['overlay_ranking']['fields']),set(ov.CORE+ov.OPTIONAL))
   self.assertEqual(x['parts']['overlays'],round(x['overlay_ranking']['net'],1))
 def test_32(self):
  self.assertEqual(len(self.j['audit']['fields']),32)
  self.assertTrue(all(len(x['layers'])==32 for x in self.rows if not x['inactive']))
 def test_once(self):
  with patch('home_evidence.call',side_effect=AssertionError('second MCP request')):
   self.assertEqual(h.extract()['audit']['calls'],[])
 def test_frozen_union(self):
  if self.j['rid']!=ev.SNAPSHOT:self.skipTest('new snapshot')
  z=self.byid['152745576']['history']
  self.assertEqual((z['initial'],z['current'],len(z['omitted'])),(1099000,2,1))
  self.assertEqual(self.byid['152340380']['full'],0)
  self.assertEqual(self.byid['152340380']['signal'],2)
  self.assertEqual(self.byid['152766484']['full'],2)
  self.assertEqual(self.byid['152355168']['history']['rises'],1)
  self.assertEqual(self.byid['152550884']['group'],'Older dwelling')
  self.assertEqual(self.byid['152099808']['group'],'Hold')
  self.assertEqual(h.stage_ratings(self.byid['152777680']),[101.1,92.8])
 def test_sources(self):
  for source in ('twice_weekly_search','seed:rea_house.json','rea:observed'):
   self.assertTrue(ev.rea_source(source))
  for source in ('domain','dropbee','external',None):
   self.assertFalse(ev.rea_source(source))
 def test_next_report(self):
  future=dict(self.j,rid='new-review')
  pages=h.section(future,[])
  self.assertEqual(len(pages),3)
  self.assertIn('School and transport coverage',pages[2])
  self.assertNotIn('CONFIRM POSSESSION BEFORE A VISIT',pages[0])
 def test_future_change(self):
  if self.j['rid']!=ev.SNAPSHOT:self.skipTest('new snapshot')
  x=deepcopy(self.byid['152745576']);q=x['local']['152745576']
  q['events'].append(dict(type='CUT',date='2026-12-17',after=[925000,975000]));x['lo']=925000
  self.assertEqual(ev.timeline(x)['current'],3)
 def test_unknown_not_flat(self):
  x=self.fixture();x['provider']=[];x['card']=[970000,850000];x['local']={}
  self.assertEqual(ev.timeline(x)['counts']['drop'],0)
  self.assertTrue(ev.timeline(x)['checks'])
if __name__=='__main__':unittest.main()
