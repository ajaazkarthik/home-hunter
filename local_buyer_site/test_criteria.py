import unittest,tempfile,json,fcntl,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import search_criteria as C
import criteria_page as CP
import server,control_centre as cc
from twice_weekly.common import SEARCH
from twice_weekly.rea_search import search_url
import property_incremental as pi
class Criteria(unittest.TestCase):
 def test_defaults(self):
  self.assertEqual(C.read(),C.DEFAULT)
  last=json.loads((C.ROOT/'data/search_twice_weekly/search_latest.json').read_text())['filters'];last.setdefault('only_with_price',True)
  self.assertEqual({k:SEARCH[k] for k in C.KEYS},{k:last[k] for k in C.KEYS})
 def test_validate(self):
  for k,v in [('max_price',1000001),('min_beds',2),('max_commute_minutes',181),('crime_limit_multiple_of_nsw',float('nan')),('types',[]),('only_with_price','yes')]:
   with self.assertRaises(ValueError):C.validate(dict(C.DEFAULT,**{k:v}))
  self.assertEqual(C.validate(dict(C.DEFAULT,max_price=900000,types=['townhouse']))['max_price'],900000)
 def test_save(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'data/search_twice_weekly').mkdir(parents=True);(root/'backups').mkdir()
   path=root/'data/search_twice_weekly/search_criteria.json'
   with patch.multiple(C,ROOT=root,PATH=path):
    d=dict(C.DEFAULT,max_price=900000,min_beds=4,types=['townhouse'])
    with self.assertRaises(ValueError):C.save(d,C.digest(C.DEFAULT),'no')
    self.assertFalse(path.exists())
    with (root/'data/search_twice_weekly/.twice_weekly.lock').open('a') as f:
     fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
     with self.assertRaises(ValueError):C.save(d,C.digest(C.DEFAULT),'yes')
    self.assertIn('Saved',C.save(d,C.digest(C.DEFAULT),'yes'))
    self.assertEqual(C.read(),d)
    self.assertEqual(len(list((root/'backups/search_criteria_changes').glob('*.json'))),1)
    with self.assertRaises(ValueError):C.save(C.DEFAULT,C.digest(C.DEFAULT),'yes')
    self.assertIn('No changes',C.save(d,C.digest(d),'yes'))
    self.assertIn('Saved',C.save(C.DEFAULT,C.digest(d),'yes'))
    self.assertEqual(C.read(),C.DEFAULT)
 def test_consumer(self):
  d=dict(C.DEFAULT,max_price=900000,min_beds=4,min_baths=2,types=['townhouse'])
  with patch.dict(SEARCH,d):
   url=search_url(['Blacktown'],1)
   self.assertIn('property-townhouse-with-4-bedrooms-between-0-900000',url)
   self.assertIn('numBaths=2',url)
  cr={'nsw_rate_per_100k':100,'suburbs':{}}
  card=dict(address='1 Smith Street, Blacktown',price_text='$850,000',beds=3,baths=2,cars=1,suburb='Blacktown')
  self.assertEqual(pi.gate(card,cr,d)[0],'LAYOUT')
  card['beds']=4;card['price_text']='$950,000'
  self.assertEqual(pi.gate(card,cr,d)[0],'ABOVE_LOWER_GUIDE_CAP')
 def test_price_filter(self):
  from urllib.parse import urlsplit,parse_qs
  for enabled in (True,False):
   with patch.dict(SEARCH,only_with_price=enabled):
    self.assertEqual('ex-no-display-price' in parse_qs(urlsplit(search_url(['Blacktown'],1)).query).get('misc',[]),enabled)
   for text in ('Contact agent','Auction','Price on application',''):
    card=dict(address='1 Smith Street, Blacktown',price_text=text,beds=3,baths=1,cars=1,suburb='Blacktown')
    self.assertEqual(pi.gate(card,{'nsw_rate_per_100k':100,'suburbs':{}},dict(C.DEFAULT,only_with_price=enabled))[0],'NO_NUMERIC_PRICE')
  legacy={k:v for k,v in C.DEFAULT.items() if k!='only_with_price'}
  self.assertTrue(C.validate(legacy)['only_with_price'])
  vals={k:[str(C.DEFAULT[k])] for k in ('max_price','min_beds','min_baths','min_cars','max_commute_minutes','crime_limit_multiple_of_nsw')}
  vals['types']=['house','townhouse']
  self.assertFalse(CP.form_values(vals)['only_with_price'])
  self.assertTrue(CP.form_values(dict(vals,only_with_price=['yes']))['only_with_price'])
  self.assertIn('name="only_with_price" value="yes" checked',CP.render(cc,'test'))
 def test_ui(self):
  h=CP.render(cc,'test')
  self.assertIn('556 qualifying suburbs',h);self.assertIn('Candidate radius',h);self.assertIn('113',CP.render(cc,'test',q={'preview':['120']}));self.assertIn('Independent buyer recommendation policy',h);self.assertIn('Last completed collection',h)
  self.assertIn('/criteria',cc.schedules('test'))
if __name__=='__main__':unittest.main(verbosity=2)
