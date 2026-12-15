import csv
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import zipfile

from housing_review import connect, reconcile
from housing_sources import EvidenceIndex
from listing_intake import listing_fields
from price_history import history, label_sale
from sale_archive import scan, parts, lot_key

ROOT=Path(__file__).resolve().parents[1]
EMPTY=dict(sales=[],status='No qualifying match')

class PriceHistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index=EvidenceIndex(ROOT)

    def history_for(self,address):
        key=self.index.key(address)
        return history(self.index,key,self.index.facts[key],EMPTY)

    def test_previous_and_new_guide(self):
        h=self.history_for('79 Sciberras Avenue, Schofields')
        self.assertEqual((h['change']['low'],h['change']['high']),(-50000,-100000))
        self.assertTrue(any(g['date']=='' and g['low']==990000 for g in h['guides']))

    def test_undated_old_guide_and_settled_sale(self):
        h=self.history_for('43 Cribbin Street, Marsden Park')
        self.assertEqual(h['latest_settlement']['amount'],884990)
        self.assertEqual(h['guide_minus_sale']['low'],-34990)
        self.assertTrue(any(s['low']==865000 and s['date']=='' for s in h['guides']))

    def test_conflicting_sale(self):
        h=self.history_for('1/3 Dutton Place, Glenmore Park')
        self.assertTrue(h['latest_sale_conflict'])
        self.assertEqual({s['amount'] for s in h['sales'] if s['date']=='2026-11-27'},{873000,840000})
        self.assertIsNone(h['guide_minus_sale'])

    def test_withheld(self):
        h=self.history_for('3/16-18 Mainsbridge Avenue, Liverpool')
        self.assertIsNone(h['latest_sale']['amount'])
        self.assertIn('currently withheld',label_sale(self.history_for('3/40 Highfield Road, Quakers Hill')))

    def test_sold_input(self):
        f=listing_fields(dict(address='9 Test Road, Example',availability='Sold on 7 Dec 2026',price='$870,000'))
        self.assertNotIn('price',f)
        self.assertEqual((f['sale_observation']['amount'],f['sale_observation']['date']),(870000,'2026-12-07'))
        f=listing_fields(dict(address='9 Test Road, Example',price='$850,000',sold_price_aud=725000,sale_date='2019'))
        self.assertEqual(f['price'],'$850,000');self.assertEqual(f['sale_observation']['date'],'2019')
        self.assertIsNone(listing_fields(dict(status='Sold',price='Contact agent'))['sale_observation']['amount'])

    def test_archive_exact_unit_and_market_flags(self):
        headers=['Property locality','Property house number','Property legal description','Property unit number','Property street name','Settlement date','Purchase price','Dealing number','Nature of property','Parcels in sale','Part interest flag','Date error flag','Non-market price flag','Property post code','Property ID','Contract date','% Interest of sale']
        base=['EXAMPLE','12','3/SP123','3','Sample St','2021-04-07','810000','ABC','R','1','False','False','False','2000','3','2021-02-04','']
        stream=io.StringIO();writer=csv.writer(stream);writer.writerow(headers);writer.writerow(base)
        for col,value in [('Property unit number','4'),('% Interest of sale','50'),('Non-market price flag','True'),('Parcels in sale','2')]:
            r=base.copy();r[headers.index(col)]=value;r[6]='999999';writer.writerow(r)
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:z.writestr('sales.csv',stream.getvalue())
        with zipfile.ZipFile(out) as z:
            result=scan(z,{'unit':dict(addresses=[parts('3/12 Sample Street, Example NSW 2000')],lot=''),
                           'building':dict(addresses=[parts('12 Sample Street, Example NSW 2000')],lot='')})
        self.assertEqual([r['amount'] for r in result['unit']['sales']],[810000])
        self.assertFalse(result['building']['sales'])
        self.assertEqual(lot_key('26//SP103417'),'26/SP103417')

    def test_future_observation_does_not_redate_first_guide(self):
        from unittest.mock import patch
        db=connect(':memory:')
        try:
            with patch('housing_review.lookup_sales',side_effect=lambda i,k,d:{a:EMPTY for a in k}):
                for day,g in [('2026-11-01','$850,000'),('2026-11-29','$820,000')]:
                    r=reconcile(EvidenceIndex(ROOT),[dict(address='3 Test St, Example',price=g,observed_on=day)],db,live=False)
                h=next(iter(r['dossiers'].values()))['price_history']
                self.assertEqual([(e['date'],e['low']) for e in h['guides']],[('2026-11-01',850000),('2026-11-29',820000)])
                self.assertEqual(h['change']['low'],-30000)
        finally:db.close()
