import sys,unittest,json,datetime as dt,tempfile,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if not (ROOT/'property_policy.py').exists():ROOT=Path.home()/'Projects/NSW_First_Home_Hunter'
sys.path[1:1]=[str(ROOT)]
import accuracy as AC
class A:
 @staticmethod
 def propurl(k):return '/property?key='+k
def row(err,kind='House',conf='Medium',price=800000,ask=True,date='2026-12-01',**k):
 est=None if err is None else round(price*(1+err/100))
 r=dict(k='k'+str(err),address='1 Test St, Blacktown',kind=kind,date=date,price=price,ask_lo=price if ask else None,ask_hi=price if ask else None,ask_src=None,ask_err=0.0 if ask else None,
  est=est,ev={},own_date=None,low=est and est*.85,high=est and est*1.15,conf=conf if est else None,why=None if est else 'not enough earlier sales nearby',err=err,
  inside=None if err is None else abs(err)<=15,first=None,aim=None,walk=None,aim_err=None,saved_on=None,saved_fair=None,saved_aim=None,saved_ai=None,saved_err=None)
 r.update(k);return r
class X(unittest.TestCase):
 def test_stats(s):
  z=AC.stats([10,-4,2,-20,3])
  s.assertEqual((z['n'],z['median_abs'],z['within5'],z['within10'],z['bias'],z['too_high'],z['too_low']),(5,4,60,80,2,3,2))
  s.assertIsNone(AC.stats([]))
 def test_summary_groups_and_missing(s):
  rows=[row(5),row(-8,kind='Townhouse or villa',conf='Low'),row(20,ask=False),row(None)]
  m=AC.summary(rows)
  s.assertEqual((m['sales'],m['valued'],m['listed']['n'],m['inside']),(4,3,2,2))
  s.assertEqual(m['by_kind']['Townhouse or villa']['n'],1);s.assertEqual(m['no_value'],{'not enough earlier sales nearby':1})
 def test_offer_counts(s):
  rows=[row(0,first=760000,aim=780000,walk=800000,aim_err=-2.5),row(0,price=900000,first=840000,aim=860000,walk=None,aim_err=-4.4)]
  o=AC.summary(rows)['offer'];s.assertEqual((o['n'],o['sold_below_aim'],o['sold_below_walk'],o['with_walk']),(2,0,1,1))
 def test_section_from_cache(s):
  rows=[row(5),row(-12,date='2026-11-20')];z=dict(made='2026-12-16T17:00:00',rows=rows,summary=AC.summary(rows))
  old=AC.CACHE;f=Path(tempfile.mkdtemp())/'accuracy.json';f.write_text(json.dumps(z));AC.CACHE=f
  try:h=AC.section(A,{'k5'})
  finally:AC.CACHE=old
  s.assertIn('How close our numbers came',h);s.assertIn('href="/property?key=k5"',h);s.assertIn('+5%',h);s.assertIn('-12%',h);s.assertIn('above the sale price for 1 homes and below it for 1',h)
 def test_no_cache(s):
  old=AC.CACHE;AC.CACHE=Path(tempfile.mkdtemp())/'none.json'
  try:s.assertIn('has not run yet',AC.section(A))
  finally:AC.CACHE=old
 def test_real_sales_use_no_later_data(s):
  # On the real data: every rebuilt value is for a sale with a date, and the cache never holds a saved row from on or after the sale day.
  z=AC.load()
  if not z:s.skipTest('no accuracy.json yet')
  for r in z['rows']:
   if r['saved_on']:s.assertLess(r['saved_on'],r['date'])
   if r['err'] is not None:s.assertAlmostEqual(r['err'],100*(r['est']/r['price']-1),delta=.1)
class History(unittest.TestCase):
 def test_listing_history_keeps_only_events_before_the_sale(s):
  import sqlite3;c=sqlite3.connect(':memory:');c.execute('create table monitor_home_frozen_history(dwelling_key TEXT,listing_ids TEXT,payload TEXT)')
  h=[dict(date='2026-09-03',event='Listed',price=1049000),dict(date='2026-11-15',event='Relisted',price=950000),dict(date='2026-12-20',event='Drop',price=900000)]
  c.execute('insert into monitor_home_frozen_history values(?,?,?)',('a','[]',json.dumps(dict(price_history=h))))
  s.assertEqual(AC.listing_history(c,'a',dt.date(2026,12,15)),([('2026-09-03','listed'),('2026-11-15','relisted')],{'listed':1,'relisted':1},950000))
  s.assertEqual(AC.listing_history(c,'b',dt.date(2026,12,15)),([],{},None))
if __name__=='__main__':unittest.main(verbosity=2)
