import unittest
from twice_weekly.phone_page_data import provider_cols


class ProviderColsTest(unittest.TestCase):
    def test_newest_proplo_and_gap(self):
        items = [dict(provider='Proplo', observed_on='2026-12-01', summary=dict(low=800000, mid=900000, high=1000000), status='DATED_MODEL_NOT_SALE'),
                 dict(provider='Proplo', observed_on='2026-12-13', summary=dict(low=910000, mid=1010000, high=1135000), status='DATED_MODEL_NOT_SALE'),
                 dict(provider='Proplo', observed_on='2026-12-14', summary='failed', status='FAILED_RETAIN_PRIOR'),
                 dict(provider='DropBee', observed_on='2026-12-13', summary='note', status='DATED_GUIDED_PRICE_HISTORY_NOT_CURRENT_GUIDE')]
        out = provider_cols(items, 880000, '39 Shepherd Street')
        self.assertEqual(out['pv'], [['DB', '2026-12-13', 'note'], ['PL', '2026-12-13', [910, 1010, 1135]]])
        self.assertEqual(out['pvw'], 14.8)
        self.assertEqual(out['pvf'], 0)

    def test_unit_flag_and_empty(self):
        items = [dict(provider='Proplo', observed_on='2026-12-13', summary=dict(low=985000, mid=1095000, high=1230000), status='DATED_MODEL_NOT_SALE')]
        self.assertEqual(provider_cols(items, 685000, '5/66 Barry Street')['pvf'], 1)
        self.assertEqual(provider_cols([], 685000, '5/66 Barry Street'), dict(pv=None, pvw=None, pvf=None))


if __name__ == '__main__':
    unittest.main()
