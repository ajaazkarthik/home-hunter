"""Sold check page reading (owner 16 Dec 2026, sample 2/16 Raupach St, Dean Park sold $688,000 on 15 Dec).
Run: python3 -m unittest twice_weekly.test_rea_sold (from the project folder)."""
import unittest
from twice_weekly.rea_sold import classify

SOLD = '\n\nMenu\n\nSold\nNSW\nDean Park\n2/16 Raupach Street\nResponse Walsh Sullivan\n2/16 Raupach Street, Dean Park, NSW 2761\n\nShare\n\nSaved\n3\n\n1\n\n1\n\n•\nDuplex/semi-detached\n\n$688,000\nSold on 15 Dec 2026\nProperty history\n'
WITHHELD = SOLD.replace('$688,000', 'Contact agent')
GONE = '\n\nMenu\n\nLooks like this page is off the market\nMaybe it\'s been moved, deleted, or there\'s been a mistake.\n(If numbers are your thing, the error code is 404.)\nAdvertise with us\n'
BUY = '\n\nMenu\n\nBuy\nNSW\nDean Park\n2/16 Raupach Street\n2/16 Raupach Street, Dean Park, NSW 2761\nUnder contract\n3\n1\n1\nContact agent\n'
OTHER = SOLD.replace('2/16 Raupach Street, Dean Park, NSW 2761', '9 Other Street, Dean Park, NSW 2761')


class ReadPage(unittest.TestCase):
    A = '2/16 Raupach Street, Dean Park'

    def test_sold_with_price(self):
        r = classify(SOLD, self.A)
        self.assertEqual((r['status'], r['price'], r['sold_date']), ('SOLD', 688000, '2026-12-15'))

    def test_sold_price_withheld(self):
        r = classify(WITHHELD, self.A)
        self.assertEqual((r['status'], r['price'], r['sold_date']), ('SOLD_PRICE_WITHHELD', None, '2026-12-15'))

    def test_removed_page_is_not_listed_never_sold(self):
        r = classify(GONE, self.A)
        self.assertEqual(r['status'], 'NOT_LISTED')
        self.assertIn('404', r['note'])

    def test_still_for_sale(self):
        r = classify(BUY, self.A)
        self.assertEqual(r['status'], 'STILL_LISTED')
        self.assertIn('under contract', r['note'])

    def test_sold_page_for_another_address_is_not_a_sale(self):
        self.assertEqual(classify(OTHER, self.A)['status'], 'UNCLEAR')


if __name__ == '__main__':
    unittest.main()
