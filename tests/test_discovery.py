import csv,json,pathlib,sys,unittest
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from discover_suburbs import read_geo,read_prices,norm,route_screen,price_screen
ROOT=pathlib.Path(__file__).resolve().parents[1]
DATA=ROOT/"data"
class DiscoveryCoverageTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.data=json.loads((DATA/"suburb_discovery_universe.json").read_text())
  cls.rows={norm(r["suburb"]):r for r in cls.data["rows"]}
  cls.coverage=json.loads((DATA/"discovery_coverage.json").read_text())
  with (DATA/"suburb_discovery_shortlist.csv").open(newline="",encoding="utf8") as f:
   cls.shortlist=list(csv.DictReader(f))
 def test_complete_published_price_index(self):
  rows=read_prices((DATA/"discovery_sources"/"sydney_house_medians_20261105.html").read_bytes())
  self.assertGreaterEqual(len(rows),650)
  self.assertEqual(rows["jordan springs"]["market_period"],"5 Nov 2025 - 5 Nov 2026")
 def test_jordan_springs_not_omitted_by_median(self):
  row=self.rows["jordan springs"]
  self.assertGreater(row["house_median_aud"],950000)
  self.assertGreater(row["observed_leads_count"],0)
  self.assertIn("QUALIFYING_LISTING_POSSIBLE",row["price_screen"])
  self.assertIn("Jordan Springs",{r["suburb"] for r in self.shortlist})
 def test_two_types_of_suburb_discovery(self):
  self.assertGreaterEqual(self.coverage["median_at_or_below_950k"],30)
  self.assertGreaterEqual(self.coverage["known_property_lead_suburbs_above_median_cutoff_or_unpriced"],7)
 def test_duplicate_st_clair_not_hunter_postcode(self):
  geos=read_geo((DATA/"discovery_sources"/"australian_postcodes.csv").read_bytes())
  self.assertEqual(geos["st clair"]["postcode"],"2759")
 def test_suburbs_2770_not_same_location(self):
  geos=read_geo((DATA/"discovery_sources"/"australian_postcodes.csv").read_bytes())
  self.assertNotEqual(geos["whalan"]["lat"],geos["willmot"]["lat"])
  self.assertNotEqual(geos["tregear"]["lon"],geos["blackett"]["lon"])
 def test_suspicious_house_medians_flagged(self):
  for suburb in ("bringelly","menangle park","macquarie park"):
   self.assertTrue(self.rows[suburb]["price_screen"].startswith("DISPUTED_PRICE_SOURCE"))
  self.assertTrue(self.rows["angus"]["price_screen"].startswith("IMPLAUSIBLE"))
 def test_source_or_sample_no_blank_price_pass(self):
  for name in ("liverpool","hillsdale"):
   self.assertNotEqual(self.rows[name]["price_screen"],"MEDIAN_UNDER_950K__HOUSE_3BED_2BATH_NOT_CONFIRMED")
 def test_no_peak_claims_from_osrm(self):
  self.assertEqual(self.coverage["suburbs_proven_within_90min_peak_door_to_door"],0)
  self.assertTrue(all(not r.get("within_90m_peak_verified",False) for r in self.rows.values()))
 def test_no_traffic_buffer_not_an_actual_time(self):
  row={"outbound":{"road_minutes_no_traffic":34},
      "inbound":{"road_minutes_no_traffic":35}}
  self.assertEqual(route_screen(row),"PROMISING_ROAD_PROXY__PEAK_UNVERIFIED")
  self.assertAlmostEqual(row["conservative_proxy_minutes"],71)
 def test_weekly_scheduler_not_restoring_manual_fixed_list(self):
  scheduler=(ROOT/"scheduled_refresh.py").read_text()
  self.assertIn('["discover_suburbs.py","--refresh"]',scheduler)
  self.assertNotIn('["discover_suburbs.py","--refresh","--no-routes"]',scheduler)
if __name__=="__main__":unittest.main()
