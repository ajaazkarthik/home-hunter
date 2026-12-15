import unittest,datetime as dt
import seller as S
D=dt.date;T=D(2026,12,14);AU=(D(2026,12,12),T);B=dict(outcome='no_bids',source='other')
def home(lo=800000,cut=0,**c):return dict(lo=lo,_history=dict(net_pct=cut,counts=c))
class X(unittest.TestCase):
 def test_dates(s):
  for t,d in(('Auction today 12:00 pm',T),('Auction tomorrow 6:30 pm',D(2026,12,15)),('Auction Sat 19 Dec 12:00 pm',D(2026,12,19)),('Auction Sat 16 Jan 11:30 am',D(2027,1,16)),('Inspection Sat 19 Dec',None)):s.assertEqual(S.auction_day(t,T),d)
 def test_passed_only_if_still_for_sale_later(s):
  o=[(D(2026,12,12),'','Auction today 12:00 pm')]
  s.assertIsNone(S.passed(o));s.assertEqual(S.passed(o+[(T,'','')]),(D(2026,12,12),T));s.assertIsNone(S.passed(o+[(T,'Under offer','')]));s.assertIsNone(S.passed([(D(2026,12,12),'','Auction Sat 19 Dec 1:00 pm'),(T,'','')]));s.assertIsNone(S.passed([]))
 def test_wording(s):
  s.assertEqual(S.phrases('MUST BE SOLD')[0],['must be sold']);s.assertEqual(S.phrases('reduced electricity bills, all offers considered, excellent tenants'),([],False));s.assertTrue(S.phrases('Now vacant and fresh')[1]);s.assertFalse(S.phrases('vacant possession')[1])
 def test_levels(s):
  s.assertEqual(S.rate(home(),5,False)['level'],'Low');s.assertEqual(S.rate(home(cut=10.5),50,False)['level'],'Some');p=S.rate(home(cut=9.5),60,False,result=B,auc=AU);s.assertEqual((p['level'],p['points']),('High',5.5))
 def test_owner_price_lowers_room_not_level(s):
  q=dict(date=D(2021,2,6),price=780000);p=S.rate(home(),95,False,result=B,auc=AU,sale=q);s.assertEqual((p['level'],p['points']),('High',5));s.assertEqual(S.rate(home(1200000),5,False,sale=q)['points'],0)
 def test_result_strength_depends_on_backing(s):
  f=lambda **k:S.rate(home(),5,False,**k)['points'];P=dict(B,source='published')
  s.assertEqual((f(auc=AU),f(result=B),f(result=B,auc=AU),f(result=P)),(1,1.5,3,3));s.assertEqual(f(result=dict(B,outcome='sold'),auc=AU),0)
if __name__=='__main__':unittest.main()
