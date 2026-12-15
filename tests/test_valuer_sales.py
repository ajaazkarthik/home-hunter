import sys,pathlib,json,unittest,sqlite3
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from valuer_sales import parse_sale,fetch,is_market_house,actual_comps,DB,META,ZIP,ZIP_STATE
from valuer_sales_report import report
DATA=pathlib.Path(__file__).resolve().parents[1]/"data"
class RegisteredSalesTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.data=json.loads(META.read_text())
  cls.sub={x["subject"]["address"]:x for x in cls.data["subject_comparisons"]}
  cls.jordan=cls.sub["16 Tyler Street, Jordan Springs NSW 2747"]
 def test_archive_genuine_and_provenance_disclosed(self):
  self.assertTrue(ZIP.exists())
  self.assertGreater(self.data["provenance"]["total_source_rows"],1500000)
  self.assertIn("independently republished",self.data["provenance"]["source_claim"])
  self.assertGreater(self.data["provenance"]["subset_rows_distinct"],10000)
 def test_govt_source_not_misrepresented_as_direct_download(self):
  self.assertIn("NOT downloaded from NSW government server",self.data["provenance"]["source_claim"])
 def test_competitor_18_tyler_exact_sale(self):
  x=next(x for x in fetch("Jordan Springs","2026-01-01") if x["street"]=="Tyler St" and x["house_number"]=="18")
  self.assertEqual(x["price"],950000)
  self.assertEqual(x["contract_date"],"2026-03-31")
  self.assertEqual(x["settlement_date"],"2026-07-07")
  self.assertAlmostEqual(x["area_m2"],129.3,places=1)
  self.assertEqual(x["legal"],"6/1205411")
 def test_25_37_carcoola_comps(self):
  xs=[x for x in fetch("Jordan Springs","2025-01-01") if x["street"]=="Carcoola Way" and x["house_number"] in ("25","37")]
  self.assertEqual({(x["house_number"],x["price"]) for x in xs},{("25",900000),("37",900000)})
 def test_49_navy_real_settlement(self):
  x=next(x for x in fetch("Jordan Springs","2026-01-01") if x["street"]=="Navy Rd" and x["house_number"]=="49")
  self.assertEqual(x["price"],945000)
  self.assertEqual(x["settlement_date"],"2026-10-21")
  self.assertAlmostEqual(x["area_m2"],300,places=1)
 def test_no_bed_bath_claim_in_sale_data(self):
  self.assertTrue(all(x["bedrooms_bathrooms_verified"] is False for x in self.jordan["recent_similar_parcel_sales"]))
  self.assertTrue(all(x["truly_detached_verified"] is False for x in self.jordan["recent_similar_parcel_sales"]))
 def test_parcel_close_neighbor_ranked_first(self):
  self.assertIn("18 Tyler St",self.jordan["recent_similar_parcel_sales"][0]["property_address"])
 def test_nonmarket_or_strata_never_in_ranking(self):
  for x in self.jordan["recent_similar_parcel_sales"]:
   self.assertFalse(x["nonmarket"])
   self.assertFalse(x["part_interest"])
   self.assertFalse(x["strata_plan_marker"])
   self.assertEqual(x["parcels_in_sale"],1)
 def test_sale_median_not_3bed_specific(self):
  self.assertTrue(self.jordan["locality_median_not_3bed_specific"])
  self.assertGreaterEqual(self.jordan["valid_2025_to_2026_nonSP_residence_sales_count"],300)
 def test_report_contains_real_neighbor_sale_and_bank_disclaimer(self):
  report()
  r=(DATA.parent/"reports"/"tyler_independent_valuation_research.html").read_text()
  self.assertIn("18 Tyler",r)
  self.assertIn("$950,000",r)
  self.assertIn("NOT A COTALITY",r)
 def test_mirror_metadata_sha256(self):
  self.assertEqual(len(self.data["provenance"]["sha256"]),64)
  self.assertTrue(ZIP_STATE.exists())
 def test_no_raw_distirbution_claim(self):
  self.assertIn("No raw data redistribution",str(self.data["provenance"]["limitations"]))
if __name__=="__main__":unittest.main()
