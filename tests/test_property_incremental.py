import unittest
from unittest.mock import patch
from property_incremental import gate,valid_address
from housing_sources import official_checks
CR={'nsw_rate_per_100k':1000,'suburbs':{'example':{'rate_per_100k':500}}}
def card(**kw):
 return dict(dict(address='12 Example Road, Example',suburb='Example',price_text='$850,000',beds=3,baths=1,cars=1),**kw)
class IncrementalTests(unittest.TestCase):
 def test_gate(self):
  self.assertEqual(gate(card(),CR)[0],'ELIGIBLE')
  self.assertEqual(gate(card(price_text='Contact agent'),CR)[0],'NO_NUMERIC_PRICE')
  self.assertEqual(gate(card(address='Address available on request, Example'),CR)[0],'NO_USABLE_ADDRESS')
  self.assertEqual(gate(card(address='12 TBA Proposed Road, Example'),CR)[0],'NO_USABLE_ADDRESS')
  self.assertEqual(gate(card(baths=0),CR)[0],'LAYOUT')
  self.assertEqual(gate(card(price_text='$1.1m'),CR)[0],'ABOVE_LOWER_GUIDE_CAP')
  self.assertEqual(gate(card(price_text='$950k - $1.1m'),CR)[0],'ELIGIBLE')
 def test_selective_check_reuses_point(self):
  with patch('nsw_official_parcels.query_dwelling',side_effect=AssertionError('parcel lookup not needed')),patch('hazard_rail.hazard',return_value={'flood':{'status':'NO INTERSECTION'},'bushfire':{'status':'NO INTERSECTION'}}) as h,patch('housing_sources._stations',side_effect=AssertionError('station lookup not needed')),patch('commute_official.load_api_key',side_effect=AssertionError('commute lookup not needed')):
   n=official_checks('12 Example Road, Example',fields=['flood'],cached_point={'lat':-33,'lon':151})
   self.assertEqual([x['check'] for x in n],['flood']);h.assert_called_once()
 def test_new_address_all_fields_attempt(self):
  with patch('nsw_official_parcels.query_dwelling',return_value={'verification':'NO_MATCH'}) as q:
   n=official_checks('12 Example Road, Example',fields=['parcel','flood','bushfire','commute','station'])
   self.assertEqual([x['check'] for x in n],['parcel']);q.assert_called_once()
