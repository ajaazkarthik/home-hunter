import sys,unittest,datetime as dt
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if not (ROOT/'property_policy.py').exists():ROOT=Path.home()/'Projects/NSW_First_Home_Hunter'
sys.path[1:1]=[str(ROOT)]
import negotiate as N
T=dt.date(2026,12,15)
def home(ask=800000,ev=(('2026-12-01','listed',0,0,''),),cut=0,**k):return dict(dict(lo=ask,hi=ask,g='House',active=True,auction=False,_history=dict(events=list(ev),net_pct=cut)),**k)
def val(e,c='Good'):return dict(est=e,low=e*.88,high=e*1.12,conf=c)
class X(unittest.TestCase):
 def test_exact_figures(s):
  # $800k, value $850k: base 4 less 1.2 for a low asking price = 2.8% room. Opening is 3 points lower.
  p=N.plan(home(),val(850000),T);s.assertEqual((p['first'],p['target'],p['walk'],p['conf']),(750000,775000,800000,'Medium'))
  # $800k, no estimate: the plain 4% discount, and no walk-away price.
  p=N.plan(home(),None,T);s.assertEqual((p['first'],p['target'],p['walk'],p['conf']),(745000,770000,None,'Low'))
  # $800k, value $750k: 4 + 3.33 = 7.33% room, but never above value less 4%.
  p=N.plan(home(),val(750000),T);s.assertEqual((p['first'],p['target'],p['walk']),(700000,720000,720000))
 def test_order_and_size(s):
  for a in(500000,800000,949950,1000000):
   for e in(.8,.95,1,1.1,1.25):
    for c in('Good','Medium','Low'):
     for h in((),('flood',)):
      p=N.plan(home(a),val(a*e,c),T,None,frozenset(h));s.assertTrue(.65*a<p['first']<p['target']<=a,p)
      s.assertEqual(p['walk'] is None,c=='Low')
      if p['walk']:s.assertTrue(p['target']<=p['walk']<=min(a,1000000))
 def test_no_usable_estimate_means_no_walk_away(s):
  for z in(None,val(700000,'Low'),val(500000),val(1300000)):
   p=N.plan(home(),z,T);s.assertIsNone(p['walk']);s.assertEqual(p['conf'],'Low');s.assertIn('no walk-away price',N.sure_of(p));s.assertEqual(p['wide'],z is not None and z['conf']!='Low')
 def test_pressure_adds_room(s):
  a=N.plan(home(),val(850000),T);b=N.plan(home(ev=[('2026-08-01','listed',0,0,'')],cut=12),val(850000),T);s.assertLess(b['target'],a['target'])
 def test_relisting_restarts_days(s):
  s.assertEqual(N.days_listed(home(ev=[('2026-04-08','listed',0,0,''),('2026-12-05','relisted',0,0,'')]),T),(10,False));s.assertEqual(N.days_listed(home(ev=[('2026-12-05','first REA',0,0,'')]),T),(10,True))
 def test_real_warning_lowers_walk_away(s):
  p=N.plan(home(),val(850000),T,None,frozenset({'flood'}));s.assertEqual((p['hold'],p['conf'],p['walk']),(['flood'],'Low',750000))
 def test_warning_words_do_not_change_the_offer(s):
  a=N.plan(home(),val(850000),T);b=N.plan(home(warn='Property-specific hold: Availability recorded as Under offer. Not flood affected'),val(850000),T);s.assertEqual((a['walk'],a['hold']),(b['walk'],b['hold']))
 def test_no_offer(s):
  d=dt.date;f=N.blocked
  s.assertIsNone(f(home(),today=T))
  s.assertIn('under offer',f(home(g='Under offer'),today=T));s.assertIn('under offer',f(home(active=False),today=T))
  s.assertIn('limit',f(home(1000001),today=T));s.assertIn('limit',f(home(lo=980000,hi=1060000),today=T));s.assertIsNone(f(home(1000000),today=T))
  s.assertIn('auction',f(home(auction=True),today=T));s.assertIn('19 December',f(home(),today=T,coming=d(2026,12,19)));s.assertIn('auction',f(home(),today=T,coming=T))
 def test_offer_after_an_auction_fails(s):
  d=dt.date;no=dict(outcome='no_bids',auction_date='2026-12-12')
  s.assertIsNone(N.blocked(home(auction=True),(d(2026,12,12),d(2026,12,14)),None,T,d(2026,12,12)));s.assertIsNone(N.blocked(home(auction=True),None,no,T,d(2026,12,12)))
  s.assertIn('auction',N.blocked(home(),None,no,T,d(2026,12,19)));s.assertIn('sold',N.blocked(home(),None,dict(outcome='sold',auction_date='2026-12-12'),T))
  # A new auction date is not cancelled out by an earlier failed auction.
  s.assertIn('auction',N.blocked(home(auction=True),None,dict(outcome='postponed',auction_date='2026-12-12'),T))
 def test_no_price(s):s.assertIsNone(N.plan(home(None),val(8e5),T))
if __name__=='__main__':unittest.main()
