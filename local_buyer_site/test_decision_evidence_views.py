import sqlite3, tempfile, unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
import dailychanges as DC
import estimates as ES
import soldhomes as SH

class EvidenceViews(unittest.TestCase):
 def test_sale_snapshot_cohorts(self):
  self.assertEqual(ES.cohort(dict(saved_on='2026-12-16',grp='House'),'2026-12-17'),'pre-sale')
  self.assertEqual(ES.cohort(dict(saved_on='2026-12-17',grp='House'),'2026-12-17'),'same day')
  self.assertEqual(ES.cohort(dict(saved_on='2026-12-18',grp='House'),'2026-12-17'),'after sale')
  self.assertEqual(ES.cohort(dict(saved_on='2026-12-16',grp='House'),None),'ordering unverified')
  self.assertEqual(ES.cohort(dict(saved_on='2026-12-15',grp='Under offer'),'2026-12-17'),'ordering unverified')

 def test_sales_headline_does_not_count_same_day_or_reconstructed(self):
  with tempfile.TemporaryDirectory() as d:
   db=Path(d)/'isolated.sqlite'
   A=SimpleNamespace(connect_feedback=lambda:sqlite3.connect(db),propurl=lambda k:'/property?key='+k,TITLES={})
   with A.connect_feedback() as c:
    ES.init(c)
    c.executemany('insert into estimates(property_key,address,saved_on,grp,fair,offer_aim) values(?,?,?,?,?,?)',
     [('verified','One','2026-12-16','House',900000,850000),('verified','One','2026-12-17','House',999999,900000),('same','Two','2026-12-17','House',999999,900000)])
   self.assertEqual(ES.presale(A,'verified','2026-12-17')['fair'],900000)
   import sold_review as SR
   homes=[dict(a=k,_key=k,_was=None,_sold=dict(sold_date='2026-12-17',sold_price=1000000)) for k in ('verified','same','recalc')]
   snapshots=[dict(sale=homes[0]['_sold'],snapshot=dict(saved_on='2026-12-16',tier='open',fair=900000))]
   snapshots.extend(dict(sale=r['_sold']) for r in homes[1:])
   with patch.object(SH,'records',return_value=homes),patch.object(SR,'models',return_value=snapshots):
    rendered=SH.table(A)
   self.assertIn('1 open-listing Program comparison',rendered)
   self.assertIn('10.0% median absolute gap',rendered)
   self.assertIn('Same-day, later and retrospective estimates do not count',rendered)
   self.assertNotIn('$890,000 R',rendered)

 def test_today_deep_link_scope(self):
  rows=[dict(a=label,_key=key,_inside=inside,g=group) for key,label,inside,group in [
   ('a','New & ready',True,'House'),('b','Not eligible',False,'House'),
   ('c','Now under offer',True,'Under offer'),('d','Eligible cutter',True,'Townhouse')]]
  A=SimpleNamespace(data=lambda:(rows,{}),propurl=lambda k:'/property?key='+k)
  result=DC.eligible_changes(A,dict(inside_keys=['a','b','c'],inside=3),dict(homes_inside_limits_that_cut_last_7_days=[dict(key=k) for k in ['b','c','d','d']]))
  self.assertIn('id="eligible-changes"',result)
  self.assertIn('New &amp; ready',result)
  self.assertEqual(result.count('Eligible cutter'),1)
  self.assertNotIn('Now under offer',result)
  self.assertNotIn('Not eligible',result)

 def test_market_evidence_on_demand_paginated_and_filterable(self):
  from server import cc as CC
  import html, json
  with tempfile.TemporaryDirectory() as d:
   db=Path(d)/'local.sqlite'
   with sqlite3.connect(db) as c:
    c.executescript('create table monitor_liquidity_runs (run_id text,created_at text,payload text); create table monitor_liquidity_suburb (run_id text,payload text); create table monitor_liquidity_reconciled_sales (run_id text,sold_date text,payload text);')
    c.execute('insert into monitor_liquidity_runs values(?,?,?)',('id','2026-12-18',json.dumps(dict(registry_latest='2026-10-22'))))
    c.executemany('insert into monitor_liquidity_reconciled_sales values(?,?,?)',[
     ('id','2026-12-17',json.dumps(dict(address=f"{n} Street, Blacktown",kind='house',private_detail='evidence-data'))) for n in range(23)])
   A=SimpleNamespace(page=lambda title,body:body,esc=lambda value:html.escape(str(value)),option=lambda *x:'',money=str)
   with patch.object(CC,'A',A),patch.object(CC,'ro',side_effect=lambda:openrows(db)):
    summary=CC.market({})
    page2=CC.market(dict(evidence=['sales'],q=['blacktown'],type=['house'],page=['2']))
   self.assertIn('View reported sale evidence (23)',summary)
   self.assertNotIn('evidence-data',summary)
   self.assertIn('Page 2 of 2',page2)
   self.assertEqual(page2.count('Source records'),3)
   self.assertIn('q=blacktown&amp;type=house&amp;evidence=sales&amp;page=1',page2)
   self.assertIn('name="evidence" value="sales"',page2)

def openrows(path):
 c=sqlite3.connect(path)
 c.row_factory=sqlite3.Row
 return c
