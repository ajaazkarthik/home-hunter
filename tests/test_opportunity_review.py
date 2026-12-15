import unittest
from opportunity_review import assess
class OpportunityTests(unittest.TestCase):
 def sample(self):
  return dict(category='house',guide={'upper_aud':900000,'lower_aud':850000,'upper_limit_known_from_ad':True,'raw':'$850k–$900k'},strict={'failed':[],'missing':[]},fields={'layout':{'value':[3,1,1]}},building_age={'status':'UNKNOWN'},market={'listing_text':1200,'crime':{'vs_nsw_pct':50},'property_size':{'land':{'m2':500}},'independent_market':{'valuation':{'median_aud':1000000}}},notes=[{'check':'crime_hotspots','source':'BOCSAR','date':'2026-12-07','summary':{str(i):{'mapped_density':[]} for i in range(11)}}],nearby_crime_hotspots={'status':'CHECKED','categories':[]},availability='For sale')
 def test_unknown_age_price_history_above_average_suburb_no_exclusion(self):
  q=assess(self.sample());self.assertEqual(q['lane'],'PRIORITY');self.assertEqual(q['price_verification_status'],'EARLIER_GUIDE_VERIFICATION_REQUIRED');self.assertIsNone(q['year'])
 def test_external_undated_not_claimed_cut(self):
  d=self.sample();d['external_guide_evidence']=[{'earlier_guide':'$999k','source':'public profile'}];q=assess(d);self.assertEqual(q['price_verification_status'],'EXTERNAL_GUIDE_RECONCILIATION_REQUIRED');self.assertEqual(q['price_history_status'],'INSUFFICIENT_HISTORY')
 def test_high_contours_conditional(self):
  d=self.sample();d['nearby_crime_hotspots']['categories']=['Theft'];self.assertEqual(assess(d)['lane'],'CONDITIONAL')
 def test_unverified_nearby_conditional(self):
  d=self.sample();d.pop('nearby_crime_hotspots');self.assertEqual(assess(d)['lane'],'CONDITIONAL')
 def test_known_older_conditional(self):
  d=self.sample();d['building_age']={'status':'REPORTED','year':1980};self.assertEqual(assess(d)['lane'],'CONDITIONAL')
 def test_age_conflict_not_assumed(self):
  d=self.sample();d['building_age']={'status':'CONFLICT','year':2024};self.assertIsNone(assess(d)['year'])
 def test_hold_preserved(self):
  d=self.sample();d['blockers']=['Material flood hold'];self.assertEqual(assess(d)['lane'],'HOLD')
 def test_auction_separate(self):
  d=self.sample();d['guide']['upper_limit_known_from_ad']=False;self.assertEqual(assess(d)['lane'],'WATCH')
 def test_knockdown_separate(self):
  d=self.sample();d['guide']['raw']='Knockdown';self.assertEqual(assess(d)['lane'],'WATCH')
 def test_actual_hard_failure(self):
  d=self.sample();d['strict']['failed']=['parking below minimum'];self.assertEqual(assess(d)['lane'],'OUTSIDE')
