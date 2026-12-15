import unittest
from unittest.mock import patch
from free_provider_review import catalog, exact, propradar, mapview, Blocked, evidence, usage
from housing_review import ROOT, connect, reconcile, render
from housing_sources import EvidenceIndex

class FreeProviderReview(unittest.TestCase):
    def test_catalog_distinct_ids(self):
        rows=catalog()
        self.assertGreaterEqual(len(rows),19)
        self.assertEqual(len({r['id'] for r in rows}),len(rows))

    def test_exact_unit_postcode(self):
        self.assertTrue(exact('1/8 Bristol Road, Example NSW 2000','1/8 Bristol Road, EXAMPLE, NSW, 2000'))
        self.assertFalse(exact('1/8 Bristol Road, Example NSW 2000','11/8 Bristol Road, Example NSW 2000'))
        self.assertFalse(exact('1/8 Bristol Road, Example NSW 2000','1/8 Bristol Road, Example NSW 2001'))

    def test_missing_key_no_http(self):
        with patch.dict('os.environ',{},clear=True),patch('free_provider_review.urlopen') as network:
            with self.assertRaisesRegex(Blocked,'NEEDS_FREE_API_KEY'):
                usage('mapview')
            network.assert_not_called()

    def test_paid_tier_blocked(self):
        with patch('free_provider_review.api',return_value={'data':{'plan':{'code':'free','overage':True},'remaining':100}}):
            with self.assertRaisesRegex(Blocked,'FREE_NO_OVERAGE'):
                usage('mapview')

    def test_propradar_trial_never_calls_api(self):
        with patch('free_provider_review.api') as api:
            for action in (lambda: usage('propradar'), lambda: propradar('1/8 Bristol Road, Example NSW 2000')):
                with self.assertRaisesRegex(Blocked,'TIME_LIMITED_TRIAL_DISABLED_USE_BROWSER'):
                    action()
            api.assert_not_called()

    def test_mapview_mismatched_address_stops(self):
        with patch('free_provider_review.api',side_effect=[
            {'data':{'plan':{'code':'free','overage':False},'remaining':6}},
            {'data':[{'text':'2/8 Bristol Road, Example NSW 2000','placeId':'fixture'}]}]) as api:
            with self.assertRaisesRegex(Blocked,'EXACT_DWELLING'):
                mapview('1/8 Bristol Road, Example NSW 2000',-33.8,151.0)
            self.assertEqual(api.call_count,2)

    def test_mapview_mocked_free(self):
        a='1/8 Bristol Road, Example NSW 2000'
        with patch('free_provider_review.api',side_effect=[
            {'data':{'plan':{'code':'free','overage':False},'remaining':6}},
            {'data':[{'text':a,'placeId':'fixture'}]},
            {'data':{'hazards':[]}}]) as api:
            r=mapview(a,-33.8,151.0)
            self.assertEqual(api.call_count,3)
            self.assertIn('NOT_COUNCIL',r['status'])

    def test_real_saved_evidence_same_review(self):
        i=EvidenceIndex(ROOT)
        d=evidence(i)
        a='16 Tyler Street, Jordan Springs NSW 2747'
        self.assertEqual({r['provider'] for r in d[i.key(a)]},{'Knest AI','Proplo','PropRadar','Published property profile','NSW historical aerial imagery'})
        db=connect(':memory:')
        try:
            result=reconcile(i,[{'address':a}],db,live=False)
            row=next(iter(result['dossiers'].values()))
            self.assertFalse(row['purchase_cleared'])
            self.assertEqual({x['provider'] for x in row['free_provider_evidence']},{'Knest AI','Proplo','PropRadar','Published property profile','NSW historical aerial imagery'})
            page=render(result)
            self.assertIn('Supplementary free-provider evidence',page)
            self.assertIn('DATED_MODEL_NOT_SALE',page)
            self.assertIn('DATED_FULL_REPORT_NOT_CLEARANCE',page)
            self.assertIn('Noticeably overlooked backyard',page)
            self.assertIn('Free provider coverage and guided checks',page)
            self.assertIn('PropRadar',page)
            self.assertIn('MapView',page)
            self.assertIn('DATED_GUIDED_MODEL_NOT_SALE',page)
            for addr,provider in [('1/5 Tenby Street, Blacktown NSW 2148','DropBee'),('157 Bringelly Road, Kingswood NSW 2747','Property Rove')]:
                self.assertIn(provider,{r['provider'] for r in d[i.key(addr)]})
        finally:
            db.close()
