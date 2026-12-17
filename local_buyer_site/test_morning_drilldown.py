"""Morning totals must lead to complete, exact-run evidence without a second click."""
import html,re,unittest
from unittest import mock
import server as A
import dailychanges as DC

class MorningDrilldown(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.rows,_,cls.tr=DC.compute(A,True)
  cls.latest=next(r for r in cls.rows if not r['base'])
  cls.detail=DC.morning_records(A,cls.latest)

 def test_counter_links_pin_the_same_run_and_open_each_section(self):
  L=self.latest
  tiles=html.unescape(DC.tiles(L,self.tr))
  for section,key in (('new','inside'),('cuts','cuts'),('sold','sold')):
   self.assertIn('href="'+DC.morning_url(L['run'],section)+'"',tiles)
   h=DC.page(A,{'run':[L['run']],'view':[section]})
   i=h.index(f'id="morning-{section}"')
   stop=h.find('</ol></section>',i)
   fragment=h[i:stop if stop>=0 else h.index('</section>',i)]
   self.assertNotIn('<details',fragment)
   self.assertIn(DC.full_when(L['run']),fragment)
   for other in set(DC.MORNING_VIEWS)-{section}:self.assertNotIn(f'id="morning-{other}"',h)
   if L.get(key) is not None:self.assertEqual(fragment.count('class="morning-entry"'),L[key])

 def test_cuts_equal_full_source_cohort_and_exact_lower_guide_math(self):
  L=self.latest;cuts=self.detail['cuts']
  self.assertEqual(len(cuts),L['cuts'])
  self.assertEqual(len({x['id'] for x in cuts}),len(cuts))
  for x in cuts:
   self.assertEqual(x['change'],DC.amount_change(x['low'],x['old_low']))
   if x['change']:
    self.assertAlmostEqual(x['change'][1],100*(x['low']-x['old_low'])/x['old_low'])
  if L['run'].startswith('2026-12-18'):
   expected={
    '151970228':(750000,770000,700000,730000,50000),
    '152540508':(949950,999950,900000,990000,49950),
    '153087356':(890000,890000,850000,890000,40000),
    '151254368':(970000,1000000,950000,980000,20000),
    '152921492':(939000,1029000,925000,950000,14000),
    '153075816':(1000000,1100000,990000,1050000,10000),
   }
   self.assertEqual({r['id']:(r['old_low'],r['old_high'],r['low'],r['high'],r['change'][0]) for r in cuts},expected)

 def test_sold_rows_present_undisclosed_and_dates_as_reported(self):
  L=self.latest
  for x in self.detail['sold']:
   h=DC.morning_entry(A,x,self.detail['site'],'sold')
   self.assertIn('REA sale date: '+DC.sale_day(x['sold_date']),h)
   self.assertIn('sold-check receipt '+DC.full_when(x['check_done']),h)
   self.assertIn('Sold verified on matching REA listing' if x['exact'] else 'reported',h)
   if x['url']:self.assertIn('REA '+x['id'],h)
   if x['status']=='SOLD_PRICE_WITHHELD':self.assertIn('Price undisclosed',h)
  if L['run'].startswith('2026-12-18'):
   self.assertEqual(sum(x['status']=='SOLD_PRICE_WITHHELD' for x in self.detail['sold']),1)
   self.assertEqual(len(self.detail['sold']),14)
   self.assertTrue(all(x['url'] and x['exact'] for x in self.detail['sold']))
   self.assertEqual(min(x['sold_date'] for x in self.detail['sold']),'2026-11-25')
   self.assertEqual(max(x['sold_date'] for x in self.detail['sold']),'2026-12-17')

 def test_new_survives_later_filter_and_missing_snapshot_row(self):
  L=self.latest
  with mock.patch.object(A,'data',return_value=([],{'current_search_run':L['run'],'inventory_review_id':L['review']})):
   detail=DC.morning_records(A,L)
   self.assertEqual(len(detail['new']),L['inside'])
   extra={**L,'inside':(L['inside'] or 0)+1}
   extra_view=DC.morning_records(A,extra)
  h=DC.morning_section(A,extra,extra_view,'new')
  self.assertEqual(h.count('class="morning-entry"'),extra['inside'])
  self.assertIn('Captured home details unavailable',h)
  self.assertIn('included in the saved count',h)
  if L['run'].startswith('2026-12-18'):
   self.assertEqual([x['id'] for x in detail['new']].count(None),0)
   self.assertEqual(len(detail['new']),3)

 def test_old_run_does_not_silently_switch_or_mix_the_latest(self):
  older=next(r for r in self.rows if not r['base'] and r is not self.latest)
  h=html.unescape(DC.page(A,{'run':[older['run']],'view':['cuts']}))
  self.assertIn(DC.morning_url(older['run'],'sold'),h)
  self.assertIn('Search: '+DC.full_when(older['run']),h)
  self.assertNotIn('Search: '+DC.full_when(self.latest['run']),h)
  self.assertNotIn('seven-day in-limits examples',h)
  error=DC.page(A,{'run':['bad-run'],'view':['cuts']})
  self.assertIn('No completed morning results',error)
  self.assertNotIn('id="morning-cuts"',error)

 def test_external_source_must_match_the_exact_listing_and_numeric_evidence(self):
  examples=['https://example.com/property-house-12345','https://realestate.com.au/property-house-54321','http://realestate.com.au/property-house-12345','https://realestate.com.au@example.com/property-house-12345']
  self.assertTrue(all(not DC.safe_rea(url,'12345') for url in examples))
  self.assertEqual(DC.safe_rea('https://www.realestate.com.au/property-house-12345?tracking=1','12345'),
                   'https://www.realestate.com.au/property-house-12345')
  self.assertEqual(DC.guide_span(890000,890000),'$890,000')
  self.assertEqual(DC.guide_span(850000,890000),'$850,000–$890,000')
  self.assertIsNone(DC.amount_change(850000,None))

