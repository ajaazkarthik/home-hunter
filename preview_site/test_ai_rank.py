import json,re,unittest
import server as A,ai_rank as AI,ai_packets as P,glance as G,negotiate as N
class AiRankTests(unittest.TestCase):
 def setUp(self):self.rows=A.data()[0];self.X=AI.picks(A)
 def test_picks_are_real_unique_and_explained(self):
  self.assertGreaterEqual(len(self.X),10);self.assertEqual(len({p['key'] for _,p,_,_ in self.X}),len(self.X))
  for _,p,r,s in self.X:
   for k in('why','worry','check'):self.assertGreater(len(p[k]),20,p['address'])
   if s=='same':self.assertLessEqual(r['hi'] or r['lo'],N.D['limit']);self.assertIn(r['g'],P.GROUPS);self.assertFalse(r['auction'])
 def test_a_changed_price_or_sale_is_flagged(self):
  _,p,r,_=next(x for x in self.X if x[3]=='same')
  self.assertEqual(AI.state(p,{**r,'hi':r['hi']+10000}),'changed');self.assertEqual(AI.state(p,{**r,'g':'Under offer'}),'gone');self.assertEqual(AI.state(p,None),'gone')
 def test_program_rank_is_untouched_and_hidden_from_the_ai(self):
  before=[(r['_key'],r['g'],r['rank']) for r in self.rows];AI.page(A);G.home(A);self.assertEqual(before,[(r['_key'],r['g'],r['rank']) for r in A.data()[0]])
  r=next(r for r in self.rows if r['g']=='House' and r['rank']==1);s=P.line(r)
  self.assertNotRegex(s,r'\bH1\b|score|points|rank')
 def test_pages_show_both_rankings(self):
  h=AI.page(A);self.assertIn('Program’s rank',h);self.assertIn('does not update by itself',h);self.assertNotIn('style=',h)
  self.assertIn('AI recommended',A.landing({}));self.assertIn('AI recommended for you',G.home(A));self.assertIn('top houses',G.home(A))
  self.assertIn('AI recommendation: pick 1',A.detail(self.X[0][1]['key'],'t'))
 def test_stamp_duty_matches_the_shared_rule(self):
  self.assertIn('No stamp duty',AI.tax({'lo':740000,'hi':800000}));self.assertIn('$33,000',AI.tax({'lo':970000,'hi':970000}))
 def test_missing_file_is_not_an_error(self):
  from unittest import mock
  from pathlib import Path
  with mock.patch.object(AI,'FILE',Path('/nonexistent')):self.assertIn('No AI review',AI.page(A));self.assertEqual(AI.top(A),'')
if __name__=='__main__':unittest.main()
