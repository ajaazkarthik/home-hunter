import unittest
from housing_review import fresh
from twice_weekly.framework_bridge import proplo_todo


class FreshTest(unittest.TestCase):
    def test_window(self):
        self.assertTrue(fresh('2026-12-01', 30, '2026-12-13'))
        self.assertTrue(fresh('2026-11-13', 30, '2026-12-13'))
        self.assertFalse(fresh('2026-11-12', 30, '2026-12-13'))
        self.assertFalse(fresh('2026-12-14', 30, '2026-12-13'))
        self.assertFalse(fresh('', 30, '2026-12-13'))


class ProploTodoTest(unittest.TestCase):
    def test_houses_only_uncached(self):
        keep = [dict(address='39 Shepherd Street, Colyton', property_type='House', price_high=880000),
                dict(address='5/66 Barry Street, Cambridge Park', property_type='Townhouse', price_high=685000),
                dict(address='7 Oak Road, Colyton', property_type='House', price_high=900000),
                dict(address='9 Elm Road, Colyton', property_type='House', price_low=950000, price_high=1050000),
                dict(address='2 Fig Lane, Nowhere', property_type='House', price_high=800000),
                dict(address='4 Ash Street, Colyton', url_type='house', property_type='Villa', price_high=800000)]
        out = proplo_todo(keep, {'39 shepherd st colyton'}, {'colyton': '2760'})
        self.assertEqual(out, [('7 Oak Road', 'Colyton', '2760')])


if __name__ == '__main__':
    unittest.main()
