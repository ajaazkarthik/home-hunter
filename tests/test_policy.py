import sys,pathlib,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from property_policy import kind,budget_status,strata_alert,annual_outgoings,purchase_priority,family_fit_status

class CurrentPolicyAlignment(unittest.TestCase):
 def test_current_configs_match_unchanged_search_automation(self):
  import json
  from twice_weekly.common import SEARCH
  from property_policy import ACTIVE_TYPES,POLICY
  root=pathlib.Path(__file__).resolve().parents[1]
  p=json.loads((root/'data/rea_master_owner_policy_current.json').read_text())
  c=json.loads((root/'config.json').read_text())
  old=json.loads((root/'data/owner_search_policy_current.json').read_text())
  overlay=json.loads((root/'data/buyer_negotiation_overlay_current.json').read_text())
  self.assertEqual(set(SEARCH['types']),set(p['active_dwelling_types']))
  self.assertEqual(ACTIVE_TYPES,{'House','Townhouse'})
  self.assertEqual(set(old['active_dwelling_types']),ACTIVE_TYPES)
  self.assertFalse(p['type_policies']['apartment']['enabled'])
  self.assertEqual(overlay['advertised_search_ceiling_aud'],SEARCH['max_price'])
  for t in ACTIVE_TYPES:
   self.assertEqual(POLICY[t]['preferred'],SEARCH['max_price'])
   self.assertEqual(c['dwelling_caps_aud'][t],SEARCH['max_price'])
   self.assertEqual(old[t.lower()+'_cap'],SEARCH['max_price'])

class TypeRules(unittest.TestCase):
 def home(self,typ="House",price="950000"):
  return {"type":typ,"beds":"3","bathrooms":"2","guide_low":"600000","guide_high":price}
 def test_house_preferred(self):
  self.assertTrue(budget_status(self.home()).startswith("BUDGET PASS"))
 def test_house_980k_within_current_cap(self):
  self.assertTrue(budget_status(self.home(price="980000")).startswith("BUDGET PASS"))
 def test_house_over_million_rejected(self):
  self.assertTrue(budget_status(self.home(price="1000001")).startswith("REJECT"))
 def test_apartment_excluded_even_below_previous_cap(self):
  self.assertTrue(budget_status(self.home("Apartment","800000")).startswith("REJECT"))
  self.assertTrue(budget_status(self.home("Apartment","800001")).startswith("REJECT"))
  self.assertTrue(budget_status(self.home("Apartment","950000")).startswith("REJECT"))
 def test_townhouse_million_hard_cap(self):
  self.assertTrue(budget_status(self.home("Townhouse","1000000")).startswith("BUDGET PASS"))
  self.assertTrue(budget_status(self.home("Townhouse","1000001")).startswith("REJECT"))
 def test_freestanding_strata_villa_is_not_detached(self):
  row=self.home("House","799000");row["title_ref"]="Lot 1 SP38553"
  self.assertEqual(kind(row),"Townhouse")
  self.assertTrue(budget_status(row).startswith("BUDGET PASS"))
 def test_no_strata_assumption_until_title(self):
  self.assertIn("TITLE NOT VERIFIED",strata_alert(self.home()))
 def test_partial_outgoings_are_never_full_total(self):
  row=self.home("Townhouse","900000")
  row.update(strata_levy_quarterly="799.58",council_rates_quarterly="414.00",water_rates_quarterly="216.53")
  val=annual_outgoings(row)
  self.assertAlmostEqual(val["annual_known_sum"],5720.44)
  self.assertIsNone(val["annual_confirmed_total"])
  self.assertEqual(len(val["missing"]),2)
 def test_unpriced_apartment_not_eligible(self):
  row=self.home("Apartment","")
  self.assertTrue(budget_status(row).startswith("REJECT"))
 def test_accept_1_bath(self):
  row=self.home();row["bathrooms"]="1"
  self.assertTrue(budget_status(row).startswith("BUDGET PASS"))
  row["bathrooms"]="0"
  self.assertTrue(budget_status(row).startswith("REJECT"))
 def test_rejected_apartment_sorted_after_eligible_house(self):
  self.assertLess(purchase_priority(self.home("House","950000")),purchase_priority(self.home("Apartment","900000")))
 def test_large_townhouse_strata_is_deprioritized(self):
  row=self.home("Townhouse","750000");row["strata_levy_quarterly"]="1849"
  self.assertIn("DEPRIORITIZE",family_fit_status(row))
 def test_strata_villa_needs_levies(self):
  row=self.home("Villa","779000");row["title_ref"]="Lot 1 SP38553"
  self.assertIn("ON HOLD: strata",family_fit_status(row))
 def test_withdrawn_house_does_not_pass(self):
  row=self.home("House","900000");row["status"]="WITHDRAWN_ON_PROPERTY_PROFILE"
  self.assertIn("NOT AN ACTIVE LEAD",family_fit_status(row))
 def test_house_above_million_hard_cap_explicit(self):
  row=self.home("House","1000001")
  self.assertIn("DO NOT SHORTLIST",family_fit_status(row))
 def test_apartment_809k_not_recommended_even_low_levy(self):
  row=self.home("Apartment","809000");row["strata_levy_quarterly"]="100"
  self.assertIn("DO NOT SHORTLIST",family_fit_status(row))
 def test_bad_guide_rejected(self):
  row=self.home("House","100000");row["guide_low"]="200000"
  self.assertTrue(budget_status(row).startswith("REJECT"))
 def test_under_contract_with_spaces_held(self):
  row=self.home();row["status"]="UNDER CONTRACT"
  self.assertIn("NOT AN ACTIVE LEAD",family_fit_status(row))
 def test_jordan_springs_east_unknown_held_for_council_check(self):
  row=self.home("House","929950")
  row.update(suburb="Jordan Springs",jordan_springs_precinct="UNVERIFIED - Jordan Springs East?")
  self.assertIn("s10.7",family_fit_status(row))
 def test_jordan_springs_duplex_budget_pass_not_title_clearance(self):
  row=self.home("Duplex","940000")
  self.assertEqual(kind(row),"Townhouse")
  self.assertTrue(budget_status(row).startswith("BUDGET PASS"))
  self.assertIn("ON HOLD: strata",family_fit_status(row))
 def test_high_fee_alert(self):
  row=self.home("Apartment","750000");row["strata_levy_quarterly"]="1900"
  self.assertIn("HIGH LEVY",strata_alert(row))
if __name__=="__main__":unittest.main()
