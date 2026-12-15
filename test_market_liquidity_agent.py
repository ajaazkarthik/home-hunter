import unittest,sqlite3,datetime as dt,tempfile,json
from pathlib import Path
from unittest.mock import patch
import market_liquidity_agent as m
class Liquidity(unittest.TestCase):
 def row(self,**changes):
  x=dict(address='1 Example Street, Blacktown',kind='house',sold_date='2026-12-01',price=900000,listing_id='123456789',source='https://example.com/sold-123456789',observed_on='2026-12-02',guide_low=850000,guide_high=950000,guide_date='2026-11-25',guide_qualified=True)
  x.update(changes);return x
 def test_distinct_types(self):
  self.assertEqual(m.kind('Townhouse'),'townhouse');self.assertIsNone(m.kind('Unit'));self.assertIsNone(m.kind('Duplex/semi-detached'))
 def test_source_dedup_and_conflict(self):
  q=m.reconcile([self.row(),self.row(source='https://example.org/sold-123456789')]);self.assertEqual(len(q),1);self.assertEqual(q[0]['source_count'],2)
  q=m.reconcile([self.row(),self.row(price=910000)]);self.assertIsNone(q[0]['price']);self.assertTrue(q[0]['price_conflict']);self.assertIsNone(q[0]['pct_vs_upper'])
 def test_same_id_conflicting_date_not_counted(self):
  self.assertEqual(m.reconcile([self.row(),self.row(sold_date='2026-12-02')]),[])
 def test_post_sale_guide_not_usable(self):
  self.assertIsNone(m.reconcile([self.row(guide_date='2026-12-01')])[0]['pct_vs_upper'])
 def test_elapsed_not_true_dom(self):
  self.assertEqual(m.observed_duration('2026-11-24','2026-12-01'),7)
  self.assertIsNone(m.observed_duration('2026-12-02','2026-12-01'))
  self.assertIsNone(m.reconcile([self.row()])[0]['reported_dom_days'])
 def test_invalid_benchmark(self):
  r=dict(kind='townhouse',suburb='blacktown',period_end='2026-07-31',observed_on='2026-12-15',dom_stat='median',dom_days=31,sold_count=466,period_months=12,source='https://example.org/')
  self.assertTrue(m.benchmark_valid(r));self.assertFalse(m.benchmark_valid({**r,'kind':'unit'}));self.assertFalse(m.benchmark_valid({**r,'dom_days':None}))
 def test_import_explicit_dom_only(self):
  c=sqlite3.connect(':memory:');c.executescript(m.SCHEMA)
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'sales.json';p.write_text(json.dumps([self.row(reported_dom_days=10)]))
   with self.assertRaises(ValueError):m.import_sales(c,p)
   p.write_text(json.dumps([self.row(reported_dom_days=10,dom_evidence='Publisher explicitly reports 10 days on market')]))
   m.import_sales(c,p);m.import_sales(c,p)
   self.assertEqual(c.execute('select count(*) from monitor_liquidity_sale_evidence').fetchone()[0],1)
   q=m.reconcile([json.loads(v) for v, in c.execute('select payload from monitor_liquidity_sale_evidence')]);self.assertEqual(q[0]['reported_dom_days'],10)
 def test_registry_outside_cache_not_zero(self):
  c=sqlite3.connect(':memory:')
  c.execute('create table sales(suburb,unit,house,street_base,street_type,legal,contract,settlement,price,purpose,strata)')
  q=m.registry_counts(c,'blacktown',dt.date(2026,12,15),dt.date(2026,10,22))
  self.assertIsNone(q['non_strata_residence']['30']['observed_count']);self.assertEqual(q['non_strata_residence']['30']['status'],'OUTSIDE_CACHE')
  self.assertEqual(q['strata_residence']['90']['status'],'PARTIAL_REGISTRATION_LAG')
if __name__=='__main__':unittest.main()
