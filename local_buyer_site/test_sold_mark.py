"""The sold mark saved by the search's sold step (monitor_tracked_home_sold) shows on /estimates and the under-offer panel."""
import sqlite3,tempfile,unittest
from pathlib import Path
from unittest import mock
import server as A,estimates as ES
class SoldMarkTests(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);d=Path(t.name)
  db=d/'h.sqlite';c=sqlite3.connect(db)
  c.execute('CREATE TABLE monitor_tracked_home_sold(dwelling_key TEXT NOT NULL, listing_id TEXT, address TEXT NOT NULL, status TEXT NOT NULL, sold_price INT, price_text TEXT, sold_date TEXT NOT NULL, source_url TEXT, match_basis TEXT, last_seen_for_sale TEXT, last_state TEXT, last_guide_low INT, last_guide_high INT, evidence_id TEXT, recorded_at TEXT NOT NULL, PRIMARY KEY(dwelling_key, sold_date))')
  c.execute("insert into monitor_tracked_home_sold values('1 test st testville','1','1 Test Street, Testville','SOLD',812000,'$812,000','2026-12-10','https://www.realestate.com.au/sold/property-house-nsw-testville-1','full address','x','Under offer',800000,850000,'e','r')")
  c.execute("insert into monitor_tracked_home_sold values('2 test st testville','2','2 Test Street, Testville','SOLD_PRICE_WITHHELD',NULL,'Price Withheld','2026-12-11','https://www.realestate.com.au/sold/property-house-nsw-testville-2','full address','x','Not seen since',800000,850000,'e2','r')")
  c.commit();c.close()
  m=mock.patch.object(A,'DB',db);m.start();self.addCleanup(m.stop);ES.SOLDCACHE.clear()
  m2=mock.patch.object(ES,'sale_after',lambda *a:None);m2.start();self.addCleanup(m2.stop)
 def test_price_and_withheld(self):
  self.assertEqual(ES.result(A,'1 test st testville','1 Test Street, Testville','2026-12-01'),(812000,'REA sold listing, sold 10 Dec 2026'))
  p,src=ES.result(A,'2 test st testville','2 Test Street, Testville','2026-12-01');self.assertIsNone(p);self.assertIn('price withheld',src)
 def test_no_mark_without_a_matched_sold_listing(self):
  self.assertIsNone(ES.rea_sold(A,'3 test st testville'))
  with mock.patch('evidence.latest',lambda *a:None):self.assertEqual(ES.result(A,'3 test st testville','3 Test Street, Testville','2026-12-01'),(None,'No sale price found yet'))
 def test_missing_table_is_quiet(self):
  with mock.patch.object(A,'DB',Path('/nonexistent/x.sqlite')):ES.SOLDCACHE.clear();self.assertEqual(ES.sold_map(A),{})
if __name__=='__main__':unittest.main()
