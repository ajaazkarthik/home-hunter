import unittest
from property_query import query,open_db
class Query(unittest.TestCase):
 def test_summary(self):
  q=query('summary');self.assertGreater(q['counts']['listings'],0)
 def test_suburb(self):
  r=query('suburb',suburb='Blacktown',kind='house');self.assertEqual(len(r['suburbs']),1)
 def test_sales(self):
  r=query('sales',suburb='Blacktown',days=90,limit=2);self.assertLessEqual(len(r['rows']),2);self.assertTrue(all(z['suburb']=='blacktown' for z in r['rows']))
 def test_opportunities(self):
  r=query('opportunities',max_price_aud=800000,min_reductions=2);self.assertTrue(all(z['upper_guide']<=800000 and z['current_cuts']>=2 for z in r['rows']))
 def test_property(self):
  r=query('property',address='5/66 Barry Street, Cambridge Park');self.assertTrue(r['assessment']);self.assertTrue(r['liquidity'])
 def test_registry(self):
  q=query('registered_sales',suburb='Blacktown',days=90,title_class='strata',limit=5);self.assertLessEqual(len(q['rows']),5);self.assertTrue(all(z['strata']==1 for z in q['rows']))
 def test_bad_args(self):
  for x,k in [('sales',{'limit':51}),('sales',{'kind':'unit'}),('summary',{'sql':'drop table listings'}),('registered_sales',{'suburb':'Blacktown','title_class':'townhouse'})]:
   with self.assertRaises(ValueError):query(x,**k)
 def test_read_only(self):
  import sqlite3
  with open_db() as c:
   with self.assertRaises(sqlite3.OperationalError):c.execute('create table forbidden_query_write(x)')
if __name__=='__main__':unittest.main()
