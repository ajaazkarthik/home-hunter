import unittest,re
from html.parser import HTMLParser
from urllib.parse import urlsplit,parse_qs
import server,control_centre as cc,suburb_movements as sm,suburb_map as mp
class Parser(HTMLParser):
 def __init__(self):super().__init__();self.markers=[]
 def handle_starttag(self,t,attrs):
  a=dict(attrs)
  if t=='a' and 'map-marker' in a.get('class','').split():self.markers.append(a)
class MapTests(unittest.TestCase):
 def check(self,q):
  rows,s=sm.load(cc);kind=cc.get(q,'type','all');status=cc.get(q,'status','active')
  rr=[r for r in rows if (status=='all' or r['active']) and (kind=='all' or r['kind']==kind)]
  g=sm.grouped(rr);p=Parser();p.feed(sm.render(cc,q))
  selected=cc.get(q,'suburb')
  expected={k:z for k,z in g.items() if selected or (z['n']>=int(cc.get(q,'min','1')) and cc.get(q,'q').casefold() in k.casefold())}
  self.assertEqual(len(p.markers),len(expected))
  for a in p.markers:
   qs=parse_qs(urlsplit(a['href']).query);k=qs['suburb'][0];z=expected.pop(k)
   self.assertEqual(qs['type'][0],kind)
   self.assertIn('down' if z['down']>z['up'] else 'up' if z['up']>z['down'] else 'flat',a['class'].split())
   self.assertIn(str(z['n'])+' tracked homes',a['aria-label'])
  self.assertFalse(expected)
 def test_all(self):self.check({})
 def test_filtered(self):self.check({'type':['townhouse'],'min':['3']})
 def test_search(self):self.check({'q':['Blacktown']})
 def test_selected(self):self.check({'suburb':['St Marys'],'type':['house']})
if __name__=='__main__':unittest.main(verbosity=2)
