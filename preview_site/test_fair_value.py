import unittest,datetime as dt
import fair_value as F
Z=lambda est,conf:dict(est=est,conf=conf)
class V(unittest.TestCase):
 def test_verdict(self):
  f=lambda lo,hi,c='Good':F.verdict(dict(lo=lo,hi=hi),Z(1000000,c))[1]
  self.assertEqual([f(850000,850000),f(950000,1000000),f(1200000,1200000),f(None,None),f(750000,750000,'Low'),f(1500000,1500000)],['Looks underpriced','Fair price','Looks overpriced','No asking price','Maybe low','Check details'])
 def test_low_confidence_has_no_colour(self):self.assertEqual(F.verdict(dict(lo=1,hi=1),Z(10,'Low'))[0],'none')
 def test_confidence(self):
  s=lambda v,n=4,k=2:dict(v=v,n=n,known=k)
  self.assertEqual([F.confidence(1,dict(own=s(0),site=s(.1)),0),F.confidence(1,dict(site=s(0)),0),F.confidence(0,dict(area=s(0)),0),F.confidence(0,dict(site=s(0),area=s(.4)),0)],['Good','Medium','Low','Low'])
if __name__=='__main__':unittest.main()
