import unittest
from price_movement import local_campaign,history_before_cutoff,assess
def obs(d,a,b=None,source='rea'):
    return dict(seen_at=d+'T00:00:00+11:00',price_low=a,price_high=a if b is None else b,source=source)
class PriceMovementTests(unittest.TestCase):
    def test_changes_and_duplicate(self):
        r=local_campaign([obs('2026-11-24',950000),obs('2026-11-25',900000),obs('2026-11-25',900000,source='another'),obs('2026-11-26',920000),obs('2026-11-27',850000)])
        self.assertEqual((r['cut_count'],r['rise_count']),(2,1))
    def test_mixed_range_and_withheld(self):
        r=local_campaign([obs('2026-11-24',800000,900000),obs('2026-11-25',810000,880000),obs('2026-11-26',None),obs('2026-11-27',780000)])
        self.assertEqual((r['mixed_range_count'],r['withheld_count'],r['cut_count']),(1,1,0))
    def test_same_timestamp_conflict(self):
        r=local_campaign([obs('2026-11-24',950000),obs('2026-11-25',900000),obs('2026-11-25',910000),obs('2026-11-26',850000)])
        self.assertEqual((r['conflicting_timestamps'],r['cut_count']),(1,0))
    def test_cutoff(self):
        r=history_before_cutoff(dict(price_history=[dict(date='2026-11-01',event='Listed',price=950000),dict(date='2026-11-20',event='Drop',price=900000),dict(date='2026-11-24',event='Drop',price=850000)]))
        self.assertEqual(r['cut_count'],1)
        self.assertEqual(history_before_cutoff(dict(first_listed_price=950000))['cut_count'],None)
    def test_campaigns_separate(self):
        d=dict(campaigns=[dict(listing_id='1',observations=[obs('2026-11-24',950000)]),dict(listing_id='2',observations=[obs('2026-11-25',800000)])])
        self.assertEqual(assess(d)['local_counts']['cut_count'],0)
