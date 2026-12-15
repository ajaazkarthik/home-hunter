import unittest
from school_metrics import standard_score,stage_text,STANDARD_ID
def row(year,grade,domain,score,mean):
 return dict(year=year,grade=grade,domain=domain,score=score,nsw_mean=mean,source='test')
class SchoolStandard(unittest.TestCase):
 def test_equal_weight(self):
  s=standard_score({'naplan':[row(2025,5,'reading',550,500),row(2025,5,'numeracy',450,500)]},'primary')
  self.assertEqual((s['score'],s['year'],s['grade'],s['standard_id']),(100,2025,5,STANDARD_ID))
 def test_no_mix(self):
  s=standard_score({'naplan':[row(2025,5,'reading',550,500),row(2026,5,'numeracy',550,500)]},'primary')
  self.assertIsNone(s['score'])
 def test_latest_complete(self):
  s=standard_score({'naplan':[row(2025,9,'reading',550,500),row(2025,9,'numeracy',550,500),row(2026,9,'reading',600,500)]},'secondary')
  self.assertEqual((s['score'],s['year']),(110,2025))
 def test_conflict(self):
  s=standard_score({'naplan':[row(2025,5,'reading',550,500),row(2025,5,'reading',600,500),row(2025,5,'numeracy',550,500)]},'primary')
  self.assertIsNone(s['score'])
 def test_no_substitution(self):
  self.assertIsNone(standard_score({'icsea':1200,'proficiency':[{'strong_pct':99}]},'primary')['score'])
 def test_senior(self):
  self.assertEqual(standard_score({'subtype':'Year 11 to Year 12'},'secondary')['status'],'NOT_APPLICABLE_SENIOR_CAMPUS')
 def test_missing_text(self):
  self.assertIn('N/A',stage_text({'primary':[{'name':'Test','basis':'test','standard_score':standard_score({},'primary'),'icsea':1100}]},'primary'))
