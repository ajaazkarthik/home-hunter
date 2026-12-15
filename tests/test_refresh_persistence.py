import json,subprocess,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class PersistenceTests(unittest.TestCase):
 def test_master_exists_and_precedence(self):
  self.assertTrue((ROOT/'MASTER_PROPERTY_RESEARCH.md').is_file())
  for name in ('AGENTS.md','README.md'):
   self.assertIn('MASTER_PROPERTY_RESEARCH.md',(ROOT/name).read_text()[:600])
 def test_plan_all_sources_no_network(self):
  r=subprocess.run([sys.executable,'scheduled_refresh.py','--plan'],cwd=ROOT,capture_output=True,text=True,check=True,timeout=10)
  registry=json.loads((ROOT/'source_registry.json').read_text())
  self.assertEqual(len({x['id'] for x in registry}),len(registry))
  for source in registry:self.assertIn(' '+source['id']+' ',r.stdout)
  for script in ('openlandfabric_refresh.py','integrate_five_sources.py','bowerbird_import.py','free_spatial_sources.py','guided_source_plan.py'):
   self.assertIn(script,r.stdout)
 def test_saved_queue_matches_registry(self):
  d=json.loads((ROOT/'data/guided_source_plan_current.json').read_text())
  registry=json.loads((ROOT/'source_registry.json').read_text())
  self.assertEqual({r['id'] for r in d['sources']},{r['id'] for r in registry})
