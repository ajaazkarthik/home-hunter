import sqlite3,unittest,json
from dropbee_guided_timeline import parse_timeline
from price_movement import assess,provider_timeline_counts
from free_provider_review import owner_price_history,GUIDED_PRICE_STATUS
T="""15 Private Circuit, Jordan Springs NSW 2747
Price history
27/10/26
27/10/2026
Listed
Price
$1.099M
04/11/2026
Drop
Price
$999K
Drop
-$100K/9.1%
29/11/2026
Drop
Price
$949K
Drop
-$50K/5.0%
About this home
More price drops"""
A='15 Private Circuit, Jordan Springs'
class GuidedTimelineTest(unittest.TestCase):
 def test_exact_history(self):
  ev=parse_timeline(T,A)
  self.assertEqual([r['price'] for r in ev],[1099000,999000,949000])
  p=assess(dict(campaigns=[]),dict(price_history=ev))
  self.assertEqual(p['provider_timeline_counts']['cut_count'],2)
  self.assertEqual(p['pre_cutoff_provider']['cut_count'],1)
  self.assertEqual(p['negotiation_reduction_signal']['status'],'REPEATED_CUTS_OBSERVED')
 def test_small_cut_and_relist(self):
  t='''2 Lee Street, Seven Hills NSW 2147
Price history
23/04/2026
Listed
Price
$1.25M
26/04/2026
Drop
Price
$1.2M
Drop
-$50K/4.0%
03/08/2026
Withdrawn
Days on market
102d
06/11/2026
Relisted
Price
$910K
28/11/2026
Drop
Price
$900K
Drop
-$10K/1.1%
About this home'''
  ev=parse_timeline(t,'2 Lee Street, Seven Hills')
  self.assertEqual(ev[-1]['change'],-10000)
  self.assertEqual(ev[-2]['relist_change'],-290000)
  self.assertEqual(provider_timeline_counts(dict(price_history=ev))['cut_count'],2)
 def test_rental_page_without_about_boundary(self):
  t='4/41 Patricia Street, Blacktown NSW 2148\nPrice history\n04/12/2026\nListed\nPrice\n$620/w\nAdvertisement\nMore price drops in Blacktown NSW 2148'
  with self.assertRaisesRegex(ValueError,'rental timeline'):parse_timeline(t,'4/41 Patricia Street, Blacktown')
 def test_rental_in_related_section_is_not_target_rental(self):
  self.assertEqual(len(parse_timeline(T+'\nPrice\n$620/w',A)),3)
 def test_unqualified_boundary_still_rejected(self):
  with self.assertRaisesRegex(ValueError,'timeline boundary not found'):parse_timeline(T.replace('About this home','Advertisement'),A)
 def test_wrong_address(self):
  with self.assertRaises(ValueError):parse_timeline(T,'16 Private Circuit, Jordan Springs')
 def test_bad_amount(self):
  with self.assertRaises(ValueError):parse_timeline(T.replace('-$50K/5.0%','-$40K/5.0%'),A)
 def test_undated_is_unknown(self):
  self.assertIsNone(provider_timeline_counts(dict(reported_movement_badge='2X'))['cut_count'])
 def test_no_addition_of_overlapping_counts(self):
  ev=parse_timeline(T,A)
  d={'campaigns':[{'listing_id':'x','observations':[dict(seen_at='2026-11-24T00:00:00+11:00',price_low=999000,price_high=999000),dict(seen_at='2026-12-01T00:00:00+11:00',price_low=949000,price_high=949000)]}]}
  r=assess(d,dict(price_history=ev))
  self.assertEqual(r['negotiation_reduction_signal']['local_cut_count'],1)
  self.assertEqual(r['negotiation_reduction_signal']['provider_cut_count'],2)
 def test_richer_timeline_wins(self):
  c=sqlite3.connect(':memory:')
  c.execute('create table monitor_supplementary_provider_evidence(dwelling_key,provider,observed_on,status,payload)')
  for day,h in [('2026-12-13',parse_timeline(T,A)),('2026-12-14',[])]:
   c.execute('insert into monitor_supplementary_provider_evidence values(?,?,?,?,?)',('k','DropBee',day,GUIDED_PRICE_STATUS,json.dumps(dict(matched_address=A,summary=dict(price_history=h)))))
  self.assertEqual(len(owner_price_history(c)['k']['summary']['price_history']),3)
