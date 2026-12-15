import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from housing_review import ROOT, admit, connect, reconcile, render
from housing_sources import EvidenceIndex, today
from listing_facts import address_key, price_parse
from listing_intake import read_input, text_rows
from import_rea_alerts import parse_email
from condition_checks import document_pages

class HousingReview(unittest.TestCase):
    def setUp(self):
        self.db=connect(':memory:')
        self.addCleanup(self.db.close)

    def run_batch(self,rows,**kw):
        return reconcile(EvidenceIndex(ROOT),rows,self.db,live=kw.pop('live',False),**kw)

    def dossier(self,rows,**kw):
        return next(iter(self.run_batch(rows,**kw)['dossiers'].values()))

    def test_single_then_batch_same_decision(self):
        a=dict(address='1 Review Street, Example NSW 2000',type='Townhouse',price='$820,000',layout=[3,2,1])
        one=self.dossier([a])
        batch=self.run_batch([a,dict(url='https://www.realestate.com.au/buy/list-1'),a])
        self.assertEqual(batch['counts'],dict(matched=1,unresolved=1,duplicate=1))
        self.assertEqual(one['strict'],next(iter(batch['dossiers'].values()))['strict'])
        self.assertEqual(len(batch['inputs']),3)

    def test_conflicting_urls(self):
        u='https://www.realestate.com.au/property-house-nsw-example-123456789'
        r=self.run_batch([dict(address='4 Test Road, Example',url=u),dict(address='6 Test Road, Example',url=u)])
        self.assertEqual(r['counts'],dict(unresolved=2))

    def test_units_and_new_links(self):
        self.assertNotEqual(address_key('1/23 Sample St, Example'),address_key('12/3 Sample Street, Example'))
        self.assertNotEqual(address_key('4/1-2 Sample St, Example'),address_key('4/12 Sample St, Example'))
        u='https://www.domain.com.au/test-address-1234567890'
        r=self.run_batch([dict(url=u),dict(address='1/23 Sample Street, Example',url=u),dict(address='12/3 Sample Street, Example')])
        self.assertEqual(r['counts'],dict(new=2,duplicate=1))

    def test_price(self):
        self.assertEqual(price_parse('$950,000 - $1.02m')['amounts_aud'],[950000,1020000])
        for x in ('$850,000+', 'Offers over $850K','Auction guide $850,000','Contact agent'):
            self.assertFalse(price_parse(x)['upper_limit_known_from_ad'],x)

    def test_alert_keeps_incomplete_cards(self):
        def card(n,label,layout):
            return f'{label}\n[{n} Sample Street, Example 2000](https://example.invalid/{n})\n{layout}\n• Townhouse'
        rows=parse_email(dict(from_='user@email.realestate.com.au',subject='New to market',body='\n'.join(
            [card(1,'$810,000','3\n2\n1'),card(2,'Contact agent','3\n2\n1'),card(3,'$850k+','3\n2')])))
        self.assertEqual(len(rows),3);self.assertIsNone(rows[1]['guide_high']);self.assertIsNone(rows[2]['parking'])
        self.assertIsNone(rows[2]['guide_high'])

    def test_paste_batch(self):
        rows=read_input(ROOT/'data/rea_saved_collection_ui_copy_20261208_after_cleanup.txt')
        snapshot=read_input(ROOT/'data/rea_saved_collection_snapshot_20261208_after_cleanup.json')
        self.assertEqual([r['address'] for r in rows],[r['address'] for r in snapshot])
        self.assertEqual(len(text_rows('https://example.invalid/a https://example.invalid/b')),2)

    def test_known_property_holds(self):
        cases=[('49/47 Wentworth Avenue, Wentworthville','flood'),('43 Cribbin Street, Marsden Park','61.1'),
               ('13 Kellaway Street, Doonside','brick pier'),('https://www.realestate.com.au/property-house-nsw-kingswood-153068376','easement')]
        for item,phrase in cases:
            d=self.dossier(text_rows(item))
            self.assertIn(phrase,' '.join(d['blockers']))
            self.assertFalse(d['purchase_cleared'])

    def test_documented_issue_survives_negative_observation_and_lower_price(self):
        a='8 Review Street, Example'
        issue=dict(check='moisture',date='2026-11-18',status='documented issue',scope='dwelling',
                   source='Fixture inspection',reference='p4',summary='Water entry behind bathroom wall')
        self.dossier([dict(address=a,findings=[issue])])
        d=self.dossier([dict(address=a,price='$700k',findings=[dict(issue,status='scope-limited negative',summary='Dry at kitchen sink')])])
        self.assertIn('Water entry',' '.join(d['blockers']))
        self.assertIn('Dry at kitchen',str(d['notes']))

    def test_dispute_and_scan(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'minutes.txt'
            p.write_text('No visible mould in kitchen.\fTribunal dispute over balcony leaks.')
            d=self.dossier([dict(address='3 Review Road, Example')],document=[p],doc_date='2026-11-15',scope='scheme')
            self.assertEqual(d['blockers'],[])
            self.assertTrue(any(n['check']=='disputes' and 'p2:' in n['summary'] for n in d['notes']))
            self.assertIn('Evidence to review',str(d['checks']))

    def test_real_pdf(self):
        pages=document_pages(ROOT/'evidence/agent_documents/20261125/doonside-report.pdf')
        self.assertEqual(len(pages),40)
        self.assertIn('disengaged brick pier',pages[10].lower())
        self.assertIn('low moisture',pages[15].lower())

    def test_sold_new_guide_and_source_failure(self):
        a='5 Review Road, Example'
        self.dossier([dict(address=a,price='$780k',observed_on='2026-11-18')])
        self.dossier([dict(address=a,availability='Sold',price='$820k',observed_on='2026-11-20')])
        failed=dict(check='parcel',summary='Timeout',date=today(),source='Official fixture',severity='unavailable')
        with patch('housing_review.official_checks',return_value=[failed]):
            d=self.dossier([dict(address=a)],live=True)
        self.assertTrue(d['decision'].startswith('Inactive'));self.assertIn(failed,d['notes'])
        self.assertEqual(d['fields']['price']['date'],'2026-11-18')
        d=self.dossier([dict(address=a,availability='Active relisted',observed_on=today())])
        self.assertFalse(d['decision'].startswith('Inactive'))

    def test_html_and_no_silent_clearance(self):
        r=self.run_batch([dict(address='9 Review Road, Example',description='Ask about mould <script>')])
        h=render(r)
        self.assertIn('Mould, damp and water entry',h);self.assertNotIn('<script>',h)
        self.assertIn('Evidence needed',h)

    def test_scoped_rectification(self):
        a='10 Review Road, Example'
        issue=dict(check='structure',date='2026-11-18',status='documented issue',scope='dwelling',
                   source='Inspection',reference='p4',summary='Displaced pier')
        d=self.dossier([dict(address=a,findings=[issue])])
        original=next(n for n in d['notes'] if n.get('finding_id'))
        resolved=dict(issue,status='verified rectification',source='Independent engineer',reference='p2',
                      date='2026-12-01',summary='Pier repair reviewed',resolves=original['finding_id'])
        d=self.dossier([dict(address=a,findings=[resolved])])
        self.assertEqual(d['blockers'],[])
        self.assertIn('resolved history',str(d['notes']))
        self.assertEqual(self.dossier([dict(address=a)])['blockers'],[])
