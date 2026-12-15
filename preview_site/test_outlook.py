import sys,json,math,unittest
from pathlib import Path
sys.path.insert(0,str(Path.home()/'Projects/NSW_First_Home_Hunter'))
import numpy as np,outlook as O,fair_value as F
D=json.loads((Path(O.__file__).parent/'macro.json').read_text())
class T(unittest.TestCase):
 def test_tax(s):
  s.assertAlmostEqual(O.tax(100000),.15*26800+.30*55000+2000);s.assertAlmostEqual(O.tax(200000),.15*26800+.3*90000+.37*55000+.45*10000+4000)
 def test_repayment_pays_off_loan(s):
  l=O.loans(D,995000)[0];b=l['loan'];i=D['rates']['used']/1200
  for _ in range(360):b=b*(1+i)-l['month']
  s.assertEqual(l['loan'],796000);s.assertLess(abs(b),10)
 def test_income_covers_bank_test(s):
  l=O.loans(D,995000)[0];y=l['couple'];net=(y-2*O.tax(y/2))/12;need=O.repayment(796000,1,9.75)+4700
  s.assertGreaterEqual(net,need);s.assertLess(net-need,80);s.assertGreater(l['single'],0)
 def test_share(s):
  a,b=(O.share_earning(D,'Ermington',v) for v in(100000,200000));s.assertTrue(1>a>b>0);s.assertIsNone(O.share_earning(D,'Ermington',400000))
 def test_forecast_order(s):
  for n,m,a,z in O.forecast(D,1e6)[1:]:s.assertTrue(a<m<z)
 def test_bring_forward_only_when_index_is_old(s):
  u=dict(index_quarter=[2026,3],house=-.06,strata=-.031);q=2026*4+2
  I={0:(q-1,np.array([0,.1]),5),1:(q,np.array([0,.1]),5)};R=F.bring_forward(I,u)
  s.assertAlmostEqual(R[0][1][-1]-.1,math.log(.94));s.assertEqual(len(R[1][1]),2)
if __name__=='__main__':unittest.main()
