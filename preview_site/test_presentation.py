import unittest,sqlite3,json
from pathlib import Path
import presentation as p,visuals as v
class Presentation(unittest.TestCase):
 def test_dates(self):
  self.assertEqual(p.date_text('2026-12-15'), '15/12/2026')
  self.assertEqual(p.date_text('2026-02-30'),'2026-02-30')
  self.assertEqual(p.html_dates('<a href="/2026-12-15">2026-12-15</a><input value="2026-12-15">'),'<a href="/2026-12-15">15/12/2026</a><input value="2026-12-15">')
 def test_casula(self):
  root=Path(__file__).resolve().parent.parent
  with sqlite3.connect((root/'data/search_twice_weekly/listing_history.sqlite').as_uri()+'?mode=ro',uri=True) as c:
   raw=json.loads(c.execute("select history from monitor_home_decisions where dwelling_key='73 st andrews boulevard casula'").fetchone()[0])['events']
  a=p.buyer_events(raw)
  self.assertEqual(len(a),8);self.assertEqual(a[-1][:4],['2026-11-25','relisted',950000,950000])
  self.assertEqual(sum(e[1]=='drop' for e in a),4);self.assertEqual(sum(e[1]=='rise' for e in a),1)
  self.assertNotIn('12/12/2026',v.history(raw))
 def test_baselines(self):
  a=[['2026-01-01','listed',900000,900000,'archive'],['2026-02-01','first REA',900000,900000,'1'],['2026-03-01','withdrawn',None,None,'archive'],['2026-04-01','relisted',900000,900000,'archive']]
  self.assertEqual([x[1] for x in p.buyer_events(a)],['listed','withdrawn','relisted'])
  a=[['2026-01-01','first REA',900000,950000,'1'],['2026-02-01','drop',850000,900000,'1']]
  self.assertEqual(p.buyer_events(a)[0][1],'first observed guide')
  a=[['2026-01-01','listed',900000,900000,'archive'],['2026-02-01','first REA',900000,950000,'1']]
  self.assertEqual(p.buyer_events(a)[1][1],'guide range first observed')
 def test_raw(self):
  a=[['2026-01-01','observed',900000,900000,'a'],['2026-01-02','observed',900000,900000,'b'],['2026-01-03','observed',850000,850000,'a'],['2026-01-04','observed',850000,850000,'b']]
  self.assertEqual([x[1] for x in p.buyer_events(a)],['first observed guide','drop'])
if __name__=='__main__':unittest.main(verbosity=2)
