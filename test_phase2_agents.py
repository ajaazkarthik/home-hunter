import datetime as dt,sqlite3,unittest
from zoneinfo import ZoneInfo
import recommendation_outcome_agent as o
import recent_sales_agent as r
TZ=ZoneInfo('Australia/Sydney')
class Phase2(unittest.TestCase):
 def setUp(self):
  self.s=dict(campaigns=['123'],original_status='OBSERVED_FOR_SALE_UNCONFIRMED')
  self.start='2026-12-15T09:00:00+11:00'
  self.now=dt.datetime(2027,1,20,9,tzinfo=TZ)
 def evaluate(self,scope=(),obs=None,sales=()):
  return o.evaluate_one(self.s,self.start,scope,obs or {},sales,self.now)
 def test_disappearance_unknown(self):
  x=self.evaluate();self.assertEqual(x['status'],'UNOBSERVED_AFTER_CAPTURE');self.assertEqual(x['milestones']['30']['status'],'UNKNOWN_NO_QUALIFYING_OBSERVATION');self.assertEqual(x['milestones']['60']['status'],'NOT_DUE')
 def test_old_and_same_day_sale_not_outcome(self):
  self.assertIsNone(self.evaluate(sales=[dict(sold_date='2026-12-15',listing_id='123',price=800000)])['reported_sale'])
 def test_positive_status_and_relist_uncertainty(self):
  q=self.evaluate(scope=[('2026-12-20T09:00:00+11:00','UNDER_OFFER_OR_CONTRACT',['123']),('2027-01-15T09:00:00+11:00','OBSERVED_FOR_SALE_UNCONFIRMED',['123']),('2027-01-17T09:00:00+11:00','OBSERVED_FOR_SALE_UNCONFIRMED',['456'])])
  self.assertEqual(q['milestones']['30']['status'],'OBSERVED_FOR_SALE_UNCONFIRMED');self.assertEqual([e['type'] for e in q['status_events']],['UNDER_OFFER_OBSERVED','RETURNED_TO_FOR_SALE_OBSERVED','NEW_CAMPAIGN_ID_OBSERVED_NOT_CONFIRMED_RELIST'])
 def test_only_rea_changes_and_no_duplicate(self):
  def a(t,l,h,s='twice_weekly_search'):return dict(seen_at=t,price_low=l,price_high=h,source=s)
  x=a('2026-12-17T09:00:00+11:00',800000,820000)
  q=self.evaluate(obs={'123':[a('2026-12-14T09:00:00+11:00',820000,840000),x,x,a('2026-12-18T09:00:00+11:00',700000,750000,'dropbee')]})
  self.assertEqual(len(q['price_events']),1);self.assertEqual(q['price_events'][0]['type'],'CUT')
 def test_registered_outcome_separate(self):
  e=dict(sold_date='2026-12-22',listing_id='123',price=800000,registry_reconciliation=dict(contract_date='2026-12-21',settlement_date='2027-01-19',price_aud=800000))
  q=self.evaluate(sales=[e]);self.assertEqual(q['status'],'REGISTERED_SALE_EXACT_CAMPAIGN')
  e['registry_reconciliation']['contract_date']='2026-12-14'
  self.assertEqual(self.evaluate(sales=[e])['status'],'REPORTED_SOLD_EXACT_CAMPAIGN')
 def test_snapshot_immutable(self):
  c=sqlite3.connect(':memory:');c.executescript(o.SCHEMA);c.execute("insert into monitor_recommendation_snapshots values('a','b','c','d','e','f')")
  for sql in ["update monitor_recommendation_snapshots set payload='x'","delete from monitor_recommendation_snapshots"]:
   with self.assertRaises(sqlite3.IntegrityError):c.execute(sql)
 def test_registry_pending_and_exact_match(self):
  c=sqlite3.connect(':memory:');c.execute('create table sales(suburb,unit,house,street_base,street_type,contract,settlement,price,area,strata,legal,purpose)')
  s=dict(address='6 Brallos Street, Bardia',price=800000,kind='house',sold_date='2026-11-20',layout_verified=True,beds=3,baths=1,cars=1,source='REA',observed_on='2026-12-15')
  from twice_weekly.sales import split_address
  u,h,(b,st),sub=split_address(s['address'])
  self.assertEqual(r.registry_match(c,s,dt.date(2026,12,15))['status'],'PENDING_OR_NO_EXACT_MATCH')
  c.execute('insert into sales values(?,?,?,?,?,?,?,?,?,?,?,?)',(sub,u,h,b,st,'2026-11-19','2026-12-10',800000,330,0,'DP1','Residence'))
  z=r.registry_match(c,s,dt.date(2026,12,15));self.assertEqual(z['status'],'MATCHED_REGISTERED_TRANSACTION');self.assertEqual(r.qualify(s,z)['beds'],3)
  s['layout_conflict']=True;self.assertIsNone(r.qualify(s,z))
class Ownership(unittest.TestCase):
 def test_published_duty_examples(self):
  import ownership_budget_scenarios as b
  for p,v in [(800000,0),(850000,9796.75),(900000,19593.5),(950000,29390.25),(990000,37227.65),(1000000,39187)]:self.assertEqual(b.duty(p)['conditional_first_home_aud'],v)
 def test_scenario_separate_and_no_strata_total(self):
  import ownership_budget_scenarios as b
  x=dict(lo=800000,hi=800000,bounded=True,ty='townhouse',strata=True)
  q=b.scenarios(x,dict(conditional_total_range_monthly=[200,300]),dt.date(2026,12,15))
  self.assertEqual(len(q['rows']),4);self.assertTrue(all(r['partial_monthly_budget_range_aud'] is None for r in q['rows']));self.assertEqual(q['rows'][0]['monthly_pi_aud'],4598.34)
  self.assertEqual(b.scenarios(x,{},dt.date(2027,7,1))['status'],'DUTY_RATE_PERIOD_EXPIRED')
if __name__=='__main__':unittest.main()
