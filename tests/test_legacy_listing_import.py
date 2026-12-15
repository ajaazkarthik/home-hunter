import unittest,sys,json,pathlib
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from legacy_listing_import import parse,guide
class LegacyImportTests(unittest.TestCase):
 def setUp(self):
  self.r={'id':'fixture-1','address':{'displayAddress':'1 Example Street, Blacktown NSW 2148'},'features':{'beds':3,'baths':2},'propertyType':'House','price':{'displayPrice':'$850,000 - $950,000'},'url':'https://www.domain.com.au/example-123456','description':'Deceased estate'}
 def test_domain_embedded_html(self):
  html='<script id="__NEXT_DATA__">'+json.dumps({'props':{'listingsMap':{'id':{'listingModel':self.r}}}})+'</script>'
  rows=parse(html,'domain','2026-11-17');self.assertEqual(len(rows),1);self.assertEqual(rows[0]['high'],950000);self.assertIn('DECEASED_ESTATE',rows[0]['opportunity_tags'])
 def test_rea_json_and_deduplicate(self):
  r={**self.r,'listingId':'fixture-2','url':'https://www.realestate.com.au/property-house-example-1234','price':{'display':'$900,000'}}
  rows=parse(json.dumps({'results':[r,r]}),'rea','2026-11-17');self.assertEqual(len(rows),1);self.assertEqual(rows[0]['bathrooms'],2)
 def test_prices(self):
  self.assertEqual(guide('$899,950 - $949,000'),(899950,949000));self.assertEqual(guide('Auction Saturday 28 November'),(None,None));self.assertEqual(guide('From $900,000'),(None,None));self.assertEqual(guide('$850,000 - 950,000'),(None,None))
 def test_sold_and_invalid(self):
  self.assertFalse(parse(json.dumps({'listings':[dict(self.r,status='sold'),{'id':'advertisement'}]}),'domain','2026-11-17'))
 def test_package_keeps_separate_type(self):
  rows=parse(json.dumps({'listings':[dict(self.r,description='House & land package')]}),'domain','2026-11-17');self.assertEqual(rows[0]['type'],'House and land package')
