import unittest,re,json
from html.parser import HTMLParser
from urllib.parse import urlsplit,parse_qs
import server,control_centre as cc,suburb_movements as sm,suburb_map as mp
class Pins(HTMLParser):
 def __init__(self):super().__init__();self.items=[]
 def handle_starttag(self,t,attrs):
  a=dict(attrs)
  if 'realmap' in a.get('class','').split():self.items+=json.loads(a['data-points'])
class MapTests(unittest.TestCase):
 def check(self,q):
  rows,s=sm.load(cc);kind=cc.get(q,'type','all');status=cc.get(q,'status','active')
  rr=[r for r in rows if (status=='all' or r['active']) and (kind=='all' or r['kind']==kind)]
  g=sm.grouped(rr);p=Pins();p.feed(sm.render(cc,q))
  selected=cc.get(q,'suburb')
  expected={k:z for k,z in g.items() if selected or (z['n']>=int(cc.get(q,'min','1')) and cc.get(q,'q').casefold() in k.casefold())}
  self.assertEqual(len(p.items),len(expected))
  for a in p.items:
   qs=parse_qs(urlsplit(a['u']).query);k=qs['suburb'][0];z=expected.pop(k)
   self.assertEqual(qs['type'][0],kind)
   self.assertEqual(a['c'],'g2' if z['down']>z['up'] else 'r2' if z['up']>z['down'] else 'none')
   self.assertEqual(a['s'],str(z['n'])+' homes tracked')
  self.assertFalse(expected)
 def test_all(self):self.check({})
 def test_filtered(self):self.check({'type':['townhouse'],'min':['3']})
 def test_search(self):self.check({'q':['Blacktown']})
 def test_selected(self):self.check({'suburb':['St Marys'],'type':['house']})
if __name__=='__main__':unittest.main(verbosity=2)
