import unittest,sys
from urllib.parse import urlencode
import server,control_centre as cc,suburb_movements as sm
class Suburbs(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.rows,cls.state=sm.load(cc)
  cls.active=[r for r in cls.rows if r['active']]
 def test_scope(self):
  self.assertEqual(len(self.rows),768);self.assertEqual(len(self.active),685)
  self.assertEqual(len({r['key'] for r in self.rows}),768)
  g=sm.grouped(self.active);self.assertEqual(sum(z['n'] for z in g.values()),685);self.assertEqual(len(g),165)
  self.assertEqual((g['Blacktown']['n'],g['Blacktown']['down'],g['Blacktown']['up']),(47,14,0))
  self.assertEqual((g['St Marys']['n'],g['St Marys']['down'],g['St Marys']['up']),(25,8,1))
  self.assertEqual(sum(z['down']+z['up']+z['flat']+z['unknown'] for z in g.values()),685)
 def test_render(self):
  h=sm.render(cc,{})
  self.assertEqual(h.count('class="suburb-tile '),165)
  self.assertIn('weekly-chart',h);self.assertIn('fill-down',h);self.assertIn('fill-up',h)
  for name in ('Blacktown','St Marys'):
   rows=[r for r in self.active if r['suburb']==name]
   h=sm.render(cc,{'suburb':[name]})
   self.assertEqual(h.count('class="property movement-card '),len(rows))
   h=sm.render(cc,{'suburb':[name],'type':['townhouse']})
   self.assertEqual(h.count('class="property movement-card '),sum(r['kind']=='townhouse' for r in rows))
 def test_filter(self):
  h=sm.render(cc,{'q':['Blacktown']});self.assertEqual(h.count('class="suburb-tile '),1)
  self.assertIn('Blacktown',h)
  h=sm.render(cc,{'min':['10']});self.assertEqual(h.count('class="suburb-tile '),sum(z['n']>=10 for z in sm.grouped(self.active).values()))
 def test_empty(self):
  h=sm.render(cc,{'suburb':['Not a suburb']});self.assertEqual(h.count('class="property movement-card '),0)
if __name__=='__main__':unittest.main(verbosity=2)
