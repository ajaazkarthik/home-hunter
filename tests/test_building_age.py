import unittest, tempfile, pathlib
from unittest.mock import patch
import building_age as a
import building_age_sources as s
A='4 Kilpatrick Street, Riverstone NSW 2765'
class AgeCache(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=pathlib.Path(self.tmp.name);self.db=a.connect(self.root/'cache.sqlite')
 def tearDown(self):
  self.db.close();self.tmp.cleanup()
 def add(self,src='oc',year=2024,level='confirmed',status='EVIDENCE',detail='fixture reviewed primary evidence',scope='current dwelling'):
  a.add(self.db,A,src,status,'fixture certificate',detail,year=year,level=level,scope=scope);self.db.commit()
 def test_confirmed_permanent_and_no_network(self):
  self.add()
  with patch('building_age_sources.certificate_window') as net,patch('building_age_sources.query') as query,patch('building_age_sources.urllib.request.urlopen') as images:
   self.assertEqual(a.assess(a.records(self.db,A),address=A)['status'],'CONFIRMED')
   self.assertFalse(s.certificate(self.db,'OC','Blacktown City Council',2024,[A],self.root)['network'])
   self.assertEqual(s.parcel_and_strata(self.db,A)['status'],'CACHED_CONFIRMED')
   self.assertEqual(s.imagery(self.db,A)['status'],'CACHED_CONFIRMED')
   net.assert_not_called();query.assert_not_called();images.assert_not_called()
 def test_reported_not_confirmed(self):
  self.add('onthehouse',2014,'reported',scope=None);r=a.assess(a.records(self.db,A),address=A)
  self.assertEqual(r['year'],2014);self.assertEqual(r['status'],'REPORTED');self.assertIn('oc',r['pending'])
 def test_conflicting_year_reopens(self):
  self.add();self.add('listing',2023,'reported',scope=None)
  r=a.assess(a.records(self.db,A),address=A);self.assertEqual(r['status'],'CONFLICT');self.assertIsNone(r['year']);self.assertTrue(r['pending'])
 def test_strata_not_confirmed(self):
  with self.assertRaises(ValueError):self.add('strata',2024)
 def test_exact_unit_and_postcode(self):
  self.add();self.assertFalse(a.records(self.db,'1/4 Kilpatrick Street, Riverstone NSW 2765'));self.assertFalse(a.records(self.db,'4 Kilpatrick Street, Riverstone NSW 2766'))
 def test_repeat_import_dedup(self):
  self.add();self.add();self.assertEqual(len(a.records(self.db,A)),1)
 def test_window_cached_across_properties(self):
  d={'PageNumber':1,'TotalPages':1,'TotalCount':1,'Application':[{'PlanningPortalApplicationNumber':'fixture','LodgementDate':'2024-01-02','Council':{'CouncilName':'Blacktown City Council'},'Location':[{'FullAddress':'4 KILPATRICK STREET RIVERSTONE 2765','Postcode':'2765'}]}]}
  with patch('building_age_sources.fetch',return_value=d) as fetch:
   r=s.certificate(self.db,'OC','Blacktown City Council',2024,[A],self.root)
   r2=s.certificate(self.db,'OC','Blacktown City Council',2024,['5 Kilpatrick Street, Riverstone NSW 2765'],self.root)
   self.assertTrue(r['network']);self.assertFalse(r2['network']);self.assertEqual(fetch.call_count,1)
   self.assertEqual(r['matches'][A],1);self.assertEqual(a.assess(a.records(self.db,A),address=A)['status'],'UNKNOWN')
 def test_scoped_negative_not_complete(self):
  a.add(self.db,A,'oc','NO_MATCH','official dataset',{'year':2024,'complete':True});self.db.commit()
  r=a.assess(a.records(self.db,A),address=A);self.assertIn('oc',r['pending']);self.assertEqual(next(x for x in r['checklist'] if x['source']=='oc')['status'],'PARTIAL')
 def test_strata_proxy_preserves_exact_join_over_street_miss(self):
  a.add(self.db,A,'strata','EVIDENCE','government',{'plan':'SP12345','registered':'2002-01-01','match':'Exact cadastral plan join'})
  a.add(self.db,A,'strata','NO_MATCH','street lookup','different scheme street address')
  r=a.assess(a.records(self.db,A),address=A)
  self.assertEqual(r['age_coverage'],'STRATA_PROXY')
  self.assertEqual(r['strata_age_proxy']['year'],2002)
  self.assertIsNone(r['year'])
  self.assertEqual(next(x['status'] for x in r['checklist'] if x['source']=='strata'),'EVIDENCE')
 def test_checklist_all_sources(self):
  r=a.assess([],address=A);self.assertEqual(set(r['pending']),set(a.SOURCES));self.assertFalse(r['complete'])
