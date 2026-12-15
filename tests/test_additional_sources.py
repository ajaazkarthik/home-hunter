import sys,pathlib,unittest,json
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from additional_sources import build as additional
from source_assessment import compile
from nsw_official_parcels import parse_address
DATA=pathlib.Path(__file__).resolve().parents[1]/"data"
class OfficialParcelAndBankConsentTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.official=json.loads((DATA/"nsw_official_parcels_current.json").read_text())
  cls.source=additional()
  cls.by={x["address"]:x for x in cls.official["properties"]}
 def test_7_actual_properties_from_government(self):
  self.assertGreaterEqual(len(self.by),7)
 def test_parcel_tyler_confirmed(self):
  lot=self.by["16 Tyler Street, Jordan Springs NSW 2747"]["cadastre_parcels"][0]
  self.assertEqual(lot["lotidstring"],"7//DP1205411")
  self.assertAlmostEqual(lot["planlotarea"],129.587,places=2)
 def test_st_clair_missing_address_is_not_faked(self):
  x=self.by["1 Chad Place, St Clair NSW 2759"]
  self.assertEqual(x["verification"],"ADDRESS_MISSING_OR_AMBIGUOUS")
  self.assertFalse(x.get("cadastre_parcels",[]))
 def test_registered_title_never_claimed(self):
  self.assertTrue(all(x["title_legal_status"].startswith("NOT VERIFIED") for x in self.source["property_checks"]))
 def test_six_of_seven_exact_matches(self):
  self.assertGreaterEqual(sum("CADASTRE_PARCELS_FOUND" in p["verification"] for p in self.by.values()),6)
 def test_full_policebank_report_not_claimed(self):
  self.assertFalse(self.source["police_bank_full_report_downloaded"])
  self.assertFalse(self.source["contact_details_submitted_to_bank"])
 def test_bank_landing_link_and_consent_gate(self):
  bank=next(x for x in self.source["sources"] if x["id"]=="policebank")
  self.assertEqual(bank["url"],"https://www.propertyvalue.com.au/policebank")
  self.assertIn("CONTACT_CONSENT",bank["status"])
 def test_government_data_not_assumed_full_title(self):
  for prop in self.by.values():
   claim=prop["claim_level"]
   if prop["verification"]=="ADDRESS_POINT_MATCHED_BUILDING_ONLY":
    self.assertEqual(claim,"BUILDING ADDRESS POINT ONLY — INDIVIDUAL DWELLING LOT AND TITLE NOT VERIFIED")
    self.assertFalse(prop.get("cadastre_parcels",[]))
   elif claim=="NO BUILDING ADDRESS MATCH":
    self.assertEqual(prop["verification"],"ADDRESS_MISSING_OR_AMBIGUOUS")
    self.assertFalse(prop.get("cadastre_parcels",[]))
   else:
    self.assertTrue("NOT REGISTERED TITLE" in claim or claim=="NO_OFFICIAL_PARCEL_CONFIRMED")
 def test_parse_address_rejects_bad_input(self):
  with self.assertRaises(ValueError):parse_address("Unverified property somewhere")
 def test_normal_street_parsing(self):
  self.assertEqual(parse_address("6 Brallos Street, Bardia NSW 2565"),("6","BRALLOS STREET","BARDIA"))
 def test_st_clair_on_hold_in_evaluation(self):
  doc=compile()
  prop=next(x for x in doc["properties"] if x["address"].startswith("1 Chad Place"))
  self.assertIn("OFFICIAL NSW ADDRESS DOES NOT MATCH",prop["decision"])
 def test_catalog_no_fake_completed_reports(self):
  for p in self.source["sources"]:
   if p["id"] in ("valuer_sales","planning","lrs","ses","rfs","policebank"):
    self.assertNotIn("FULLY_COMPLETED",p["status"])
if __name__=="__main__":unittest.main()
