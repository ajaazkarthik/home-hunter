import unittest

import market_context


def dossier(address='12 Example Street, Quakers Hill NSW 2763', category='house', guides=None, notes=None):
    return dict(address=address, category=category, fields={}, notes=notes or [],
                guide=dict(lower_aud=800000, upper_aud=850000),
                price_history=dict(guides=guides or [], sales=[]))


class MarketContextTest(unittest.TestCase):
    def setUp(self):
        market_context._SALES = False          # no VG database in unit tests

    def test_days_on_market_prefers_rea_date_listed(self):
        facts = [dict(date='2026-12-13', full_card_text='DATE LISTED: 1 Dec 2026\nLovely home. Council rates $450 per quarter.')]
        m = market_context.build(dossier(), facts)
        self.assertEqual(m['days_on_market']['since'], '2026-12-01')
        self.assertEqual(m['days_on_market']['basis'], 'REA date listed')
        self.assertEqual(m['outgoings']['council_rates'], '$450 per quarter')

    def test_guide_drop_and_missing_fields_are_explicit(self):
        guides = [dict(date='2026-11-24', raw='$900,000', low=900000, high=900000),
                  dict(date='2026-12-13', raw='$850,000', low=850000, high=850000)]
        m = market_context.build(dossier(guides=guides), [dict(date='2026-12-13', full_card_text='')])
        self.assertEqual(m['guide_changes']['drop_pct'], 5.6)
        self.assertTrue(m['days_on_market']['basis'].startswith('at least'))
        missing = {x['field'] for x in m['missing']}
        self.assertTrue({'year built', 'nearest station', 'schools', 'suburb sales'} <= missing)

    def test_unit_number_is_compared_as_strata(self):
        m = market_context.build(dossier(address='9/177 Reservoir Road, Blacktown'), [dict(date='2026-12-13')])
        self.assertEqual(m['kind'], 'townhouse')
        self.assertTrue(m['strata_unit'])

    def test_station_note_is_used(self):
        notes = [dict(check='station', severity='evidence', date='2026-12-13',
                      summary=dict(station='Blacktown Station', straight_km=1.2, walk_minutes=16))]
        m = market_context.build(dossier(notes=notes), [dict(date='2026-12-13')])
        self.assertEqual(m['station']['station'], 'Blacktown Station')
        self.assertIn('Blacktown Station 1.2 km', market_context.summary_line(m))




class SuburbLevelTest(unittest.TestCase):
    """Owner rule (13 Dec): an intake step must not quietly drop priced listings that fit his limits."""

    def test_no_street_address_kept_with_suburb_checks(self):
        import housing_review
        rows = [dict(address='Address available on request, Parramatta', type='House', price='$700,000',
                     beds=3, bathrooms=1, parking=1, observed_on='2026-12-13', first_seen='2026-12-10T05:20:00')]
        result = [dict(number=1, key=None, disposition='unresolved', reason='Exact dwelling address required')]
        out = housing_review.suburb_level(None, rows, result)
        self.assertEqual(len(out), 1)
        x = out[0]
        fields = {m['field'] for m in x['market']['missing']}
        self.assertTrue({'flood', 'bushfire', 'nearest station', 'schools', 'own sale history'} <= fields)
        self.assertTrue(x['market']['suburb_travel']['minutes_one_way'] <= 90)
        self.assertEqual(x['owner_scope']['result'], 'WITHIN ON SUBURB-LEVEL CHECKS')
        self.assertEqual(x['market']['days_on_market']['since'], '2026-12-10')

    def test_unpriced_or_over_limit(self):
        import housing_review
        rows = [dict(address='Address available on request, Parramatta', type='House', price='Contact agent', beds=3, bathrooms=1, parking=1),
                dict(address='Address available on request, Parramatta', type='House', price='$1,200,000', beds=3, bathrooms=1, parking=1)]
        result = [dict(number=i, key=None, disposition='unresolved', reason='x') for i in (1, 2)]
        out = housing_review.suburb_level(None, rows, result)
        self.assertEqual(len(out), 1)          # no price shown: excluded, as the owner asked
        self.assertEqual(out[0]['owner_scope']['result'], 'OUTSIDE')


if __name__ == '__main__':
    unittest.main()
