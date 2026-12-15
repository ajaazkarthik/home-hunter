import sys,pathlib,unittest,json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from source_assessment import snapshot,compile,determine,values
ROOT=pathlib.Path(__file__).resolve().parents[1]
class CrossSourceTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.raw=snapshot()
  cls.properties={x["address"].lower():x for x in cls.raw["properties"]}
  cls.out=compile()
 def p(self,prefix):
  return next(x for x in self.raw["properties"] if x["address"].startswith(prefix))
 def test_all_seven_sources_accounted_for(self):
  self.assertEqual({x["id"] for x in self.raw["sources"]},
   {"onthehouse","propertyvalue","propertycom","redsuburbs","atlasid","htag","abs"})
 def test_atlas_unavailable_not_faked(self):
  s=next(x for x in self.raw["sources"] if x["id"]=="atlasid")
  self.assertIn("BLOCKED",s["status"])
  self.assertNotIn("verified atlas detailed geography",self.raw["atlas_note"].lower())
 def test_offmarket_two_sources_holds(self):
  self.assertIn("OFF MARKET",determine(self.p("6 Brallos Street")))
 def test_auction_is_not_a_guaranteed_underbudget_offer(self):
  self.assertIn("AUCTION",determine(self.p("3 Monroe Street")))
  self.assertIn("AUCTION",determine(self.p("73 Greygums Road")))
 def test_multiple_conflicting_guide_prices_hold(self):
  self.assertIn("INCONSISTENT",determine(self.p("58 Karuah Street")))
 def test_jordan_sources_and_val_gap(self):
  p=self.p("16 Tyler Street")
  self.assertGreaterEqual(len(p["estimates"]),2)
  self.assertEqual(p["guide_high"],929950)
  self.assertAlmostEqual(values(p)["guide_vs_avm_mean_pct"],4.4)
 def test_whalan_tenancy_not_equated_to_crime(self):
  red=self.raw["suburbs"]["Whalan"]["red"]
  self.assertEqual(red["rank"],41)
  self.assertEqual(red["year"],2025)
 def test_census_historical_not_current(self):
  self.assertEqual(self.raw["suburbs"]["Jordan Springs"]["abs"]["year"],2021)
  self.assertAlmostEqual(self.raw["suburbs"]["Jordan Springs"]["abs"]["rented_pct"],33.7)
 def test_no_property_offer_certified(self):
  self.assertTrue(all(not x["title_officially_verified"] and
                      not x["commute_am_pm_both_under_90min_verified"] for x in self.out["properties"]))
 def test_dated_and_source_linked(self):
  self.assertEqual(self.out["meta"]["research_date"],"2026-11-17")
  for x in self.raw["properties"]:
   self.assertTrue(all(y["source"].startswith("https://") for y in x["provider_statuses"]))
 def test_mystery_property_not_invented(self):
  self.assertNotIn("nonsense st",self.properties)
if __name__=="__main__":
 unittest.main()
