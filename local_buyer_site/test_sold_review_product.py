"""Buyer-facing evidence and forward-capture regressions for sold properties."""
from contextlib import closing
from datetime import datetime,timedelta
import os
from pathlib import Path
import re,sqlite3,tempfile,unittest
from types import SimpleNamespace
from unittest.mock import Mock,patch

import server as A
import ai_review as RV
import dailychanges as DC
import estimates as ES
import fair_value as FV
import negotiate as NG
import sold_review as SR
import sold_program_history as PH

class BeforeSaleView(unittest.TestCase):
 def test_guide_band_does_not_use_midpoint_or_treat_missing_upper_as_fixed(self):
  self.assertEqual(SR.guide_result(820000,dict(lo=845000,hi=845000)),('below','$25,000 below guide'))
  self.assertEqual(SR.guide_result(860000,dict(lo=860000,hi=860000)),('inside','At the guide'))
  self.assertEqual(SR.guide_result(920000,dict(lo=800000,hi=900000)),('above','$20,000 above guide ceiling'))
  self.assertIsNone(SR.guide_result(860000,dict(lo=860000,hi=None))[0])
  self.assertEqual(SR.guide_result(None,dict(lo=845000,hi=845000)),(None,'Price undisclosed · no gap'))

 def test_withheld_and_non_active_scenarios_never_measure_accuracy(self):
  s=SR.sale_row({'status':'SOLD_PRICE_WITHHELD','price':900000})
  self.assertIsNone(s['sold_price'])
  a={'sale':{'sold_price':860000},'guide':{'lo':860000,'hi':860000},
     'snapshot':{'tier':'under_offer','saved_on':'2026-12-16','fair':764000,'fair_low':658000,'fair_high':888000,
                 'fair_conf':'Medium','offer_first':810000,'offer_aim':845000,'walk_away':860000},'ai':None}
  head=SR.summary([a])
  self.assertIn('No open-listing Program figures qualify',head)
  self.assertNotIn('median absolute',head)
  detail=SR.panel(a)
  self.assertIn('recorded while under offer',detail)
  self.assertLess(detail.index('AI rating'),detail.index('Program rating'))
  self.assertIn('$15,000 above',detail)
  self.assertIn('Range $658,000–$888,000',detail)

 def test_only_open_dated_tier_enters_estimate_metric(self):
  sample=[dict(sale={'sold_price':860000},snapshot={'tier':'open','fair':860000,'offer_aim':860000}),
          dict(sale={'sold_price':990500},snapshot={'tier':'scenario','fair':1089000,'offer_aim':990000}),
          dict(sale={'sold_price':None},snapshot={'tier':'open','fair':999999,'offer_aim':999999})]
  h=SR.summary(sample)
  self.assertIn('1 case, 0.0% median absolute gap',h)
  self.assertIn('1 of 1 sold at or below the aim',h)

 def test_pinned_morning_cohort_and_glenmore_key_evidence(self):
  L=next(x for x in DC.compute(A)[0] if not x['base'])
  if not L['run'].startswith('2026-12-18'):self.skipTest('dated current fixture')
  ds=DC.morning_records(A,L);models=SR.models(A,ds['sold'])
  self.assertEqual(len(models),14)
  self.assertEqual(sum(bool(m['guide']) for m in models),11)
  self.assertEqual(sum(bool(m['assessment']) for m in models),10)
  self.assertEqual(sum(bool(m['ai']) for m in models),0)
  self.assertEqual(sorted(m['snapshot']['tier'] for m in models if m['snapshot']),['scenario','under_offer'])
  m=next(m for m in models if m['sale']['listing_id']=='152427736')
  self.assertEqual((m['assessment']['rank'],m['assessment']['points']),(None,22.3))
  self.assertEqual((m['snapshot']['offer_first'],m['snapshot']['offer_aim'],m['snapshot']['walk_away']), (810000,845000,860000))
  h=DC.morning_section(A,L,ds,'sold')
  self.assertIn('8 sold at or within guide, 2 below',h)
  self.assertIn('$7,000 below guide floor',h)
  self.assertIn('Original REA search archive',h)
  self.assertIn('No open-listing Program figures qualify',h)
  self.assertIn('$25,000 below guide',h)
  self.assertNotIn('<details',h)
  p=A.detail(m['sale']['dwelling_key'],'fixture')
  self.assertIn('id="soldnow"',p)
  main=p.split('Separate retrospective model check',1)[0]
  self.assertIn('$15,000 above',main)
  self.assertIn('No independent amount recorded before sale',main)
  self.assertNotIn('written before the sale',p)

class ForwardCapture(unittest.TestCase):
 def test_late_exact_ai_report_attaches_without_recalculating_program(self):
  with tempfile.TemporaryDirectory() as folder:
   path=Path(folder)/'private.sqlite'
   connect=lambda:sqlite3.connect(path)
   current=datetime.now(ES.SYDNEY)
   run=(current-timedelta(minutes=4)).isoformat(timespec='seconds')
   made=(current-timedelta(minutes=1)).isoformat(timespec='seconds')
   st={'current_search_run':run,'inventory_review_id':'review-1'}
   row={'_key':'unit 2 example street western sydney','a':'2 Example Street, Western Sydney',
        'id':'123456','g':'House','rank':3,'_program_score':17.5,'lo':850000,'hi':900000,'_capture':run}
   fake=SimpleNamespace(data=lambda:([row],st),connect_feedback=connect)
   active=[]
   def one():
    with closing(connect()) as c:
     c.row_factory=sqlite3.Row
     return dict(c.execute('select * from estimates').fetchone())
   with patch.object(ES,'DONE',{}),patch.object(RV,'runs',side_effect=lambda:list(active)),\
        patch.object(RV,'final_fits',return_value={}),patch.object(RV,'verdicts',return_value={}),\
        patch.object(NG,'of',return_value={'first':800000,'target':830000,'walk':865000}) as prog,\
        patch.object(FV,'of',return_value={'est':840000,'low':750000,'high':950000,'conf':'Medium'}) as val:
    self.assertEqual(ES.record(fake),1)
    before=one()
    self.assertIsNone(before['ai_report_id'])
    self.assertEqual(before['campaign_id'],'123456')
    self.assertEqual(before['program_rank'],'H3')
    self.assertEqual(before['program_points'],17.5)
    self.assertEqual(before['source_run'],run)
    active.append(dict(id='unrelated',made_at=made,search_run=run,review='different-review'))
    self.assertEqual(ES.record(fake),0)
    self.assertIsNone(one()['ai_report_id'])
    active.append(dict(id='exact',made_at=made,search_run=run,review='review-1'))
    self.assertEqual(ES.record(fake),0)
    after=one()
    self.assertEqual(after['ai_report_id'],'exact')
    self.assertEqual(after['ai_made_at'],made)
    self.assertEqual({k:v for k,v in after.items() if k not in ('ai_report_id','ai_made_at')},
                     {k:v for k,v in before.items() if k not in ('ai_report_id','ai_made_at')})
    with patch.object(ES,'DONE',{}):self.assertEqual(ES.record(fake),0) # Keeper restarting does not redo calculations.
    self.assertEqual((prog.call_count,val.call_count),(1,1))
    self.assertNotIn('ai_target',after)

 def test_matching_ai_rejects_future_or_earlier_capture(self):
  run='2026-12-18T05:20:25+11:00'
  state=dict(current_search_run=run,inventory_review_id='review')
  at=datetime.fromisoformat('2026-12-18T06:00:00+11:00')
  def rep(t):return {'id':'test','review':'review','search_run':run,'made_at':t}
  self.assertIsNone(ES.matching_ai([rep('2026-12-18T05:20:00+11:00'),rep('2026-12-18T06:22:00+11:00')],state,at))
  self.assertEqual(ES.matching_ai([rep('2026-12-18T05:40:00+11:00')],state,at)['id'],'test')

 def test_wrong_numeric_campaign_or_same_day_forward_stamp_cannot_look_legacy(self):
  with closing(sqlite3.connect(':memory:')) as c,c:
   c.row_factory=sqlite3.Row;ES.init(c)
   c.execute('insert into estimates (property_key,saved_on,address,review_id,grp,ask_lo,ask_hi,fair,campaign_id,recorded_at,source_run) values (?,?,?,?,?,?,?,?,?,?,?)',
             ('unit','2026-12-16','unit','audit','House',860000,860000,764000,'123456','2026-12-16T19:00:00+11:00','2026-12-16T14:43:00+11:00'))
   archive={'audit':(PH.stamp('2026-12-16T15:29:00+11:00'),{'review_id':'audit','group':'House','rank':'H1','ask_lo':860000,'ask_hi':860000})}
   sale=PH.day('2026-12-17')
   self.assertIsNotNone(PH.snapshot(c,'unit',sale,archive,str,lambda _:True,listing_id='123456'))
   self.assertIsNone(PH.snapshot(c,'unit',sale,archive,str,lambda _:True,listing_id='999999'))
   c.execute("update estimates set recorded_at='2026-12-17T00:05:00+11:00'")
   self.assertIsNone(PH.snapshot(c,'unit',sale,archive,str,lambda _:True,listing_id='123456'))

