import re
import unittest
import server as A
import ai_rank as AI


class RankPrefix(unittest.TestCase):
    def test_heading_comes_after_label_and_complete_numeric_rank(self):
        markup = AI.rank_heading(493, '<h3>Property</h3>')
        self.assertRegex(markup, r'<div class="ai-rank-heading"><span class="rank ai-rank-prefix" title="AI rank"><small>AI rank</small>493</span><h3>Property</h3>')
        self.assertNotIn('ai-rank-prefix', AI.rank_heading(None, 'Property'))

    def test_live_top_and_shortlist_keep_ratings_and_safety(self):
        for markup in (AI.toprows(A), AI.page(A)):
            card = re.search(r'<article class="home ai"><div class="ai-rank-heading">(.*?)</article>', markup).group(1)
            self.assertRegex(card, r'^<span class="rank ai-rank-prefix" title="AI rank"><small>AI rank</small>\d+</span><h[23]><a')
            self.assertLess(card.index('class="readiness '), card.index('AI rating</b>'))
            self.assertLess(card.index('AI rating</b>'), card.index('Program rating</b>'))
            if 'Program negotiation model' in card:
                self.assertLess(card.index('class="readiness '), card.index('Program negotiation model'))

    def test_current_register_and_archived_report(self):
        body = AI.page(A,register=True)
        self.assertRegex(body, r'<small>AI rank</small>\d{3}</span><div><a')
        saved = AI.RV.runs()
        if len(saved)>1:
            previous = saved[1]['id']
            for archived in (AI.page(A,run=previous), AI.page(A,run=previous,register=True)):
                self.assertNotIn('ai-rank-prefix', archived)

