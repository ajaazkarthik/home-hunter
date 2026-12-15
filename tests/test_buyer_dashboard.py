import datetime,sqlite3,unittest
from buyer_dashboard import address_parts,region,yoy,previous
class BuyerDashboardTests(unittest.TestCase):
 def test_address_identity(self):
  self.assertEqual(address_parts("12A Cunningham Crescent, Blacktown NSW 2148"),("12a","cunningham cres"))
  self.assertIsNone(address_parts("12/13 Wilson Street, St Marys NSW 2760"))
 def test_yoy_equal_period_and_sample(self):
  c=sqlite3.connect(":memory:");c.execute("create table sales(suburb,price,is_ordinary_sale,nature_code,strata_plan_marker,parcels_in_sale,settlement_date)")
  for yr,price in [(2025,800000),(2026,880000)]:
   for i in range(10):c.execute("insert into sales values (?,?,?,?,?,?,?)",("Test",price,1,"R",0,1,str(yr)+"-04-01"))
   c.execute("insert into sales values (?,?,?,?,?,?,?)",("Test",5000000,1,"R",0,1,str(yr)+"-12-31"))
  d,n,m,_,_=yoy(c,"Test",datetime.date(2026,11,15))
  self.assertAlmostEqual(d,10);self.assertEqual((n,m),(10,10))
  self.assertIsNone(yoy(c,"Missing",datetime.date(2026,11,15))[0]);c.close()
 def test_act_distinct(self):
  self.assertEqual(region("Canberra","ACT"),"Canberra / ACT")
