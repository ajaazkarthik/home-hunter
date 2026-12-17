import sqlite3,tempfile,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
import ai_rank as AI

class RankingChanges(unittest.TestCase):
 def test_only_published_places(self):
  self.assertEqual(AI.published_changes({'a':1,'b':2},{'b':1,'gone':2},{'a':'A','b':'B','gone':'Gone'}),['New at #1: A.','B: was #1, now #2.','Gone: left the published shortlist (was #2).'])
 def test_post_gate_rank_is_used_not_raw_position(self):
  homes=[{'_key':'old','g':'Older dwelling','yr':1980,'active':True},
         {'_key':'plain','g':'House','active':True},
         {'_key':'duplex','g':'Outside or type check','t':'duplex','active':True}]
  a=type('A',(),{'data':staticmethod(lambda:(homes,{}))})
  raw={'picks':[{'key':h['_key'],'address':h['_key'].title()} for h in homes]}
  with patch.object(AI,'state',return_value='same'):
   gated=AI.gate(a,raw)
   self.assertEqual(AI.rank_snapshot(a,gated),{'plain':1})
   self.assertEqual([p['key'] for p in raw['picks']],['old','plain','duplex'])
 def test_no_legacy_raw_fallback(self):
  with tempfile.TemporaryDirectory() as d:
   class A:
    connect_feedback=staticmethod(lambda:sqlite3.connect(Path(d)/'feedback.sqlite'))
   one={'id':'this','changes':['UNVERIFIED RAW #9']}
   html=AI.change_panel(A,one,[one,{'id':'that'}])
   self.assertIn('not comparable',html);self.assertNotIn('UNVERIFIED RAW',html)
 def test_dont_snapshot_against_wrong_search(self):
  a=type('A',(),{'data':staticmethod(lambda:([],{'current_search_run':'today'}))})
  with closing(sqlite3.connect(':memory:')) as db,patch.object(AI,'load',return_value={'id':'old','search_run':'yesterday'}):
   AI.record_published(a,db)
   self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='ai_published_v1'").fetchone())
 def test_dont_create_table_for_mismatched_review(self):
  a=type('A',(),{'data':staticmethod(lambda:([],{'current_search_run':'today','inventory_review_id':'right'}))})
  with closing(sqlite3.connect(':memory:')) as db,patch.object(AI,'load',return_value={'id':'today','search_run':'today','review':'wrong'}):
   AI.record_published(a,db)
   self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='ai_published_v1'").fetchone())
 def test_snapshot_frozen_for_report(self):
  a=type('A',(),{'data':staticmethod(lambda:([],{'current_search_run':'today'}))})
  with closing(sqlite3.connect(':memory:')) as db,patch.object(AI,'load',return_value={'id':'today','search_run':'today'}),patch.object(AI,'rank_snapshot',side_effect=[{'a':1},{'a':3}]):
   AI.record_published(a,db);AI.record_published(a,db)
   self.assertEqual(db.execute('SELECT shortlist FROM ai_published_v1').fetchone()[0],'{"a": 1}')


 def test_reopened_receipt_has_ids_only(self):
  a=type('A',(),{'data':staticmethod(lambda:([],{'current_search_run':'capture','inventory_review_id':'review'}))})
  d={'id':'one','search_run':'capture','review':'review','version':4}
  with tempfile.TemporaryDirectory() as t:
   path=Path(t)/'owner.sqlite'
   with closing(sqlite3.connect(path)) as db, db, patch.object(AI,'load',return_value=d),patch.object(AI,'rank_snapshot',return_value={'dwelling-key':1}):
    AI.record_published(a,db)
   with closing(sqlite3.connect(str(path))) as db:
    fields=db.execute('SELECT report_id,search_run,review_id,report_version,published_at,shortlist FROM ai_published_v1').fetchone()
    self.assertEqual(fields[:4],('one','capture','review',4));self.assertTrue(fields[4].endswith('+00:00'));self.assertEqual(fields[5],'{"dwelling-key": 1}')
    with patch.object(AI,'load',return_value={**d,'id':'two','review':'other'}):
     AI.record_published(a,db)
    self.assertEqual(db.execute('SELECT COUNT(*) FROM ai_published_v1').fetchone()[0],1)

 def test_panel_hydrates_names_from_archives_without_writing(self):
  with tempfile.TemporaryDirectory() as t:
   path=Path(t)/'receipts'
   class A:
    connect_feedback=staticmethod(lambda:sqlite3.connect(path))
    data=staticmethod(lambda:([],{'current_search_run':'today','inventory_review_id':'review'}))
   reports=[{'id':i,'search_run':'today','review':'review','picks':[{'key':'a','address':'Address A'},{'key':'b','address':'Address B'}]} for i in ('now','then')]
   with closing(A.connect_feedback()) as db,db:
    for report,ranks in zip(reports,({'a':1,'b':2},{'a':2,'b':1})):
     with patch.object(AI,'load',return_value=report),patch.object(AI,'rank_snapshot',return_value=ranks):
      AI.record_published(A,db)
   before=path.read_bytes()
   html=AI.change_panel(A,reports[0],reports)
   self.assertIn('Address A: was #2, now #1.',html)
   self.assertIn('Address B: was #1, now #2.',html)
   self.assertEqual(path.read_bytes(),before)
