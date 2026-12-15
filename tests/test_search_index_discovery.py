import json,os,pathlib,sys,unittest
ROOT=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from search_index_discovery import areas,query,run,LIMIT
class IndexSearchTests(unittest.TestCase):
 def test_broad_geography_from_data_not_handcoded_eight_houses(self):
  x=areas()
  self.assertGreaterEqual(len(x),42)
  self.assertLessEqual(len(x),LIMIT)
  self.assertTrue(all(p.isdecimal() for _,p in x))
 def test_search_hard_requirements_not_only_median(self):
  q=query("Kearns","2558")
  self.assertIn("3 bedrooms",q)
  self.assertIn("2 bathrooms",q)
  self.assertIn("$1,000,000",q)
  self.assertIn("Kearns",q)
 def test_no_api_key_means_zero_queries_or_credits(self):
  existing=os.environ.pop("TAVILY_API_KEY",None)
  try:r=run()
  finally:
   if existing is not None:os.environ["TAVILY_API_KEY"]=existing
  self.assertFalse(r["provider_configured"])
  self.assertEqual(r["query_count_completed"],0)
  self.assertEqual(r["credits_reported"],0)
  self.assertEqual(r["status"],"NOT_CONNECTED_NO_TAVILY_API_KEY")
 def test_no_scraping_creds_or_confirmed_market_status(self):
  raw=(ROOT/"search_index_discovery.py").read_text()
  self.assertIn("include_raw_content",raw)
  self.assertIn('"is_confirmed_live_sale":False',raw)
  self.assertIn('"beds_baths_price_verified":False',raw)
  self.assertNotIn("playwright",raw.casefold())
 def test_rejected_vendor_excluded_from_weekly_workflow(self):
  text=(ROOT/"scheduled_refresh.py").read_text()
  self.assertNotIn('["search_index_discovery.py"]',text)
if __name__=="__main__":unittest.main()
