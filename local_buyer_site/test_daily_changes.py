import sqlite3,tempfile,unittest
from pathlib import Path
from unittest import mock
import server as A,dailychanges as DC,glance as G
class DailyChangesTests(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);f=Path(t.name)/'f.sqlite'
  import evidence as EV;c=sqlite3.connect(f);c.execute('create table feedback(id integer primary key,property_key text,address text,category text,note text,created_at text,resolved_at text,resolution text)');EV.init(c);c.commit();c.close()
  real=A.connect_feedback;m=mock.patch.object(A,'connect_feedback',lambda:real(f));m.start();self.addCleanup(m.stop)
 def test_one_row_per_full_search_newest_first_and_trial_left_out(self):
  rows,_=DC.compute(A);runs=[r['run'] for r in rows]
  self.assertEqual(runs,sorted(runs,reverse=True));self.assertTrue(rows[-1]['base'])
  self.assertFalse(any(r['run'].startswith('2026-12-12T23:42') for r in rows))
 def test_counts_add_up(self):
  for r in DC.compute(A)[0]:
   if r['base']:continue
   self.assertEqual(r['new'],r['new_checked']+r['new_noaddr']+r['new_crime'],r['run'])
   if 'checked' in r:self.assertEqual(r['checked'],r['sold']+r['still']+r['gone']+r['unclear'],r['run'])
 def test_record_saves_inside_limits_for_the_current_run_and_is_a_subset_of_new(self):
  DC.record(A);rows,_=DC.compute(A);st=A.data()[1];cur=next(r for r in rows if r['run']==st['current_search_run'])
  self.assertEqual(cur['inside_basis'],'site');self.assertLessEqual(cur['inside'],cur['new_checked'])
  inside={r['_key'] for r in A.data()[0] if r.get('_inside')};self.assertTrue(set(cur['inside_keys'])<=inside)
 def test_panel_on_home_page_and_full_page(self):
  h=G.home(A);self.assertIn('id="daily"',h);self.assertIn('New inside your limits',h);self.assertIn('href="/changes"',h)
  p=DC.page(A);self.assertIn('Sold per day',p);self.assertIn('Not available',p);self.assertIn('First full search',p)
 def test_panel_never_breaks_the_home_page(self):
  with mock.patch.object(DC,'compute',side_effect=sqlite3.OperationalError('locked')):self.assertIn('Not available right now',DC.panel(A))
 def test_run_percentages_match_the_raw_rows(self):
  import sqlite3 as Q
  c=DC.ro(A)
  for r in DC.compute(A)[0]:
   if r['base'] or not r['cuts']:continue
   v=[100.0*(lo-pl)/pl for lo,pl in c.execute("select price_low,previous_low from monitor_campaign_events where seen_at=? and source='twice_weekly_search' and event_type='DECREASE'",(r['run'],))]
   self.assertAlmostEqual(r['cut_avg'],sum(v)/len(v),6);self.assertAlmostEqual(r['cut_max'],min(v),6);self.assertLess(r['cut_avg'],0)
  c.close()
 def test_trend_counts_add_up_and_parts_fit_in_all(self):
  rows,_,tr=DC.compute(A,True);by={(x['days'],x['kind']):x['cur'] for x in tr['rows']}
  for d in(7,30):
   a,h,t=by[(d,'All')],by[(d,'House')],by[(d,'Townhouse')]
   self.assertGreaterEqual(a['cuts'],h['cuts']+t['cuts']);self.assertGreaterEqual(a['tracked'],h['tracked']+t['tracked'])
   self.assertLessEqual(a['cuts'],a['tracked'])
  self.assertGreaterEqual(by[(30,'All')]['cuts'],by[(7,'All')]['cuts'])
 def test_trend_on_page_and_line_on_home(self):
  p=DC.page(A);self.assertIn('id="trend"',p);self.assertIn('Last 30 days',p);self.assertIn('Average cut',p)
  self.assertIn('Last 7 days:',G.home(A))
 def test_page_has_quick_read_tiles_and_charts(self):
  p=DC.page(A)
  for t in('Price cuts this morning','Homes that cut in 7 days','id="ai-read"','Cuts and rises, each morning','<svg'):self.assertIn(t,p)
  self.assertIn('id="ai-read"',DC.panel(A))
 def test_ai_card_says_not_made_yet_when_no_read(self):
  import market_read as MR
  with mock.patch.object(MR,'latest',return_value=None):self.assertIn('Not made yet',DC.ai_card(A,'x'))
 def test_market_facts_match_the_page_numbers(self):
  import market_read as MR
  rows,_,tr=DC.compute(A,True);F=MR.facts(A,rows,tr);cur=next(r for r in rows if not r['base'])
  self.assertEqual(F['made_from'],cur['run']);self.assertEqual(F['latest']['price_cuts'],cur['cuts'])
  for h in F['homes_inside_limits_that_cut_last_7_days']:self.assertLess(h['change_pct'],0)
 def test_market_read_keeps_only_known_homes_and_flags_made_up_numbers(self):
  import market_read as MR,ai_review as RV,tempfile as TF
  d=TF.TemporaryDirectory();self.addCleanup(d.cleanup)
  ans={'headline':'Prices held this week, with 99,999 homes cut','momentum':'Steady','momentum_why':'Few cuts.','read':'Calm.','where_cuts':'Spread out.',
       'homes':[{'key':'not-a-real-home','why':'x'}],'actions':[{'do':'Wait','why':'Too early.'}],'data_limits':'Short history.'}
  calls=[]
  def ask(prompt,schema,timeout=0,system=None):calls.append(system);return dict(ans),'test-model'
  with mock.patch.object(RV,'RUNS',Path(d.name)):
   r=MR.make(A,'test',ask=ask)
   self.assertEqual(r['read']['homes'],[]);self.assertIn('99,999',' '.join(r['unchecked']));self.assertEqual(len(calls),2)
   self.assertTrue(all(c==MR.RULES for c in calls));self.assertEqual(MR.latest()['id'],r['id'])
if __name__=='__main__':unittest.main()
