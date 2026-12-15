import datetime as dt,sqlite3,unittest
import outcome_evidence_extension as e
from twice_weekly.sales import split_address
class Remaining(unittest.TestCase):
 def test_registry_stale(self):
  c=sqlite3.connect(':memory:');self.assertEqual(e.registry_only(c,'4 Dalray Street, Lalor Park','house',None,dt.date(2026,12,15),dt.date(2027,1,30),dt.date(2026,10,22))['status'],'REGISTRY_CACHE_BEFORE_CAPTURE')
 def test_registry_exact_separate(self):
  c=sqlite3.connect(':memory:');c.execute('create table sales(suburb,unit,house,street_base,street_type,contract,settlement,price,area,strata,legal,purpose)')
  u,h,(b,s),sub=split_address('4 Dalray Street, Lalor Park')
  c.execute('insert into sales values(?,?,?,?,?,?,?,?,?,?,?,?)',(sub,u,h,b,s,'2026-12-20','2027-01-20',800000,560,0,'DP217165','Residence'))
  q=e.registry_only(c,'4 Dalray Street, Lalor Park','house',None,dt.date(2026,12,15),dt.date(2027,1,30),dt.date(2026,12,31));self.assertEqual(q['status'],'REGISTERED_DWELLING_SALE_NOT_CAMPAIGN_CONFIRMED')
  self.assertEqual(len(q['candidates']),1)
  c.execute("update sales set contract='2026-12-15'")
  self.assertEqual(e.registry_only(c,'4 Dalray Street, Lalor Park','house',None,dt.date(2026,12,15),dt.date(2027,1,30),dt.date(2026,12,31))['candidates'],[])
 def test_event_explicit_identity_and_idempotent(self):
  c=sqlite3.connect(':memory:');c.execute('create table listings(listing_id,address)')
  c.executemany('insert into listings values(?,?)',[('123456789','4 Dalray Street, Lalor Park'),('123456790','4 Dalray Street, Lalor Park')])
  q=dict(address='4 Dalray Street, Lalor Park',listing_id='123456789',new_listing_id='123456790',status='RELISTED',observed_at='2026-12-14T09:00:00+11:00',reviewed=True,source='https://example.com/listing',evidence='Explicitly confirmed new campaign')
  self.assertEqual(e.import_events(c,[q]),1);self.assertEqual(e.import_events(c,[q]),0)
  with self.assertRaises(ValueError):e.import_events(c,[dict(q,new_listing_id='999999999')])
  with self.assertRaises(ValueError):e.import_events(c,[dict(q,reviewed=False)])
  with self.assertRaises(sqlite3.IntegrityError):c.execute('delete from monitor_verified_campaign_status')
if __name__=='__main__':unittest.main()
