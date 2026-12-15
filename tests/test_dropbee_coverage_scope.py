import unittest
from dropbee_coverage_resume import unchecked_targets
class CoverageScope(unittest.TestCase):
    def test_only_never_checked(self):
        states=['MATCHED_EXISTING','MATCHED_NEW_DATED_HISTORY','MATCHED_NEW_UNDATED_CARD','CHECKED_VISIBLE_PAGE_UNMATCHED','NOT_MATCHED_IN_REPORTED_SUBURB_CHECK','MATCH_REQUIRES_PRICE_VERIFICATION','NO_RECORDED_SUBURB_CHECK']
        g={'addresses':[{'status':s,'dwelling_key':str(i)} for i,s in enumerate(states)]}
        self.assertEqual(unchecked_targets(g),[g['addresses'][-1]])
    def test_no_repeat_after_checkpoint(self):
        a={'status':'NO_RECORDED_SUBURB_CHECK'}
        g={'addresses':[a]}
        self.assertEqual(unchecked_targets(g),[a])
        a['status']='CHECKED_VISIBLE_PAGE_UNMATCHED'
        self.assertEqual(unchecked_targets(g),[])
