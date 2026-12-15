import datetime,importlib.util,json,pathlib,sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from alternative_listing_discovery import clean_observation,ingest
from authorized_reaxml_import import parse_reaxml,convert,PERMISSION
from property_feed import build
class BroaderLiveSourceTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.alternatives=json.loads((ROOT/"data/alternate_portal_observations_20261117.json").read_text())["rows"]
  cls.distinct={x["address"]:x for x in cls.alternatives}
 def test_20_individually_researched_source_mentions(self):
  self.assertGreaterEqual(len(self.distinct),20)
 def test_5_stephen_house_price_layout(self):
  x=clean_observation(self.distinct["5 Stephen Street, Blacktown NSW 2148"])
  self.assertEqual((x["beds"],x["bathrooms"],x["guide_high"]),(3,2,900000))
  self.assertEqual(x["screening"],"ADVERTISED_HOUSE_FITS_BUDGET__NOT_CURRENT_AGENT_VERIFIED")
  self.assertFalse(x["availability_verified_by_agent"])
 def test_51_albert_duplex_above_950(self):
  x=clean_observation(self.distinct["51A Albert Street, Ingleburn NSW 2565"])
  self.assertEqual(x["type"],"Duplex")
  self.assertEqual(x["guide_high"],969000)
  self.assertEqual(x["screening"],"NOT_PRIMARY_BUDGET_OR_LAYOUT_FIT")
 def test_hidden_price_not_pass(self):
  x=clean_observation(self.distinct["14 Callaway Avenue, Campbelltown NSW 2560"])
  self.assertIsNone(x["guide_high"])
  self.assertEqual(x["screening"],"PRICE_UNKNOWN")
 def test_portal_snapshot_does_not_claim_live_licence(self):
  rows,summary=ingest()
  self.assertFalse(summary["continuous_feed_authorized"])
  self.assertGreaterEqual(summary["deduplicated_properties"],20)
  self.assertEqual(summary["owner_provided_new_feed_records"],0)
 def test_incoming_source_filtered(self):
  x=dict(self.distinct["5 Stephen Street, Blacktown NSW 2148"])
  x["source_url"]="https://evil.example/scrape"
  self.assertIsNone(clean_observation(x))
 def test_stale_source_gets_stale_label(self):
  x=dict(self.distinct["5 Stephen Street, Blacktown NSW 2148"])
  x["checked_on"]="2026-07-01"
  self.assertEqual(clean_observation(x)["screening"],"STALE_SOURCE_RECHECK")
 def test_property_queue_large_and_strict(self):
  rows,meta=build()
  self.assertGreaterEqual(meta["deduplicated_all_property_references"],125)
  self.assertGreaterEqual(meta["house_prospects_not_ownership_certified"],10)
  self.assertTrue(all(not x["owner_purchase_ready"] for x in rows))
  self.assertIn("alternative_source_as_of",meta)
 def test_distant_commute_not_certified(self):
  rows,_=build()
  a=next(x for x in rows if x["address"].startswith("71 Parkes Street"))
  self.assertIn("COMMUTE FIRST",a["feed_screen"])
 def test_title_risk_persists_for_attached_house(self):
  rows,_=build()
  a=next(x for x in rows if x["address"].startswith("12A Cunningham"))
  self.assertFalse(a["legal_torrens_title_verified"])
  self.assertEqual(a["property_type_screen"],"House")
 def test_email_latest_canonicalised_for_lot(self):
  rows,_=build()
  a=next(x for x in rows if x["address"].startswith("5 Stephen Street"))
  self.assertIn(" NSW ",a["address"])
  self.assertIn("CADASTRE_PARCELS_FOUND",a["government_address_check"])
 def test_reaxml_requires_authorization(self):
  xml=b'<propertyList><residential status="current"><address><streetNumber>6</streetNumber><street>Example Street</street><suburb>Whalan</suburb><state>NSW</state><postcode>2770</postcode></address><category name="House"/><features><bedrooms>3</bedrooms><bathrooms>2</bathrooms><garages>1</garages></features><price>899000</price><agentID>example</agentID></residential></propertyList>'
  with tempfile.TemporaryDirectory() as d:
   f=pathlib.Path(d)/"agency.xml";f.write_bytes(xml)
   auth=pathlib.Path(d)/"authorization.json";auth.write_text(json.dumps({"permission":"UNAUTHORIZED"}))
   with self.assertRaises(PermissionError):convert(f,auth)
 def test_reaxml_parser_filters_sold_and_second_bath(self):
  sample=b'''<propertyList><residential status="current"><address><streetNumber>6</streetNumber><street>Sample Street</street><suburb>Whalan</suburb><state>NSW</state><postcode>2770</postcode></address><category name="House"/><features><bedrooms>3</bedrooms><bathrooms>2</bathrooms><garages>1</garages></features><price>899000</price></residential><residential status="sold"><address><streetNumber>7</streetNumber><street>Sample Street</street><suburb>Whalan</suburb><state>NSW</state><postcode>2770</postcode></address><features><bedrooms>3</bedrooms><bathrooms>2</bathrooms></features><price>500000</price></residential></propertyList>'''
  rows=parse_reaxml(sample,"Sample Agency")
  self.assertEqual(len(rows),1)
  self.assertEqual(rows[0]["low"],899000)
  self.assertEqual(rows[0]["bathrooms"],2)
 def test_reaxml_reject_dtd(self):
  with self.assertRaises(ValueError):parse_reaxml(b'<!DOCTYPE propertyList SYSTEM "file:///etc/passwd"><propertyList/>',"Agency")
if __name__=="__main__":unittest.main()
