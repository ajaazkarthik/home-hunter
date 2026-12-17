"""Review 2 (17 Dec) fixes 1-4 on the live data: phone-first home order, named rank boxes, AI verdict on Compare, held homes apart."""
import re,unittest
import server as A,glance as G,ai_rank as AI,sold as S
class Review2(unittest.TestCase):
 @classmethod
 def setUpClass(c):c.rr=A.data()[0];c.home=G.home(A)
 def test_home_order(self):
  ids=[i for i in('id="aitop"','id="warn"','id="mine"','id="progtop"','id="daily"','id="details"','id="market"') if i in self.home]
  self.assertEqual(ids,sorted(ids,key=self.home.find),'home page sections out of the phone-first order')
  self.assertLess(self.home.find('id="daily"'),self.home.find('class="scatter"'))
 def test_every_rank_box_is_named(self):
  for h in(self.home,AI.page(A,'t') or ''):
   for m in re.finditer(r'<span class="rank[^"]*"[^>]*>(.*?)</span>',h):
    inner=m.group(1)
    if re.fullmatch(r'[HT]?\d+',re.sub('<[^>]+>','',inner)):self.assertIn('<small>',inner+m.group(0),m.group(0))
 def test_compare_shows_ai_verdict(self):
  ks=[r['_key'] for r in self.rr if r['g'] in('House','Townhouse','Hold')][:3]
  _,h=None,S.compare(A,{'key':ks})
  self.assertLess(h.index('Asking guide'),h.index('AI rating'))
  self.assertLess(h.index('AI rating'),h.index('Program rating'))
  self.assertLess(h.index('Inspection'),h.index('Detailed side-by-side evidence'))
  for w in ('AI review','Preference order','Program negotiation scenario'):
   self.assertIn('<th scope="row">'+w+'</th>',h)
 def test_held_homes_apart_from_verdict_groups(self):
  d=AI.load(None,A);h=AI.everyone(A,d)
  hold={r['_key'] for r in self.rr if r['g']=='Hold'}&{p['key'] for p in d.get('every') or []}
  if not hold:self.skipTest('no home on hold in the latest report')
  self.assertIn('id="onhold"',h);head,tail=h.split('id="onhold"',1)
  for r in self.rr:
   if r['_key'] in hold:self.assertNotIn(A.propurl(r['_key']).replace('&','&amp;')+'"',head,r['a'])
  self.assertFalse(any(p['key'] in hold for p in d['picks']),'a home on hold is in the top AI places')
if __name__=='__main__':unittest.main()
