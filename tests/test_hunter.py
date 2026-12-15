import sys,unittest,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from hunter import listing_verification
class SafetyTests(unittest.TestCase):
 def sample(self):
  return dict(type="House",beds="3",bathrooms="2",title_verified="verified",commute_evidence_type="LIVE_OR_PUBLISHED_PEAK_DOOR_TO_DOOR",commute_source="https://transportnsw.info/trip",commute_date="2026-11-16",commute_am_inbound_min="55",commute_pm_return_min="58",guide_low="750000",guide_high="785000",commute="55",status="ACTIVE_AGENT_CONFIRMED",school="verified",flood="yes",strata="pass",parks="verified",comps="yes")
 def test_incomplete(self):
  self.assertEqual(listing_verification({}),"UNVERIFIED")
 def test_false_claim_rejected(self):
  a=self.sample();a["school"]="no";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_budget_exceeded(self):
  a=self.sample();a["guide_high"]="1000001";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_commute_exceeded(self):
  a=self.sample();a["commute"]="91";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_offmarket_rejected(self):
  a=self.sample();a["status"]="WITHDRAWN_OR_SOURCES_DISAGREE";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_single_bath_allowed_but_never_purchase_approved(self):
  a=self.sample();a["bathrooms"]="1";self.assertIn("INDEPENDENT REVIEW",listing_verification(a))
  a["bathrooms"]="0";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_no_source_never_commute_certified(self):
  a=self.sample();a["commute_source"]="";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_no_peak_hour_one_direction_never_certified(self):
  a=self.sample();a["commute_am_inbound_min"]="";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_return_peak_over_limit_rejected(self):
  a=self.sample();a["commute_pm_return_min"]="91";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_no_traffic_osrm_not_acceptable_as_peak_proof(self):
  a=self.sample();a["commute_evidence_type"]="OFFPEAK_CENTROID_PROXY";self.assertEqual(listing_verification(a),"UNVERIFIED")
 def test_complete_still_requires_review(self):
  self.assertIn("INDEPENDENT REVIEW",listing_verification(self.sample()))
if __name__=="__main__":unittest.main()
