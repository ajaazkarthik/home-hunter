import unittest
from unittest.mock import patch
import hazard_reconciliation as h
class Tests(unittest.TestCase):
 def dossier(self,status='NO INTERSECTION AT ADDRESS POINT — NOT CLEARED'):
  return {'notes':[{'check':'flood','summary':'contract flood planning YES','source':'contract','severity':'hold'},{'check':'flood','summary':{'status':status},'source':h.BASE+'/230','date':'2026-12-13'}],'blockers':['contract flood planning YES']}
 @patch('hazard_reconciliation.site.point',return_value={'xy':(151.,-33.),'scope':'building point'})
 def test_separate(self,p):
  z=h.resolve(self.dossier(),'x',{})['flood']
  self.assertEqual(z['code'],'N');self.assertEqual(z['other_evidence'][0]['severity'],'hold')
 @patch('hazard_reconciliation.site.point',return_value={'xy':(151.,-33.),'scope':'building point'})
 def test_conflict(self,p):
  z=h.resolve(self.dossier(),'x',{('x','flood'):{'point':[151.,-33.],'code':'H'}})['flood']
  self.assertEqual(z['code'],'H');self.assertTrue(z['conflict'])
 @patch('hazard_reconciliation.site.point',return_value=None)
 def test_unresolved(self,p):
  self.assertEqual(h.resolve(self.dossier(),'x',{})['flood']['code'],'R')
 @patch('hazard_reconciliation.query',return_value={'count':0})
 def test_batch_negative(self,q):
  f,z,r=h.batch('flood',[(151.,-33.),(150.,-34.)]);self.assertEqual(len(z),2);self.assertTrue(all(v['code']=='N' for v in z.values()))
 @patch('hazard_reconciliation.query',side_effect=ValueError('error'))
 def test_failure(self,q):
  f,z,r=h.batch('flood',[(151.,-33.),(150.,-34.)]);self.assertTrue(all(v['code']=='R' for v in z.values()))
if __name__=='__main__':unittest.main()
