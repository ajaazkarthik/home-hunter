"""The REA search asks REA to hide no-price listings (owner, 14 Dec 2026) and keeps his limits."""
import unittest
from twice_weekly import rea_search as rs


class SearchUrl(unittest.TestCase):
    def test_price_only_filter_and_limits(self):
        u = rs.search_url(['Blacktown'], 2)
        self.assertIn('misc=ex-no-display-price', u)
        self.assertIn('property-house-townhouse-with-3-bedrooms-between-0-1000000-', u)
        self.assertIn('numBaths=1', u)
        self.assertIn('numParkingSpaces=1', u)
        self.assertIn('/list-2?', u)


if __name__ == '__main__':
    unittest.main()
