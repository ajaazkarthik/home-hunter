import sqlite3,tempfile,unittest
from pathlib import Path
from unittest import mock
import server as A,mine as MY,evidence as EV,ai_packets as P,glance as G
class MineTests(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);f=Path(t.name)/'f.sqlite'
  c=sqlite3.connect(f);c.execute('create table feedback(id integer primary key,property_key text,address text,category text,note text,created_at text,resolved_at text,resolution text)');EV.init(c);c.commit();c.close()
  real=A.connect_feedback;import sys;m=mock.patch.object(P.site(),'connect_feedback',lambda:real(f));m.start();self.addCleanup(m.stop);n=mock.patch.object(MY.CL,'rows',lambda key=None:[]);n.start();self.addCleanup(n.stop);self.rr=A.data()[0];self.r=next(r for r in self.rr if r['g']=='Hold' and (r['hi'] or 9e9)<=1000000 and r['active'])
 def test_follow_and_stop(self):
  self.assertEqual(MY.keys(A),set());self.assertNotIn(self.r['_key'],{r['_key'] for r in P.pool(self.rr)})
  MY.follow(A,self.r,True);self.assertIn(self.r['a'].split(',')[0].lower(),MY.page(A).lower());self.assertIn('My homes (',G.home(A));self.assertIn(self.r['_key'],{r['_key'] for r in P.pool(self.rr)})
  MY.follow(A,self.r,False);self.assertEqual(MY.homes(A),[])
 def test_a_saved_contract_finding_puts_the_home_in_the_list_and_explains_the_hold(self):
  EV.add_finding(A,self.r,'Flood','hold','195','The land is in a flood planning area.');self.assertEqual([r['_key'] for r in MY.homes(A)],[self.r['_key']])
  h=A.detail(self.r['_key'],'t');self.assertIn('Why this home is on hold',h);self.assertIn('flood planning area. (contract page 195)',h);self.assertIn('Stop following',h)
 def test_every_held_home_has_a_reason_and_search_finds_it(self):
  for r in self.rr:
   if r['g']=='Hold':self.assertTrue(MY.why(A,r));self.assertIn(A.esc(A.propurl(r['_key'])),A.landing({'q':[r['a'].split(',')[0]]}))
   elif MY.HZ.holds(r):self.assertIn('Why this home is on hold',MY.panel(A,r))
   else:self.assertEqual(MY.panel(A,r),'')
if __name__=='__main__':unittest.main()
