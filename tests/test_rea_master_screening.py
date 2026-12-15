"""Regression checks for the owner-selected Nov24 REA master inventory.

Runs on saved source evidence; no portal/API calls and no modifications to REA.
"""
import csv,json,pathlib,unittest,importlib.util
ROOT=pathlib.Path(__file__).resolve().parents[1]
class REAMasterScreeningTest(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.s=json.loads((ROOT/'data/rea_master_screening_summary_current.json').read_text())
  cls.master=json.loads((ROOT/'data/rea_master_screening_current.json').read_text())
  cls.p=json.loads((ROOT/'data/rea_master_owner_policy_20261124.json').read_text())
  cls.byaddr={x['address'].lower():x for x in cls.master['records']}
 def test_unique_rows_and_ids(self):
  ids=[x['rea_id'] for x in self.master['records']]
  self.assertEqual(len(ids),2967)
  self.assertEqual(len(ids),len(set(ids)))
 def test_policy_three_distinct_categories(self):
  self.assertEqual(self.p['type_policies']['house']['cap'],950000)
  self.assertEqual(self.p['type_policies']['house']['construction_year_min'],1996)
  self.assertEqual(self.p['type_policies']['house']['journey_minutes_each_way'],90)
  self.assertEqual(self.p['type_policies']['townhouse']['cap'],850000)
  self.assertEqual(self.p['type_policies']['townhouse']['journey_minutes_each_way'],60)
  self.assertEqual(self.p['type_policies']['apartment']['cap'],800000)
  self.assertEqual(self.p['type_policies']['apartment']['journey_minutes_each_way'],30)
 def test_source_integrity_manifest(self):
  refs=[x for x in self.master['manifest']['source_files'] if x['path'] in ('data/rea_house_950k_three_regions_raw_20261124.json','data/rea_townhouses_850k_apartments_800k_ALL_20261124.json')]
  self.assertEqual(len(refs),2)
  self.assertTrue(all(x['exists'] and x['sha256'] and len(x['sha256'])==64 for x in refs))
 def test_status_partitions(self):
  self.assertEqual(self.s['overall']['basically_progressable_uncleared'],sum(x['screening_result']=='RESEARCH_CANDIDATE_UNCLEARED' for x in self.master['records']))
  self.assertEqual(sum(c['input_source_listings'] for c in self.s['categories'].values()),2967)
  for x in self.s['categories'].values():
   self.assertEqual(x['input_source_listings'],x['hard_basic_screen_can_progress']+x['hold_for_more_price_or_condition']+x['excluded_by_basic_filter_or_inactive'])
 def test_no_purchase_clearances(self):
  self.assertEqual(self.s['overall']['purchase_ready'],0)
  self.assertTrue(all(c['purchase_ready']==0 and c['actual_door_to_door_peak_commute_verified']==0 for c in self.s['categories'].values()))
 def test_known_source_specific_conflicts_are_held(self):
  for prefix in ['58 karuah street,','72 kippax avenue,','28 bandicoot drive,','5 stephen street,','20/1 reid avenue,']:
   matches=[x for address,x in self.byaddr.items() if address.startswith(prefix)]
   self.assertEqual(len(matches),1,prefix)
   self.assertEqual(matches[0]['screening_result'],'FILTER_HOLD_PRICE_CONDITION_OR_TITLE',prefix)
 def test_mapped_risk_never_legal_clearance(self):
  for x in self.master['records']:
   if x['hazard_evidence']:
    self.assertTrue(x['hazard_evidence']['point_only_not_legal_clearance'])
 def test_csv_complete(self):
  with (ROOT/'data/rea_master_screening_20261124.csv').open(newline='') as f:self.assertEqual(sum(1 for _ in csv.DictReader(f)),2967)
 def test_open_ended_or_auction_holds(self):
  for x in self.master['records']:
   if x['price']['auction_guide'] and x['screening_result']=='RESEARCH_CANDIDATE_UNCLEARED':
    self.fail('Auction guide unqualified as normal priced lead: '+x['address'])
 def test_no_suburb_commute_inheritance(self):
  addresses=[x['address'] for x in self.master['records'] if x['commute_evidence']['status'].startswith('WITHIN_PLANNED_')]
  self.assertEqual(len(addresses),self.s['overall']['exact_commute_planned_within'])
  self.assertTrue(all(x['commute_evidence']['scope']!='Suburb centroid alone' for x in self.master['records']))
if __name__=='__main__':unittest.main()
