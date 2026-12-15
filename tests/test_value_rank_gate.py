import unittest
from value_rank_gate import rank
def unit(**kw):
 x={'address':'Test','dwelling_type':'Apartment','tier':'Apartment shortlist','price':'$750,000','beds_baths_parking':'3/2/1','commute':'19/20 min','ownership_fees':'Strata/q $955','flood':'No mapped hit at point (not cleared)','bushfire':'No mapped hit at point (not cleared)'}
 return {**x,**kw}
class RankingTests(unittest.TestCase):
 def test_unknown_fee_held(self):
  groups,held=rank([unit(ownership_fees='Unknown')]);self.assertFalse(groups['Apartment']);self.assertEqual(len(held),1)
 def test_missing_commute_held(self):
  groups,held=rank([unit(commute='Unknown')]);self.assertFalse(groups['Apartment']);self.assertEqual(len(held),1)
 def test_over_cap_excluded(self):
  groups,held=rank([unit(price='$801,000')]);self.assertFalse(groups['Apartment'])
 def test_known_fee_ranked(self):
  groups,held=rank([unit()]);self.assertEqual(len(groups['Apartment']),1)
