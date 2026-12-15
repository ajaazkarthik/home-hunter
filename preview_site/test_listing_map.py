import unittest,collections,json
from html.parser import HTMLParser
from urllib.parse import urlsplit,parse_qs
import server,control_centre as cc,listing_movement_map as m
class Pins(HTMLParser):
 def __init__(self):super().__init__();self.items=[]
 def handle_starttag(self,t,attrs):
  a=dict(attrs)
  if 'realmap' in a.get('class','').split():self.items+=json.loads(a['data-points'])
class MapTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.rows,cls.state=m.load(cc)
 def test_counts(self):
  self.assertEqual(len(self.rows),258)
  self.assertEqual(len({r['key'] for r in self.rows}),258)
  self.assertEqual(collections.Counter(r['quality'] for r in self.rows),{'exact':190,'site':66,'unmapped':2})
  self.assertEqual(m.V.net_counts(self.rows),{'down':223,'up':18,'flat':16,'unknown':1})
 def test_pins(self):
  for q in ({},{'move':['down']},{'move':['up']},{'location':['exact']},{'type':['townhouse'],'min':['10']},{'status':['active'],'q':['Blacktown']}):
   rows=m.filtered(cc,self.rows,q);expected={r['key']:r for r in rows if r['xy']}
   p=Pins();p.feed(m.render(cc,q));self.assertEqual(len(p.items),len(expected))
   for a in p.items:
    k=parse_qs(urlsplit(a['u']).query)['key'][0];r=expected.pop(k);self.assertEqual(a['t'],r['address'])
    self.assertAlmostEqual(a['x'],r['xy'][0],5);self.assertAlmostEqual(a['y'],r['xy'][1],5)
    self.assertEqual(a['c'][0],'n' if not r['pct'] else 'g' if r['pct']>0 else 'r')
   self.assertFalse(expected)
 def test_colour(self):
  self.assertEqual(m.colour(25),m.GREENS[-1]);self.assertEqual(m.colour(-25),m.REDS[-1]);self.assertEqual(m.colour(2),m.GREENS[0]);self.assertEqual(m.colour(-2),m.REDS[0]);self.assertNotEqual(m.colour(None),m.colour(0))
if __name__=='__main__':unittest.main(verbosity=2)
