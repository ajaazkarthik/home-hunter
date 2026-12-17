import contextlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import sold_program_history as H

ADDR='12/380 Glenmore Parkway, Glenmore Park'
KEY='12 / 380 glenmore parkway glenmore park'
LID='152427736'
URL='https://www.realestate.com.au/property-townhouse-nsw-glenmore+park-'+LID
RID='a30a600f96534e37b8388ff91b787ebb'

class SoldProgramHistory(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory()
  self.addCleanup(self.tmp.cleanup)
  p=Path(self.tmp.name)
  self.A=SimpleNamespace(ROOT=p,DB=p/'facts.sqlite',FEEDBACK=p/'estimates.sqlite')
  self.sale=dict(dwelling_key=KEY,address=ADDR,listing_id=LID,source_url=URL,sold_date='2026-12-17')
  (p/'reports').mkdir()
  self.report=p/'reports/Family-Home-Review-2026-12-16-a30a600f.html'
  self.publish('Under offer',0)
  with contextlib.closing(sqlite3.connect(self.A.DB)) as c,c:
   c.executescript("""create table listings(listing_id,url,address);
    create table observations(listing_id,seen_at,source,banner,price_low integer,price_high integer);
    create table monitor_search_cards(run_at,listing_id,address);
    create table monitor_intake_gate(run_at,listing_id,dwelling_key);
    create table monitor_home_decisions(review_id,dwelling_key,disposition,assessment);
    create table monitor_reviews(review_id,reviewed_at,review_date);
    create table monitor_review_inputs(review_id,input_number,dwelling_key);
    create table monitor_review_links(review_id,input_number,listing_id);""")
   c.execute('insert into listings values(?,?,?)',(LID,URL,ADDR))
   c.execute('insert into monitor_home_decisions values(?,?,?,?)',(RID,KEY,'Under offer',json.dumps(dict(a=ADDR,score=22.3,scorerank=23))))
   c.execute('insert into monitor_reviews values(?,?,?)',(RID,'2026-12-16T15:29:29+11:00','2026-12-16'))
   c.execute('insert into monitor_review_inputs values(?,?,?)',(RID,667,KEY))
   c.execute('insert into monitor_review_links values(?,?,?)',(RID,667,LID))
  with contextlib.closing(sqlite3.connect(self.A.FEEDBACK)) as c,c:
   c.execute('create table estimates(property_key,review_id,saved_on,address,grp,'+','.join(H.FIELDS)+')')
   row=(KEY,RID,'2026-12-16',ADDR,'Under offer',860000,860000,810000,845000,860000,'Under offer already',764000,658000,888000,'Medium')
   c.executemany('insert into estimates values('+','.join('?' for _ in row)+')',
      [row,(KEY,RID,'2026-12-17',ADDR,'Under offer',860000,860000,1,1,1,'same day test',100,100,100,'Invalid')])
  self.obs('2026-12-16T14:43:09+11:00','Under offer',860000,860000)
  self.obs('2026-12-16T17:01:00+00:00','Under offer',990000,990000)

 def publish(self,g,n):
  data=json.dumps([dict(a=ADDR,g=g,id=int(LID),rank=n,lo=860000,hi=860000)])
  self.report.write_text('<script type="application/json" id="data">'+data+'</script>')
 def obs(self,t,b,lo,hi,*,key=KEY,addr=ADDR,lid=LID):
  with contextlib.closing(sqlite3.connect(self.A.DB)) as c,c:
   c.execute('insert into observations values(?,?,?,?,?,?)',(lid,t,'twice_weekly_search',b,lo,hi))
   c.execute('insert into monitor_search_cards values(?,?,?)',(t,lid,addr))
   c.execute('insert into monitor_intake_gate values(?,?,?)',(t,lid,key))
 def history(self):
  return H.build(self.A,[self.sale])[H.identity(self.sale)]
 def sql(self,sql,args=(),*,feedback=False):
  with contextlib.closing(sqlite3.connect(self.A.FEEDBACK if feedback else self.A.DB)) as c,c:c.execute(sql,args)
 def test_under_offer_scenario_and_sydney_cutoff(self):
  z=self.history()
  self.assertEqual(z['guide']['lo'],860000)
  self.assertEqual(z['guide']['state'],'Under offer')
  self.assertEqual(z['assessment']['points'],22.3)
  self.assertIsNone(z['assessment']['rank'])
  self.assertEqual(z['snapshot']['tier'],'under_offer')
  self.assertEqual(z['snapshot']['offer_aim'],845000)
  self.assertEqual(z['snapshot']['fair'],764000)
 def test_reject_wrong_campaign_and_wrong_unit(self):
  self.obs('2026-12-16T15:18:03+11:00','Under offer',999000,999000,addr='13/380 Glenmore Parkway, Glenmore Park')
  self.sql('update monitor_review_links set listing_id=?',('111111111',))
  z=self.history()
  self.assertEqual(z['guide']['lo'],860000)
  self.assertIsNone(z['assessment'])
  self.assertIsNone(z['snapshot'])
 def test_review_published_after_cutoff_is_not_backdated_to_snapshot(self):
  self.sql("update monitor_reviews set reviewed_at='2026-12-16T14:00:00+00:00'")
  self.assertIsNone(self.history()['snapshot'])
 def test_no_sale_date_no_history(self):
  self.sale['sold_date']='2026-12'
  self.assertEqual(self.history(),dict(guide=None,assessment=None,snapshot=None))
 def test_open_rank_requires_published_rank_and_exact_archived_score(self):
  self.publish('Townhouse',23)
  self.sql("update monitor_home_decisions set disposition='Townhouse'")
  self.sql("update estimates set grp='Townhouse'",feedback=True)
  z=self.history()
  self.assertEqual(z['assessment']['rank'],'T23')
  self.assertEqual(z['snapshot']['tier'],'scenario')  # Given the actual under-offer ad.
  self.obs('2026-12-16T15:06:09+11:00','',860000,860000)
  self.assertEqual(self.history()['snapshot']['tier'],'scenario')  # A saved under-offer note still disqualifies it.
  self.sql('update estimates set offer_note=null',feedback=True)
  self.assertEqual(self.history()['snapshot']['tier'],'open')
 def test_original_rea_archive_requires_matching_capture_and_full_card(self):
  self.sale['sold_date']='2026-12-03'
  p=self.A.ROOT/'data'; p.mkdir()
  name='rea_filtered_ui_western_sydney_20261124.json'
  capture='2026-11-24T02:21:15.850Z'
  doc={'captured_on':capture,'source':'realestate.com.au signed-in search capture',
       'properties':[{'address':ADDR,'url':URL,'property_id':LID,'price_text':'$860,000 - $900,000'}]}
  path=p/name;path.write_text(json.dumps(doc))
  self.sql('insert into observations values(?,?,?,?,?,?)',(LID,capture,'seed:'+name,'',860000,900000))
  g=self.history()['guide']
  self.assertEqual((g['lo'],g['hi'],g['seen_at']),(860000,900000,capture))
  self.assertIsNone(self.history()['assessment'])  # An original guide is not a Program or AI rating.
  doc['properties'][0]['address']='13/380 Glenmore Parkway, Glenmore Park';path.write_text(json.dumps(doc))
  self.assertIsNone(self.history()['guide'])
  doc['properties'][0]['address']=ADDR;doc['captured_on']='2026-12-04T02:21:15.850Z';path.write_text(json.dumps(doc))
  self.assertIsNone(self.history()['guide'])
 def test_untrusted_banner_not_an_open_ad(self):
  self.obs('2026-12-16T15:19:00+11:00','Sold',999000,999100)
  self.assertEqual(self.history()['guide']['lo'],860000)
