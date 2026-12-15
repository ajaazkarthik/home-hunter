import unittest
from bowerbird_import import match
class BowerbirdMatchTests(unittest.TestCase):
 def row(self):
  return dict(sal_code='12345',suburb='Jordan Springs',postcode='2747',council='Penrith',region='Greater Sydney',price_median='1030000',growth_5y='43.1',yield_='3.13',crime_total='26.7',crime_change='-52.8',population='13693',ptal='1.7',**{'yield':'3.13'})
 def test_exact_suburb_postcode(self):
  r=self.row()
  self.assertEqual(match({('jordan springs','2747'):[r]},'Jordan Springs','16 Tyler Street, Jordan Springs NSW 2747')['sal_code'],'12345')
 def test_reject_wrong_postcode(self):
  self.assertIsNone(match({('jordan springs','2747'):[self.row()]},'Jordan Springs','16 Tyler Street, Jordan Springs NSW 2750'))
 def test_ambiguous_never_guessed(self):
  r=self.row()
  self.assertIsNone(match({('jordan springs','2747'):[r,r]},'Jordan Springs','16 Tyler Street, Jordan Springs NSW 2747'))
 def test_non_nsw_never_guessed(self):
  self.assertIsNone(match({('jordan springs','2747'):[self.row()]},'Jordan Springs','16 Tyler Street, Jordan Springs ACT 2747'))
