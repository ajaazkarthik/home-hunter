import sys,unittest,datetime as dt,statistics as st
from pathlib import Path
sys.path.insert(0,str(Path.home()/'Projects/NSW_First_Home_Hunter'))
import negotiate as N
T=dt.date(2026,12,15)
def home(ask=800000,ev=(('2026-12-01','listed',0,0,''),),cut=0,warn=''):return dict(lo=ask,hi=ask,warn=warn,_history=dict(events=list(ev),net_pct=cut))
def val(e,c='Good'):return dict(est=e,low=e*.88,high=e*1.12,conf=c)
class X(unittest.TestCase):
 def ok(s,p):s.assertTrue(p['first']<p['target']<=p['walk']<=p['ask'])
 def test_order(s):
  for e in(600000,720000,800000,950000,1300000):
   for c in('Good','Low'):
    for w in('','flood planning'):s.ok(N.plan(home(warn=w),val(e,c),T))
  s.ok(N.plan(home(),None,T))
 def test_pressure_adds_room(s):
  a=N.plan(home(),val(850000),T);b=N.plan(home(ev=[('2026-08-01','listed',0,0,'')],cut=12),val(850000),T);s.assertLess(b['target'],a['target'])
 def test_rough_estimate_does_not_set_walk_away(s):
  p=N.plan(home(),val(700000,'Low'),T);s.assertEqual((p['walk'],p['conf'],p['far']),(800000,'Low',False))
 def test_rounding_never_passes_asking(s):s.ok(N.plan(home(949950),None,T))
 def test_relisting_restarts_days(s):
  s.assertEqual(N.days_listed(home(ev=[('2026-04-08','listed',0,0,''),('2026-12-05','relisted',0,0,'')]),T),(10,False));s.assertEqual(N.days_listed(home(ev=[('2026-12-05','first REA',0,0,'')]),T),(10,True))
 def test_warning_lowers_walk_away_and_confidence(s):
  p=N.plan(home(warn='flood planning'),val(850000),T);s.assertTrue(p['hold']);s.assertEqual(p['conf'],'Low');s.assertEqual(p['walk'],750000)
 def test_never_above_limit_and_no_price(s):
  s.assertLessEqual(N.plan(home(1050000),val(1300000),T)['walk'],1000000);s.assertIsNone(N.plan(home(None),val(8e5),T))
 def test_stored_sale_counts(s):
  q=N.D['pairs'];v=q['pct'];s.assertEqual(len(v),q['n']);s.assertAlmostEqual(st.median(v),q['median_pct'],1);s.assertEqual((sum(x<=-4 for x in v),sum(x<=-7 for x in v),sum(x>0 for x in v)),(q['at_or_below_4'],q['at_or_below_7'],q['above_guide']))
unittest.main()
