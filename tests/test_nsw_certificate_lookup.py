import unittest
from unittest.mock import patch
from nsw_certificate_lookup import exact, lookup
class CertificateLookup(unittest.TestCase):
    def test_exact_address_and_postcode(self):
        a='4 Kilpatrick Street, Riverstone NSW 2765'
        self.assertTrue(exact(a,{'FullAddress':'4 KILPATRICK STREET RIVERSTONE 2765','Postcode':'2765'}))
        self.assertFalse(exact(a,{'FullAddress':'14 KILPATRICK STREET RIVERSTONE 2765','Postcode':'2765'}))
        self.assertFalse(exact(a,{'FullAddress':'4 KILPATRICK STREET RIVERSTONE 2766','Postcode':'2766'}))
    def test_reject_wrong_council(self):
        with patch('nsw_certificate_lookup.fetch',return_value={'PageNumber':1,'TotalCount':1,'TotalPages':1,'Application':[{'PlanningPortalApplicationNumber':'x','Council':{'CouncilName':'wrong'},'LodgementDate':'2024-01-02'}]}):
            with self.assertRaisesRegex(ValueError,'filter'):lookup('OC','Blacktown City Council',2024,['4 Kilpatrick Street, Riverstone NSW 2765'])
    def test_no_match_not_year(self):
        with patch('nsw_certificate_lookup.fetch',return_value={'PageNumber':1,'TotalCount':0,'TotalPages':0,'Application':[]}):
            r=lookup('OC','Blacktown City Council',2024,['4 Kilpatrick Street, Riverstone NSW 2765'])
            self.assertTrue(r['complete']);self.assertEqual(r['status'],'CERTIFICATE_RECORDS_NOT_BUILD_YEAR')
