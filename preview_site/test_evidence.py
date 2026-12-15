import sqlite3,tempfile,unittest,datetime as dt
from contextlib import closing
from pathlib import Path
import evidence as V
T=dt.date(2026,12,15);R={'_key':'k','a':'1 Test St'}
class A:
 def __init__(s,p):s.p=p
 def connect_feedback(s):
  c=sqlite3.connect(s.p);c.row_factory=sqlite3.Row;return c
class X(unittest.TestCase):
 def setUp(s):
  s.t=tempfile.TemporaryDirectory();s.A=A(Path(s.t.name)/'x.sqlite')
  with closing(s.A.connect_feedback()) as c,c:V.init(c)
 def tearDown(s):s.t.cleanup()
 def add(s,*a,**k):V.add_auction(s.A,R,*a,today=T,**k)
 def test_published_result_outranks_later_hearsay(s):
  s.add('2026-12-12','sold','published','https://x.test/a');s.add('2026-12-12','no_bids','other');s.assertEqual(V.latest(s.A,'k')['outcome'],'sold')
  s.add('2026-12-14','passed_in','agent');s.assertEqual(V.latest(s.A,'k')['outcome'],'passed_in');s.assertIsNone(V.latest(s.A,'none'))
 def test_bad_results_rejected(s):
  for a in(('x','sold','agent'),('2026-12-12','maybe','agent'),('2026-12-20','passed_in','agent'),('2026-12-12','sold','published'),('2026-12-12','sold','published','javascript:1')):
   with s.assertRaises(ValueError):s.add(*a)
  s.assertEqual(V.rows(s.A,'auction_results'),[])
 def test_findings_are_saved_and_escaped(s):
  V.add_finding(s.A,R,'Flood','hold','195','<b>x</b>','<script>');h=V.contract(s.A,R,'t');s.assertIn('&lt;b&gt;x',h);s.assertNotIn('<script>',h)
  for a in(('Moon','hold','1','x'),('Flood','bad','1','x'),('Flood','hold','','x'),('Flood','hold','1',' ')):
   with s.assertRaises(ValueError):V.add_finding(s.A,R,*a)
if __name__=='__main__':unittest.main()
