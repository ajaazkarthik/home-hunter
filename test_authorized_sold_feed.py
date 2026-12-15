import unittest,sqlite3,tempfile,json
from pathlib import Path
from authorized_sold_feed import normalize,intake
class Feed(unittest.TestCase):
 def data(self):
  return dict(permission='AUTHORIZED_SOLD_DATA_FEED',authorization_reference='test fixture only',provider='Fixture',observed_on='2026-12-15',sales=[dict(status='SOLD',address='4 Dalray Street, Lalor Park',kind='house',source='https://example.com/sale',sold_date='2026-12-12',price=None)])
 def test_no_permission(self):
  with self.assertRaises(PermissionError):normalize(dict(self.data(),authorization_reference=''))
 def test_partial_and_duplicate(self):
  q=self.data();q['sales'].append(dict(q['sales'][0],sold_date=None))
  with tempfile.TemporaryDirectory() as d,sqlite3.connect(':memory:') as c:
   p=Path(d);(p/'fixture.json').write_text(json.dumps(q))
   z=intake(c,p);self.assertEqual((z['new_source_rows'],z['new_dated_rows'],z['undated_source_rows']),(2,1,1))
   self.assertEqual(intake(c,p)['new_dated_rows'],0)
   self.assertEqual(c.execute('select count(*) from monitor_liquidity_sale_evidence').fetchone()[0],1)
 def test_bad_date_or_listing(self):
  for updates in [dict(sold_date='2026-12-16'),dict(listing_id='123456789'),dict(status='UNDER_OFFER')]:
   q=self.data();q['sales'][0].update(updates)
   with self.assertRaises(ValueError):normalize(q)
if __name__=='__main__':unittest.main()
