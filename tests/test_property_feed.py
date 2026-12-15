import sys,unittest,pathlib,csv
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from property_feed import build,classify,parse_alert,norm
from import_rea_alerts import parse_email,parse_price
class PropertyFirstTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.rows,cls.summary=build()
  cls.by={norm(r["address"]):r for r in cls.rows}
 def test_first_party_email_parser_no_tracking_urls_saved(self):
  sample=dict(id="example",from_="email@campaign.realestate.com.au",
   subject='New to market: Alert for your "House" saved search',email_ts="2026-11-15",
   body='[Agent](https://ablink.campaign.realestate.com.au/a123)\n\n$899,000 - $929,000\n\n[6 Brallos Street, Bardia 2565](https://ablink.campaign.realestate.com.au/tracker)\n\n3\n\n2\n\n2\n\n[View Property](https://tracking.example/xxx)')
  found=parse_email(sample)
  self.assertEqual(len(found),1)
  self.assertEqual(found[0]["guide_high"],929000)
  self.assertEqual(found[0]["beds"],3)
  self.assertNotIn("ablink",str(found[0]))
 def test_wrong_sender_is_ignored(self):
  self.assertEqual(parse_email(dict(from_="untrusted@example.com",subject="New to market",body="junk")),[])
 def test_alert_ingested(self):
  self.assertGreaterEqual(self.summary["alert_unique_addresses"],66)
  self.assertGreaterEqual(self.summary["deduplicated_all_property_references"],90)
 def test_detached_under_950_price_threshold(self):
  for x in self.rows:
   if x["feed_screen"].startswith("HOUSE UNDER $950K"):
    self.assertLessEqual(float(x["guide_high"]),950000)
    self.assertGreaterEqual(int(x["beds"]),3)
    self.assertGreaterEqual(int(x["bathrooms"]),1)
 def test_73_greygums_active_price_candidate(self):
  x=self.by[norm("73 Greygums Road, Cranebrook NSW 2749")]
  self.assertEqual(x["guide_high"],"878900")
  self.assertIn("AUCTION / NON-BINDING",x["feed_screen"])
 def test_6_brallos_cross_source(self):
  x=self.by[norm("6 Brallos Street, Bardia NSW 2565")]
  self.assertIn("INACTIVE",x["feed_screen"])
  self.assertIn("OFF_MARKET",x["status"])
 def test_house_above_950_not_top_shortlist(self):
  x=self.by[norm("536 Luxford Road, Shalvey NSW 2770")]
  self.assertIn("above price cap 950000",x["feed_screen"])
 def test_elderslie_house_label_but_townhouse(self):
  x=self.by[norm("115 Liz Kernohan Drive, Elderslie NSW 2570")]
  self.assertEqual(x["property_type_screen"],"Townhouse")
  self.assertNotIn("HOUSE UNDER $950K",x["feed_screen"])
 def test_monroe_auction_terms_stops_silent_house_qualification(self):
  x=self.by[norm("3 Monroe Street, Blacktown NSW 2148")]
  self.assertIn("AUCTION",x["feed_screen"])
  self.assertFalse(x["full_peak_90_min_commute_verified"])
 def test_tyler_still_lead_but_not_purchase_ready(self):
  x=self.by[norm("16 Tyler Street, Jordan Springs NSW 2747")]
  self.assertTrue(x["feed_screen"].startswith("HOUSE UNDER $950K"))
  self.assertFalse(x["owner_purchase_ready"])
  self.assertGreaterEqual(len(x["cross_source_providers_checked"]),2)
 def test_woodcroft_duplex_cannot_be_house(self):
  x=self.by[norm("18A Blend Place, Woodcroft NSW 2767")]
  self.assertEqual(x["property_type_screen"],"Townhouse")
 def test_dean_park_villa_cannot_be_house(self):
  x=self.by[norm("6/12 Burrowes Grove, Dean Park NSW 2761")]
  self.assertEqual(x["property_type_screen"],"Townhouse")
 def test_under_offer_excluded(self):
  for name in ("30 Harcourt Place, Eagle Vale NSW 2558","6 Scarus Place, Rosemeadow NSW 2560"):
   self.assertIn("INACTIVE",self.by[norm(name)]["feed_screen"])
 def test_sold_excluded(self):
  self.assertIn("INACTIVE",self.by[norm("3 Endrick Glade, Marsden Park NSW 2765")]["feed_screen"])
 def test_email_unit_prefix_not_detached(self):
  x=self.by[norm("4/26 Hobart Street, Oxley Park 2760")]
  self.assertIn("UNIT/STRATA",x["feed_screen"])
 def test_mail_auction_opening_bid_not_verified_as_purchase_cap(self):
  row=parse_alert(dict(address="16 Brennan Way, Edmondson Park 2174",beds=3,bathrooms=2,parking=2,
    guide_low=900000,guide_high=900000,price_text="OPENING BID : $900,000.00"))
  self.assertEqual(row["guide_high"],"")
  self.assertIn("AUCTION / NON-BINDING",classify(row))
 def test_cannot_verify_90_min_peak_from_email(self):
  self.assertTrue(all(r["full_peak_90_min_commute_verified"] is False for r in self.rows))
 def test_older_saveds_not_marked_as_live_complete(self):
  self.assertIn("NOT all active listings",self.summary["source_scope"])
 if __name__=="__main__":
  unittest.main()
