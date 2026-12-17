import unittest,datetime
import sold as S
D=datetime.date;now=D(2026,12,15)
sale=lambda y,land=False:dict(date=D(y,1,10),price=300000,land=land,odd='')
class Age(unittest.TestCase):
 def p(self,s,yr=None):return S.age_points({'yr':yr},s,now)[0]
 def test_rule(self):
  self.assertEqual([self.p([sale(y)]) for y in(1976,1995,2002,2012,2019,2024)],[0,0,0,0,0,0])
 def test_known_year_is_not_double_counted(self):self.assertEqual(self.p([sale(1976)],1970),0)
 def test_land_first_and_no_sales(self):self.assertEqual((self.p([sale(2005,True),sale(2008)]),self.p([])),(0,0))
 def test_always_below_known(self):self.assertTrue(all(self.p([sale(y)])>-3 for y in range(1970,2026)))
class Plans(unittest.TestCase):
 def test_strata(self):
  f=lambda y,s=[],flag=False:S.age_points({},s,now,dict(kind='strata',year=y,plan='SP1',flag=flag))[0]
  self.assertEqual([f(y) for y in(1984,1995,1996,2006,2007,2016,2017,2025)],[0]*8)
  self.assertEqual(f(2020,[sale(1994)]),0) # a sold-date proxy does not establish the build year
 def test_old_plan_still_shown_as_evidence(self):
  signal=S.estimate([],now,dict(kind='strata',year=1993,plan='SP1',flag=False))
  self.assertIn('predicted',signal[0]);self.assertIn('strata plan registered',signal[1])
 def test_estate_is_never_penalised(self):self.assertEqual(S.age_points({},[],now,dict(kind='estate',year=2019,plan='DP1',flag=False))[0],0)
if __name__=='__main__':unittest.main()
