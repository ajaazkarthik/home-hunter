import os,re,tempfile,unittest
from pathlib import Path
from unittest import mock
import server as A,ai_rank as AI,ai_packets as P,ai_review as RV,glance as G,negotiate as N
def answers(rows):
 """A stand-in for the AI: shortlist, ranking with one made-up home and one wrong number, then one correction."""
 k=[r['_key'] for r in rows if r['g'] in('House','Townhouse')][:30]
 p=lambda x,why='It suits the family well at this price.':{'key':x,'fit':'Good','why':why,'worry':'The street was not checked for noise.','check':'Ask the agent for the contract first.'}
 rk={'picks':[p('1 made up st nowhere'),p(k[0],'It costs $123,456 less than others — a bargain.')]+[p(x) for x in k[1:14]]+[p(k[1])],'near':[{'key':k[20],'why':'It costs too much for what it offers.'}]}
 out=iter([{'keys':k+['1 made up st nowhere']},rk,rk,rk,{'wrong':[{'key':k[0],'field':'why','problem':'number','fixed':'It is close to the estimate of its value.'}]}])
 asked=[]
 def ask(prompt,schema):
  if schema is RV.VERDICT:  # every home gets a short verdict first; the stand-in calls them all Fair, one Strong
   ks=re.findall(r'^##### (.+?) = ',prompt,re.M);return {'homes':[{'key':x,'fit':'Fair','why':'It is inside the limits at 45 minutes.','worry':'Flood was not checked.'} for x in ks]},'test-model'
  asked.append(prompt);return next(out),'test-model'
 return ask,asked,k
class AiRankTests(unittest.TestCase):
 def setUp(self):
  self.rows=A.data()[0];self.pool=P.pool(self.rows);t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);m=mock.patch.object(RV,'RUNS',Path(t.name));m.start();self.addCleanup(m.stop)
  self.ask,self.asked,self.k=answers(self.pool)
 def test_a_run_keeps_real_homes_and_saves_a_dated_report(self):
  d=RV.review('asked',self.ask);self.assertEqual([p['key'] for p in d['picks']],self.k[:14]);self.assertEqual(RV.runs()[0]['id'],d['id']);self.assertEqual(d['homes_read'],len(self.pool))
  self.assertEqual(d['picks'][0]['why'],'It is close to the estimate of its value.');self.assertIn('123,456',self.asked[-1].split('SENTENCES')[0])
 def test_the_ai_never_sees_the_programs_rank(self):
  RV.review('asked',self.ask);before=[(r['_key'],r['g'],r['rank']) for r in self.rows]
  for r in [r for r in self.rows if r['g']=='House' and r['rank']<6]:
   s=P.sheet(r);self.assertNotRegex(s,r'\bH[1-5]\b|\d points|scorerank|Program')
  AI.page(A,'t');G.home(A);self.assertEqual(before,[(r['_key'],r['g'],r['rank']) for r in A.data()[0]])
 def test_the_ai_gets_the_needs_and_the_key_facts(self):
  RV.review('asked',self.ask);self.assertIn('$800,000',self.asked[0]);self.assertIn('Parramatta',self.asked[1]);s=P.sheet(next(r for r in self.pool if r['g']=='House'))
  for w in('price:','stamp duty','value estimate','offer:','seller pressure','last sale','build year','flood:','suburb vs NSW','School coverage','Transport','ADVERT'):self.assertIn(w,s)
  self.assertNotRegex(s,r'(?i)social housing|public housing|community housing|born overseas')
 def test_second_report_says_what_changed_and_old_one_stays(self):
  a=RV.review('asked',self.ask);b={**a,'id':'2099-01-01_000000','picks':[a['picks'][1],a['picks'][0]]+a['picks'][3:]};c=RV.changes(a,b,{r['_key']:r for r in self.rows})
  self.assertTrue(any('was 2, now 1' in x for x in c));self.assertTrue(any(x.startswith('Left the list') for x in c));RV.save({**b,'changes':c})
  h=AI.page(A,'t');self.assertIn('What changed',h);self.assertIn('run='+a['id'],h);self.assertIn('older report',AI.page(A,'t',a['id']));self.assertIsNone(AI.page(A,'t','nope'))
 def test_every_new_search_gets_one_run(self):
  self.assertEqual(RV.due(),'new search');d=RV.review('new search',self.ask);self.assertEqual(RV.due(),'')
  RV.save({**d,'search_run':'older'});self.assertEqual(RV.due(),'new search')
  RV.write(RV.RUNS/'status.json',{'state':'failed','review':d['review'],'tries':1,'at':RV.now().isoformat(),'after':'2099-01-01T02:05:00+11:00','error':'x'});self.assertEqual(RV.due(),'')
  self.assertIn('tries again by itself after 02:05',AI.page(A,'t'))
  RV.write(RV.RUNS/'status.json',{'state':'failed','review':d['review'],'tries':1,'trigger':'asked','at':'2026-01-01T01:00:00+11:00','after':'2026-01-01T02:05:00+11:00'});self.assertEqual(RV.due(),'asked')
 def test_every_home_inside_the_limits_gets_a_verdict_and_only_changed_ones_are_read_again(self):
  rr=self.rows;ev=RV.every(rr);pol=P.policy()
  self.assertTrue(all(r['active'] and r['g']!='Under offer' and (r['hi'] or r['lo'])<=1000000 and (r['trip'] is None or r['trip']<=RV.trip_limit(r,pol)) and r['b'][0]>=3 for r in ev))
  self.assertFalse([r['_key'] for r in rr if r['g']=='Commute over limit' and r['trip'] and r['trip']<=90])  # 90 min for a house or a townhouse (17 Dec)
  self.assertFalse(any(not(r['lo'] or r['hi']) for r in ev))
  d=RV.review('asked',self.ask);self.assertEqual(len(d['every']),len(ev));self.assertEqual(d['every_count'],len(ev))
  n=len(self.asked);calls=[]
  def again(p,s):calls.append(p);return self.ask(p,s)
  RV.assess_all(ev,again,'x',pol);self.assertEqual(calls,[])  # nothing changed, nothing read again
  h=AI.page(A,'t');gated=AI.gate(A,d);pk={p['key'] for p in gated['picks']};num,tot=AI.numbers(A,gated)
  self.assertIn('Every home inside your limits: AI rank '+str(len(pk)+1)+' onward ('+str(tot-len(pk))+')',h)
  self.assertIn('/ai?view=register#every',h);self.assertNotIn('id="every"',h)
  self.assertIn('id="every"',AI.page(A,'t',register=True))
  r=ev[0];self.assertIn('AI verdict',AI.verdict(A,r))
  self.assertIn('90 minutes each way, for a house or a townhouse',self.asked[0])
 def test_every_home_gets_one_ai_rank_after_the_top_picks(self):
  d=RV.review('asked',self.ask);num,tot=AI.numbers(A,d);k=len(d['picks']);pk={p['key'] for p in d['picks']}
  self.assertEqual(sorted(num.values()),list(range(1,tot+1)))
  self.assertEqual([num[p['key']] for p in d['picks']],list(range(1,k+1)))
  by={r['_key']:r for r in A.data()[0]};F=list(AI.FITSAY)
  rest=sorted((p for p in d['every'] if p['key'] not in pk),key=lambda p:num[p['key']])
  self.assertEqual(tot,k+len(rest));self.assertEqual(rest,sorted(rest,key=lambda p:(by[p['key']]['g']=='Hold',AI.held_out(by[p['key']]) is not None,F.index(p['fit']),by[p['key']]['prank'],p['key'])))
  self.assertFalse([p for p in d['picks'] if AI.held_out(by.get(p['key']))])  # his rules after the AI picks (review 2)
  h=AI.page(A,'t');self.assertIn(f'AI rank: 1 to {k} are the AI’s top picks',h);self.assertNotIn('id="every"',h)
  self.assertIn(f'<strong>AI rating:</strong> #{k+1} ·',AI.page(A,'t',register=True))
  self.assertIn(f'AI rank {k+1} of {tot}',AI.verdict(A,by[rest[0]['key']],d))
 def test_his_rules_apply_after_the_ai_picks(self):
  old=next(r for r in self.rows if r.get('yr') and r['yr']<1996);dup=next(r for r in self.rows if r['g']=='Outside or type check');ok=next(r for r in self.rows if not r.get('yr') and r['g'] in ('House','Townhouse'))
  self.assertIn('before your 1996 rule',AI.held_out(old));self.assertIn('dwelling type unconfirmed',AI.held_out(dup));self.assertIsNone(AI.held_out(ok))  # unknown year is never a reason
  d={'id':'t','picks':[{'key':k} for k in (old['_key'],ok['_key'],dup['_key'])],'near':[]};g=AI.gate(A,d)
  self.assertEqual([p['key'] for p in g['picks']],[ok['_key']]);self.assertEqual([(i,p['key']) for i,p,_ in g['held']],[(1,old['_key']),(3,dup['_key'])]);self.assertEqual(len(d['picks']),3)
 def test_changed_or_sold_homes_are_flagged(self):
  r=next(r for r in self.pool if r['hi']);p={'digest':P.digest(r),'dv':P.DIGEST_VERSION}
  self.assertEqual(AI.state(p,r),'same');self.assertEqual(AI.state(p,{**r,'hi':r['hi']+10000}),'changed');self.assertEqual(AI.state(p,{**r,'g':'Under offer'}),'gone');self.assertEqual(AI.state(p,None),'gone')
 def test_pages(self):
  self.assertIn('No AI review',AI.page(A,'t'));self.assertEqual(AI.top(A),'');RV.review('asked',self.ask);h=AI.page(A,'t')
  for w in('Program’s rank','Run the AI review again now','What the AI looked at','Suburb crime rate'):self.assertIn(w,h)
  self.assertNotIn('style=',h);self.assertIn('Today’s top',G.home(A));self.assertIn('AI recommendation: pick 1',A.detail(self.k[0],'t'))
 def test_one_bad_reading_is_survived_and_finished_steps_are_kept(self):
  real=self.ask;n=[0]
  def ask(p,s):
   x=real(p,s)
   if s is RV.VERDICT:return x
   n[0]+=1
   return ({'picks':[],'near':[]},'m') if n[0]==3 else x
  self.assertEqual(RV.review('asked',ask)['picks'][0]['passes'],2)
  def dies(p,s):
   if s is RV.VERDICT:return real(p,s)
   if s is not RV.SHORTLIST:raise RuntimeError('limit')
   return {'keys':self.k},'m'
  with self.assertRaises(RuntimeError):RV.review('asked',dies)
  seen=[];a2,_,_=answers(self.pool);a2('',None)
  def again(p,s):seen.append(s);return a2(p,s)
  RV.review('asked',again);self.assertNotIn(RV.SHORTLIST,seen)
 def test_an_address_is_accepted_in_place_of_the_key(self):
  R=self.pool[:12];a={'picks':[{'key':r['a'],'fit':'Good','why':'x','worry':'x','check':'x'} for r in R],'near':[]}
  self.assertEqual([p['key'] for p in RV.clean(a,{r['_key'] for r in R})['picks']],[r['_key'] for r in R])
 def test_the_page_says_running_as_soon_as_a_run_holds_the_lock(self):
  import fcntl
  with (RV.RUNS/'.lock').open('a') as f:fcntl.flock(f,fcntl.LOCK_EX);self.assertEqual(RV.status()['state'],'running')
  self.assertEqual(RV.status(),{})
 def test_order_is_the_average_of_the_readings(self):
  a=lambda *k:{'picks':[{'key':x,'fit':'Good','why':x} for x in k],'near':[]};m=RV.merge([a('a','b','c'),a('b','a','c'),a('b','a','d')])
  self.assertEqual([p['key'] for p in m['picks']],['b','a','c','d']);self.assertEqual(m['picks'][2]['places'],[3,3])
 def test_number_check_allows_rounding_only(self):
  s='price: $845,000 to $875,000; 41.5min';self.assertEqual(RV.unsupported('It asks $845k to $875,000 and takes 42 minutes.',s),[]);self.assertEqual(RV.unsupported('It asks $700k.',s),['700k']);self.assertEqual(RV.unsupported('It is 43.4 m away.','Assault 43.4 m'),[])
 def test_stamp_duty_matches_the_shared_rule(self):
  self.assertIn('No stamp duty',AI.tax({'lo':740000,'hi':800000}));self.assertIn('$33,000',AI.tax({'lo':970000,'hi':970000}))
 # Review fixes, 16 Dec 2026
 def test_one_final_verdict_for_a_top_pick_everywhere(self):
  d=RV.review('asked',self.ask);ev={p['key']:p for p in d['every']};fin=RV.final_fits()
  for p in d['picks']:
   if p['key'] in ev:self.assertEqual(ev[p['key']]['fit'],p['fit']);self.assertEqual(ev[p['key']]['short_fit'],'Fair');self.assertEqual(fin[p['key']],p['fit'])
  self.assertTrue(any(p['key'] in ev for p in d['picks']))
  old=dict(d,every=[dict(p,fit='Fair') for p in d['every']]);old['every'][0].pop('short_fit',None)
  self.assertEqual(RV.settle(old)['every'][0]['fit'],next((p['fit'] for p in d['picks'] if p['key']==old['every'][0]['key']),'Fair'))
 def test_earlier_short_reads_are_kept(self):
  RV.review('asked',self.ask);v=RV.verdicts();k=next(iter(v))
  v[k]['sig']='old';RV.write(RV.RUNS/'verdicts.json',v);RV.assess_all(RV.every(self.rows),self.ask,'x',P.policy())
  self.assertEqual(RV.verdicts()[k]['earlier'][-1]['fit'],'Fair')
 def test_townhouses_keep_the_90_minute_limit(self):
  pol=P.policy();ev=RV.every(self.rows,pol)
  self.assertFalse([r['_key'] for r in ev if (r['trip'] or 0)>90])  # his limit is 90 minutes for a house or a townhouse; not narrowed without his word
  self.assertTrue(any(str(r['t']).lower()=='townhouse' and (r['trip'] or 0)>60 for r in ev) or not any(str(r['t']).lower()=='townhouse' and 60<(r['trip'] or 0)<=90 for r in self.rows))
  self.assertIn('90 minutes each way, for a house or a townhouse',' '.join(RV.buyer(pol)))
 def test_evidence_changes_mark_an_ai_read_out_of_date(self):
  r=next(x for x in self.rows if x['active'] and x['g']!='Under offer' and x.get('ratings'));p={'digest':P.digest(r),'dv':2}
  self.assertEqual(AI.state(p,r),'same')
  r2=dict(r,ratings=[(r['ratings'][0] or 0)+1,r['ratings'][1]])
  self.assertEqual(AI.state(p,r2),'changed')  # a school change now counts
  self.assertEqual(P.digest1(r),P.digest1(r2))  # the old form missed it
  self.assertEqual(AI.state({'digest':P.digest1(r)},r2),'same')  # a report made with the old form is compared with the old form
  data=[(k,(v.replace('suburb vs NSW','suburb vs NSW').replace(re.search(r'suburb vs NSW ([+-]?[\d.]+)%',v)[1],'+55') if k=='High-density contours' and re.search(r'suburb vs NSW ([+-]?[\d.]+)%',str(v)) else v)) for k,v in r['data']]
  if data!=r['data']:self.assertEqual(AI.state(p,dict(r,data=data)),'changed')  # a suburb crime change counts
 def test_held_homes_come_after_the_homes_you_can_act_on(self):
  import prefrank as PR
  ins=[r for r in self.rows if r.get('_inside')]
  held=[r['prank'] for r in ins if r['g']=='Hold' and r.get('prank')];other=[r['prank'] for r in ins if r['g']!='Hold' and r.get('prank')]
  if held:self.assertGreater(min(held),max(other));self.assertIn('on hold',PR.word(next(r for r in ins if r['g']=='Hold')))
if __name__=='__main__':unittest.main()
