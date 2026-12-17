import unittest
import sold_ai_history as H


class SoldAIHistory(unittest.TestCase):
    def setUp(self):
        self.sale=dict(dwelling_key='1 / 9 test road',listing_id='99',sold_date='2026-12-16')
        self.entry=dict(key=self.sale['dwelling_key'],fit='Strong',why='Aim for $850,000.')
        self.review='2026-12-15T12:00:00+11:00'
        self.report=dict(id='historic',search_run='2026-12-15T05:00:00+11:00',
                         made_at='2026-12-15T21:00:00+11:00',picks=[self.entry])

    def extract(self, ids=('99',)):
        return list(H.pre_sale_rows(self.report,self.sale,self.review,ids))

    def test_exact_archived_fit_and_no_unverified_target_or_rank(self):
        x,=self.extract()
        self.assertEqual((x['fit'],x['date'],x['lane']),('Strong','2026-12-15','picks'))
        self.assertIsNone(x['target'])
        self.assertIsNone(x['rank'])

    def test_same_local_day_even_with_prior_utc_date(self):
        self.report['made_at']='2026-12-15T14:00:00+00:00'
        self.assertEqual(self.extract(),[])

    def test_late_append_and_carried_verdict_do_not_prove_campaign(self):
        self.report['picks']=[]
        self.report['every']=[dict(self.entry,at='2026-12-15T20:00:00+11:00')]
        self.report['every_at']='2026-12-16T00:30:00+11:00'
        self.assertEqual(self.extract(),[])
        self.report['every_at']='2026-12-15T22:00:00+11:00'
        self.report['every'][0]['at']='2026-12-14T11:00:00+11:00'
        self.assertEqual(self.extract(),[])
        self.report['every'][0].update(at='2026-12-15T20:00:00+11:00',short_fit='Good',final_from='top pick, full reading')
        self.assertEqual(self.extract()[0]['fit'],'Good')

    def test_different_unit_waitlisted_relisting_and_ambiguous_ids(self):
        self.assertEqual(self.extract(('98',)),[])
        self.assertEqual(self.extract(('98','99')),[])
        self.entry['key']='2 / 9 test road'
        self.assertEqual(self.extract(),[])

    def test_inconsistent_timestamps(self):
        self.review='2026-12-15T04:00:00+11:00'
        self.assertEqual(self.extract(),[])

