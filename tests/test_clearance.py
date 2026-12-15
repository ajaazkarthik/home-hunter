import datetime,json,pathlib,sys,unittest,tempfile,os
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from commute_official import load_api_key,coord,query_parameters,summaries,run as commute_run,PARRAMATTA_BENCHMARK
from property_clearance import main as clearance_run,planned_transit_screen,COUNCIL,PENRITH
ROOT=pathlib.Path(__file__).resolve().parents[1]
class PermitOnlyClearanceTests(unittest.TestCase):
 def test_official_parcel_count_houses(self):
  rows=clearance_run()["records"]
  primary=[r for r in rows if r["listing_screen"].startswith("HOUSE UNDER $950K")]
  self.assertGreaterEqual(len(primary),6)
  # New advertised leads can legitimately have missing parcel data; never certify them.
  for x in primary:
   spatial=x["official_spatial"]
   if spatial["status"]=="OFFICIAL_SPATIAL_PARCEL_MATCH_NOT_TITLE":
    self.assertTrue(spatial["lot_dp"])
   else:
    self.assertEqual(spatial["status"],"NO_SINGLE_OFFICIAL_PARCEL_MATCH")
    self.assertIsNone(spatial["lot_dp"])
    self.assertFalse(x["all_purchase_gates_verified"])
 def test_all_legal_flood_and_commute_fail_closed(self):
  result=clearance_run()
  self.assertEqual(result["offer_ready"],0)
  self.assertEqual(result["flood_cleared"],0)
  self.assertEqual(result["legal_title_cleared"],0)
  self.assertEqual(result["actual_peak_commute_both_directions_cleared"],0)
  self.assertTrue(all(not r["all_purchase_gates_verified"] for r in result["records"]))
 def test_tyler_lot_and_full_certificate(self):
  p=next(x for x in clearance_run()["records"] if x["address"].startswith("16 Tyler"))
  self.assertEqual(p["official_spatial"]["lot_dp"],"7//DP1205411")
  self.assertAlmostEqual(p["official_spatial"]["area_m2"],129.587,places=2)
  self.assertEqual(p["council_full_10_7_fee_aud"],178)
  self.assertIn("jordan_springs_east_engineered_fill",p["required"])
 def test_missing_exact_address_not_cleared(self):
  p=next(x for x in clearance_run()["records"] if x["address"].startswith("1 Chad"))
  self.assertEqual(p["official_spatial"]["status"],"NO_SINGLE_OFFICIAL_PARCEL_MATCH")
 def test_community_title_not_assumed_cleared_from_dp(self):
  p=next(x for x in clearance_run()["records"] if x["address"].startswith("28 Bandicoot"))
  self.assertIn("PENDING",p["required"]["strata_community_levies"])
 def test_official_trip_data_missing_key_reports_blocker(self):
  with tempfile.TemporaryDirectory() as d, patch("commute_official.load_api_key",return_value=""), patch("commute_official.OUT",pathlib.Path(d)/"test.json"):
   j=commute_run()
  self.assertEqual(j["authorization"],"NO_API_KEY")
  self.assertTrue(all(x["status"] in ("BLOCKED_TFNSW_API_KEY_REQUIRED","BLOCKED_NO_OFFICIAL_ADDRESS_COORDINATE") for x in j["results"]))
 def test_planned_transit_screen(self):
  j={'am':[{'planned_minutes':90},{'planned_minutes':100}],'pm':[{'planned_minutes':89}]}
  self.assertEqual(planned_transit_screen(j)['status'],'WITHIN_90_MIN')
  j['pm']=[{'planned_minutes':91}]
  self.assertEqual(planned_transit_screen(j)['status'],'OVER_90_MIN')
  j['pm']=[]
  self.assertEqual(planned_transit_screen(j)['status'],'INCOMPLETE')
 def test_secure_key_file(self):
  with tempfile.TemporaryDirectory() as d, patch.dict(os.environ,{},clear=True):
   p=pathlib.Path(d)/"key"
   self.assertEqual(load_api_key(p),"")
   p.write_text("unit-test-placeholder")
   p.chmod(0o644)
   self.assertEqual(load_api_key(p),"")
   p.chmod(0o600)
   self.assertEqual(load_api_key(p),"unit-test-placeholder")
 def test_parramatta_benchmark_not_exact_workplace(self):
  p=next(x for x in clearance_run()["records"] if x["address"].startswith("16 Tyler"))
  self.assertTrue(p["parramatta_destination_is_benchmark_not_office"])
 def test_trip_parameters_coordinate_order(self):
  params=query_parameters((-33.7266765,150.724508),(-33.8145,151.0065),datetime.date(2026,11,18),"0730")
  self.assertEqual(params["type_origin"],"coord")
  self.assertTrue(params["name_origin"].startswith("150.724508:-33.726677:"))
  self.assertEqual(params["itdDate"],"20261118")
  self.assertEqual(params["itdTime"],"0730")
 def test_trip_parser_does_not_invent_durations(self):
  self.assertEqual(summaries({"journeys":[{"legs":[{"origin":{},"destination":{}}]}]}),[])
 def test_synthetic_trip_time_not_purchase_certified(self):
  j={"journeys":[{"legs":[{"origin":{"departureTimePlanned":"2026-11-18T07:30:00+11:00"},
      "destination":{"arrivalTimePlanned":"2026-11-18T08:32:00+11:00"}}]}]}
  z=summaries(j)
  self.assertEqual(z[0]["planned_minutes"],62)
  self.assertFalse(z[0]["door_to_door_office_and_school_run_verified"])
 def test_playwright_restricted_to_government_sites(self):
  src=(ROOT/"official_playwright_probe.mjs").read_text()
  self.assertIn("MAC_RESOURCE_DEFER",src)
  self.assertIn("headless:true",src)
  self.assertIn("forbidden_sites:['www.realestate.com.au','www.domain.com.au']",src)
  self.assertIn("ALLOWED.has(x.hostname)",src)
 def test_gov_browser_test_executed(self):
  p=ROOT/"data/headless_official_portal_probe.json"
  self.assertTrue(p.exists())
  d=json.loads(p.read_text())
  self.assertEqual(len(d["pages"]),2)
  self.assertTrue(all(x.get("status")==200 for x in d["pages"]))
if __name__=="__main__":unittest.main()
