import datetime
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from twice_weekly import strata_register as sr
from twice_weekly import brave_page


class StrataRegisterTest(unittest.TestCase):
    def test_parts_drop_unit_and_postcode(self):
        self.assertEqual(sr.parts('5/66 Barry Street, Cambridge Park NSW 2747'), ('66', None, 'BARRY STREET', 'CAMBRIDGE PARK'))
        self.assertEqual(sr.parts('2/59-61 Balmoral Street, Blacktown'), ('59', '61', 'BALMORAL STREET', 'BLACKTOWN'))
        self.assertEqual(sr.key('3/69a Barry Street, Cambridge Park'), '69A BARRY STREET CAMBRIDGE PARK')
        self.assertIsNone(sr.parts('Address available on request, Austral'))

    def test_strata_homes_only(self):
        self.assertTrue(sr.is_strata('6/81 Lalor Road, Quakers Hill', 'house'))
        self.assertTrue(sr.is_strata('6C Douglas Road, Blacktown', 'townhouse'))
        self.assertFalse(sr.is_strata('16 Tyler Street, Jordan Springs', 'house'))

    def test_cache_windows(self):
        today = datetime.date(2026, 12, 13)
        old = (today - datetime.timedelta(days=200)).isoformat()
        self.assertTrue(sr.fresh({'status': 'MATCHED', 'checked_on': old}, today))      # matches kept a year
        self.assertFalse(sr.fresh({'status': 'NO_MATCH', 'checked_on': old}, today))    # misses retried
        self.assertFalse(sr.fresh({'status': 'MATCHED'}, today))

    def test_market_field_from_cache_only(self):
        cache = {'records': {'66 BARRY STREET CAMBRIDGE PARK': {
            'status': 'MATCHED', 'plan': 'SP102393', 'registered': '2023-06-28', 'lots': 5, 'checked_on': '2026-12-13'}}}
        f = sr.market_field('5/66 Barry Street, Cambridge Park', 'townhouse', cache)
        self.assertEqual((f['plan'], f['registered'], f['lots']), ('SP102393', '2023-06-28', 5))
        self.assertIsNone(sr.market_field('39 Shepherd Street, Colyton', 'house', cache))

    def test_late_registration_flagged(self):
        self.assertEqual(sr.expected_year('SP87982'), 2013)   # registered 2026 in the register: flagged
        self.assertEqual(sr.expected_year('SP43917'), 1993)


class CollectionTabTest(unittest.TestCase):
    def test_present_tab_left_alone(self):
        with mock.patch.object(brave_page, 'collection_state', return_value='PRESENT https://www.realestate.com.au/collections/'), \
             mock.patch.object(brave_page.subprocess, 'run') as run:
            self.assertEqual(brave_page.ensure_collection_tab(), 'PRESENT')
            run.assert_not_called()

    def test_missing_tab_opened_in_personal_profile(self):
        states = iter(['MISSING', 'MISSING', 'PRESENT https://www.realestate.com.au/collections/'])
        with mock.patch.object(brave_page, 'collection_state', side_effect=lambda: next(states)), \
             mock.patch.object(brave_page.subprocess, 'run') as run, mock.patch('time.sleep'):
            self.assertEqual(brave_page.ensure_collection_tab(), 'OPENED')
            args = run.call_args_list[-1][0][0]
            self.assertIn('--profile-directory=Default', args)
            self.assertEqual(args[-1], brave_page.SAVED_COLLECTION)

    def test_sign_in_page_stops_the_run(self):
        with mock.patch.object(brave_page, 'collection_state', return_value='MISSING'), \
             mock.patch.object(brave_page.subprocess, 'run'), mock.patch('time.sleep'), \
             mock.patch('time.time', side_effect=[0, 0, 100]):
            with self.assertRaises(RuntimeError) as cm:
                brave_page.ensure_collection_tab(wait=45)
            self.assertIn('REA_SIGN_IN_NEEDED', str(cm.exception))


if __name__ == '__main__':
    unittest.main()
