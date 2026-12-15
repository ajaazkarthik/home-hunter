"""One test per bug from the December 2026 code review. Uses made-up data only and writes only to temporary folders."""
import contextlib, importlib.util, io, json, re, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import Mock, patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def location_pattern():
    # Read the pattern from source, because importing enrich.py needs the private data folder.
    line = next(l for l in (ROOT / 'twice_weekly/enrich.py').read_text().splitlines() if l.startswith("CONDITION['location']"))
    box = {'CONDITION': {}}
    exec(line, box)
    return box['CONDITION']['location'][1]


def total_of():
    text = (ROOT / 'twice_weekly/rea_search.py').read_text()
    box = {'re': re}
    exec(text[text.index('def total_of'):text.index('def db():')], box)
    return box['total_of']


class ReviewFixes(unittest.TestCase):
    def test_flooded_with_light_is_not_a_flood(self):
        p = location_pattern()
        for t in ('flooded with light', 'living areas flooded with natural light', 'flooded by north-facing sunlight', 'a flood of natural light', 'floodlit court', 'floodlights', 'natural light floods the lounge'):
            self.assertIsNone(re.search(p, t, re.I), t)
        for t in ('flood affected', 'flood zone', 'the street flooded in 2022', 'flood planning area', 'in a floodplain', 'bushfire prone', 'drainage easement'):
            self.assertIsNotNone(re.search(p, t, re.I), t)

    def test_current_status_is_kept(self):
        from legacy_listing_import import normalize
        def home(status): return normalize({'address': '1 Example Street, Blacktown NSW 2148', 'status': status, 'url': '/property-house-nsw-blacktown-1', 'price': '$800,000', 'bedrooms': 3, 'bathrooms': 1}, 'rea', '2026-12-15')
        self.assertIsNotNone(home('current'))
        for s in ('rented', 'for_rent', 'forRent', 'leased', 'sold', 'under offer'):
            self.assertIsNone(home(s), s)

    def test_120_properties_is_not_none(self):
        f = total_of()
        self.assertEqual(f('Showing 1 - 25 of 120 properties'), 120)
        self.assertIsNone(f('120 properties'))
        self.assertIsNone(f('1,200 properties'))
        self.assertEqual(f('0 properties'), 0)
        self.assertEqual(f('No exact matches'), 0)

    def test_unparsed_alert_is_tried_again(self):
        import import_rea_alerts as a
        good = '[Agent](https://x.example/a)\n\n$899,000\n\n[1 Example Street, Bardia 2565](https://x.example/b)\n\n3\n\n2\n\n2\n'
        mail = lambda i, body, sender='a@campaign.realestate.com.au': dict(id=i, from_=sender, subject='New to market: Alert', email_ts='2026-12-15', body=body)
        with tempfile.TemporaryDirectory() as d, patch.object(a, 'DATA', Path(d)), contextlib.redirect_stdout(io.StringIO()):
            read = lambda: json.loads((Path(d) / 'rea_saved_search_alerts_latest.json').read_text())
            a.merge([mail('1', 'new layout we cannot read'), mail('2', good), mail('3', 'x', 'someone@example.com')])
            self.assertEqual(read()['imported_email_ids'], ['2', '3'])
            self.assertEqual(read()['unparsed_alert_ids'], ['1'])
            a.merge([mail('1', good)])
            self.assertIn('1', read()['imported_email_ids'])
            self.assertEqual(read()['unparsed_alert_ids'], [])

    def test_failed_recheck_keeps_good_address(self):
        import nsw_official_parcels as n
        good = {'address': '1 Example Street', 'verification': 'ADDRESS_POINT_MATCHED__CADASTRE_PARCELS_FOUND', 'lat': -33.8}
        for bad in ('ERROR_NO_CADASTRE_CLAIM', 'ADDRESS_MISSING_OR_AMBIGUOUS'):
            r = n.keep_good(good, {'verification': bad, 'queried_on': 'today'})
            self.assertEqual((r['lat'], r['verification'], r['last_failed_recheck']['verification']), (-33.8, good['verification'], bad))
        self.assertEqual(n.keep_good(None, {'verification': 'ERROR_NO_CADASTRE_CLAIM'})['verification'], 'ERROR_NO_CADASTRE_CLAIM')
        newer = {**good, 'lat': -33.9}
        self.assertEqual(n.keep_good(good, newer), newer)

    def test_listing_text_cannot_leave_the_script(self):
        from listing_facts import script_json
        data = [{'address': '</script><script>alert(1)</script><!-- &  '}]
        out = script_json(data)
        for c in '<>& ':
            self.assertNotIn(c, out)
        self.assertEqual(json.loads(out), data)
        source = (ROOT / 'rea_master_report.py').read_text()
        self.assertEqual(source.count('script_json('), 2)
        self.assertNotIn('href="${r.url}"', source)

    def test_weekly_page_survives_missing_and_empty_files(self):
        import hunter
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            for text in (None, '', '\n'):
                f = p / 'x.json'
                if text is not None: f.write_text(text)
                self.assertEqual(hunter.read(f), {})
            f.write_text('{broken')
            with self.assertRaises(ValueError): hunter.read(f)
            (p / 'data').mkdir()
            (p / 'data/watchlist.csv').write_text(','.join(hunter.HEAD) + '\n' + ''.join(','.join({'address': f'{n} Example Street', 'beds': '3', 'guide_low': '800000', 'guide_high': '850000'}.get(h, '') for h in hunter.HEAD) + '\n' for n in (1, 2)))
            (p / 'config.json').write_text('{"budget_aud": 1000000, "suburbs": []}')
            (p / 'data/prepurchase_clearance_current.json').write_text('')
            with patch.multiple(hunter, R=p, D=p / 'data'), patch.dict(sys.modules, {'area_baseline': Mock()}), contextlib.redirect_stdout(io.StringIO()):
                hunter.report()
            page = (p / 'reports/latest.html').read_text()
            self.assertEqual(page.count('Cross-provider price-guide conflicts'), 1)
            self.assertEqual(page.count('<table'), page.count('</table>'))

    def test_building_the_feed_does_not_write(self):
        text = (ROOT / 'property_feed.py').read_text()
        body = text[text.index('def build():'):text.index('def render(')]
        self.assertNotRegex(body, r'write_text|write_bytes|to_csv|\.dump\(')


if __name__ == '__main__':
    unittest.main()
