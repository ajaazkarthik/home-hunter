import unittest, re
import visuals as v
class Visuals(unittest.TestCase):
 def test_direction(self):
  self.assertIn('trend down',v.change(7.62));self.assertIn('−',v.change(7.62).replace('-','−'));self.assertIn('-7.62%',v.change(7.62))
  self.assertIn('trend up',v.change(-5.62));self.assertIn('+5.62%',v.change(-5.62))
  self.assertIn('trend flat',v.change(0));self.assertIn('trend unknown',v.change(None))
  self.assertEqual(v.net_counts([{'pct':3},{'pct':-2},{'pct':0},{'pct':None}]),{'down':1,'up':1,'flat':1,'unknown':1})
 def test_history(self):
  z=[['2026-11-01','listed',900000,950000,'archive'],['2026-11-05','drop',850000,900000,'archive'],['2026-11-06','rise',880000,900000,'archive'],['2026-11-07','first REA',890000,930000,'1'],['','end of ID',None,None,'1'],['2026-11-10','first REA',700000,750000,'2'],['2026-11-15','withheld',None,None,'2'],['2026-11-17','observed',800000,800000,'2']]
  h=v.history(z);self.assertEqual(h.count('guide-line stroke-down'),1);self.assertEqual(h.count('guide-line stroke-up'),1);self.assertIn('upper-guide',h)
 def test_missing(self):
  self.assertNotIn('<svg',v.history([]));self.assertNotIn('fill-down',v.diverging(None))
 def test_donut(self):
  a=v.donut([{'pct':3},{'pct':-2},{'pct':0},{'pct':None}]);self.assertEqual(a.count('<circle class="stroke-'),4)
if __name__=='__main__':unittest.main(verbosity=2)
