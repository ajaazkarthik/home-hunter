"""Sold homes: Sold filter on Ranked homes, the sold home page, and Our numbers vs sold."""
import os, shutil, sys, tempfile, unittest
from pathlib import Path
from urllib.parse import parse_qs
HERE=Path(__file__).resolve().parent
DEAN='2 / 16 raupach st dean park'
class SoldView(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory();db=Path(cls.temp.name)/'fb.sqlite'
  src=HERE.parent/'preview_site_data'/'preview_feedback.sqlite'
  if not src.exists():src=HERE/'data'/'buyer_website_feedback.sqlite'
  shutil.copy(src,db);os.environ['BUYER_FEEDBACK_DB']=str(db)
  sys.path.insert(0,str(HERE));sys.argv=[sys.argv[0]]
  import server, soldhomes, estimates
  cls.S,cls.SH,cls.ES=server,soldhomes,estimates
  cls.sold=soldhomes.records(server)
 @classmethod
 def tearDownClass(cls):cls.temp.cleanup()
 def test_records(self):
  self.assertTrue(self.sold)
  for r in self.sold:
   self.assertEqual(r['g'],'Sold');self.assertTrue(r['_sold']['sold_date'])
  keys=[r['_key'] for r in self.sold];self.assertEqual(len(keys),len(set(keys)))
 def test_sold_filter(self):
  h=self.S.landing(parse_qs('group=sold'))
  self.assertIn('Sold homes',h);self.assertEqual(h.count('shcard'),min(24,len(self.sold)))
  self.assertIn('/buyers?group=sold',self.S.landing(parse_qs('group=ranked')))
  self.assertNotIn('shcard',self.S.landing(parse_qs('group=ranked')))
 def test_every_sold_page_renders(self):
  for r in self.sold:
   h=self.S.detail(r['_key'],'tok');self.assertIn('id="soldnow"',h,r['a']);self.assertNotIn('feedbackform',h)
 def test_dean_park(self):
  r=self.SH.find(self.S,DEAN)
  if not r:self.skipTest('Dean Park not in the sold list')
  self.assertIn('Raupach',r['a']);self.assertEqual(r['_sold']['sold_price'],688000)
  h=self.S.detail(DEAN,'tok')
  for word in ('Sold for $688,000','Fair value','First offer','Aim to pay','Walk-away price','$635,000','$655,000','Not found for fair value'):self.assertIn(word,h)
  self.assertIn('Raupach',self.S.landing(parse_qs('q=Dean+Park')))
 def test_numbers_vs_sold(self):
  e=self.ES.page(self.S)
  self.assertIn('id="soldvs"',e);self.assertIn('<th>First offer</th>',e);self.assertIn('<th>Walk-away</th>',e)
if __name__=='__main__':unittest.main()
