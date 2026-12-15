"""Dry run the scheduler in a temp directory, with all collection and browser steps mocked."""
import contextlib,io,unittest,json,tempfile,datetime
from pathlib import Path
from unittest.mock import patch
import twice_weekly_search as schedule
class Integration(unittest.TestCase):
 def check(self,fail):
  with tempfile.TemporaryDirectory() as tmp:
   folder=Path(tmp)
   calls=[]
   def fake(args,cap):
    calls.append(args[0])
    ts=(schedule.now()+datetime.timedelta(seconds=1)).isoformat(timespec='seconds')
    (folder/'search_latest.json').write_text(json.dumps(dict(status='OK',run_at=ts)))
    return 'ERROR' if args[0]==fail else 'OK'
   with patch.multiple(schedule,DATA=folder,LOG=folder/'runs.jsonl',brave_control_allowed=lambda:(True,''),wait_for_weekly=lambda:True,run_step=fake),contextlib.redirect_stdout(io.StringIO()),self.assertRaises(SystemExit):
    schedule.main()
   status=json.loads((folder/'runs.jsonl').read_text())
   self.assertEqual(status['ok'],fail is None)
   self.assertEqual(calls.count('home_review_agent.py'),int(fail is None))
   self.assertEqual(calls.count('property_quality_auditor.py'),2*int(fail is None))
   self.assertEqual(calls.count('market_liquidity_agent.py'),int(fail is None))
   if not fail:self.assertEqual(calls[-8:],['brave_active_description_backfill.py','recent_sales_agent.py','home_review_agent.py','recommendation_outcome_agent.py','property_quality_auditor.py','market_liquidity_agent.py','recommendation_outcome_agent.py','property_quality_auditor.py'])
 def test_success(self):self.check(None)
 def test_failed_search(self):self.check('twice_weekly/rea_search.py')
 def test_partial(self):self.check('brave_active_description_backfill.py')
if __name__=='__main__':unittest.main()
