"""Verification for source-aware inspection readiness and distinct buyer signals."""
from datetime import datetime
from types import SimpleNamespace
import unittest
from unittest import mock
import server  # sets the configured project root for shared modules
import decision as D
import hazard as HZ


class DecisionTests(unittest.TestCase):
    at = datetime(2026, 12, 18, 8, tzinfo=D.SYDNEY)

    def row(self, **kw):
        self.A = SimpleNamespace(propurl=lambda k: '/property?key='+k, safe_listing=lambda r: '',
                                 badge=lambda r: 'H3', PR=SimpleNamespace(word=lambda r: 'Your rank 8'))
        r = dict(_key='abc', g='House', a='House Alpha', b=[3,2,1], t='house',
                 active=True, lo=840000, hi=870000, trip=67.5, data=[],
                 _capture='2026-12-18T05:20:25+11:00', _inspection='Inspection tomorrow 3:00 pm')
        return {**r, **kw}

    def facts(self, r, closing=None, findings=()):
        with mock.patch.object(D.SP, 'load', return_value={'close': {'abc': closing} if closing else {}}):
            return D.readiness(self.A, r, at=self.at, findings=findings)

    def test_dated_campaign_conflict_does_not_proclaim_sold_or_ready(self):
        r = self.row(_checks=['currently leased', 'check possession'])
        closed = self.facts(r, dict(day=self.at.date().replace(day=12), copied=self.at.date().replace(day=14)))
        self.assertEqual(closed.label, 'Verify first')
        self.assertFalse(closed.can_show_offer)
        self.assertIn('deadline passed', closed.reasons[0])
        self.assertIn('vacant possession', closed.reasons[1])
        self.assertIn('check current listing and lease status', closed.next.lower())
        self.assertNotIn('sold', ' '.join(closed.reasons).lower())

    def test_saved_contract_hold_takes_priority_for_rankable_house(self):
        r = self.row(data=[('Map screening','Flood no point hit · bushfire no point hit')])
        d = self.facts(r, findings=[dict(level='hold',topic='Drainage',pages='97',finding='Check stormwater permit')])
        self.assertIn('On hold', d.label)
        self.assertIn('Drainage (p. 97)', d.reasons[0])
        self.assertTrue(d.link.endswith('#hold'))
        self.assertFalse(d.can_show_offer)

    def test_seller_status_does_not_hide_a_saved_safety_hold(self):
        d = self.facts(self.row(g='Under offer'), findings=[dict(level='hold',topic='Possession',pages='4')])
        self.assertIn('On hold',d.label)
        self.assertIn('Possession',d.reasons[0])
        self.assertIn('under offer',d.reasons[1])
        self.assertFalse(d.can_show_offer)

    def test_unknown_and_partial_coverage_not_lot_clearance(self):
        for plan in HZ.C['part'][:1]:
            r = self.row(data=[('Mapped zoning at address point','R2 · '+plan+' · test'),
                               ('Map screening','Flood no point hit · bushfire no point hit')])
            d = self.facts(r)
            self.assertEqual(d.flood[0], 'unknown')
            self.assertEqual(d.flood[1], 'Part checked')
        r = self.row()
        self.assertEqual(self.facts(r).flood[0], 'unknown')

    def test_inspection_timestamp_read_relative_to_record_not_today(self):
        r = self.row()
        self.assertIn('Sat 19 Dec 3:00 pm', D.inspection(r,self.at))
        self.assertIn('recheck before travel', D.inspection(r,self.at))
        self.assertIn('has passed', D.inspection(r,self.at.replace(day=20)))
        self.assertIn('could not be dated', D.inspection({**r,'_inspection':'Auction tomorrow 3:00 pm'},self.at))
        self.assertIn('could not be dated',D.inspection({**r,'_inspection':'Inspection Tue 19 Dec 3:00 pm'},self.at))
        self.assertNotIn('3:00',D.inspection({**r,'_capture':None},self.at))

    def test_price_range_and_reported_fees_are_never_confused_with_scenarios(self):
        r=self.row(lo=799950,hi=839950,_costs={'annual':{
            'strata':{'amount':3198.32,'basis':'reported annual amount'},
            'council':{'amount':1261,'basis':'assumed'},
            'water':{'amount':None,'basis':'unverified'}}})
        self.assertEqual(D.guide(r),'$799,950–$839,950')
        self.assertIn('$39,950 above',D.goal(r))
        self.assertIn('Strata $3,198/yr', D.costs_text(r, all_charges=True))
        self.assertNotIn('$1,261',D.costs_text(r,all_charges=True))
        self.assertIn('Not confirmed: council, water, insurance', D.costs_text(r,all_charges=True))

    def test_return_keeps_filters_without_an_external_redirect(self):
        good='/buyers?group=House&q=rest+road&page=3'
        self.assertEqual(server.buyers_return(good),good)
        self.assertEqual(server.buyers_return('//example.invalid/buyers?group=House'),'/buyers')
        self.assertEqual(server.buyers_return('/schedules?group=House'),'/buyers')
        self.assertNotIn('csrf',server.buyers_return('/buyers?csrf=private'))

    def test_two_ratings_are_distinct_and_ai_is_visually_first(self):
        r=self.row(_program_score=30.6,prank=8)
        with mock.patch('ai_rank.brief',return_value=('AI pick 1 · Strong fit','','','')), mock.patch('ai_rank.airank',return_value='AI rank 1 of 493'):
            h=D.ratings(self.A,r,include_your=True)
        self.assertLess(h.index('AI rating'),h.index('Program rating'))
        self.assertIn('30.6 points',h)
        self.assertIn('preference order',h)

