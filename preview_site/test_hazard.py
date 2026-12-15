import sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if not (ROOT/'property_policy.py').exists():ROOT=Path.home()/'Projects/NSW_First_Home_Hunter'
sys.path[1:1]=[str(ROOT)]
import hazard as H
import glance as G
def home(f='no point hit',b='no point hit',p='Parramatta Local Environmental Plan 2023',*more):
 return dict(data=[('Map screening',f'Flood {f} · bushfire {b} · official mapped address only'),('Mapped zoning at address point',f'R2 Low Density Residential · {p} · location match only')]+list(more))
class X(unittest.TestCase):
 def test_no_hit_needs_coverage(s):
  s.assertEqual(H.flood(home())[:2],('unknown','Not checked'));s.assertEqual(H.flood(home(p='Hornsby Local Environmental Plan 2013'))[0],'clear')
  s.assertEqual(H.flood(home(p='State Environmental Planning Policy (Precincts—Western Parkland City) 2021'))[1],'Part checked')
  s.assertEqual(H.flood(home(),[dict(topic='Flood',level='hold')])[0],'hit');s.assertEqual(H.flood(home(),[dict(topic='Finance',level='hold')])[0],'unknown')
  s.assertEqual(H.flood(home('hit'))[0],'hit');s.assertEqual(H.flood(home('review'))[0],'unknown');s.assertEqual(H.flood(dict(data=[]))[0],'unknown')
 def test_holds(s):
  s.assertEqual(H.holds(home()),set());s.assertEqual(H.holds(home('hit','hit')),{'flood','bushfire'});s.assertEqual(H.holds(home('review','review')),{'mapping'})
  s.assertEqual(H.holds(home('no point hit','no point hit','x',('Property-specific hold','Availability recorded as Under offer'))),set())
  s.assertEqual(H.holds(home('no point hit','no point hit','x',('Property-specific hold','Lot 20 SP67678 contract pp195–197 flood planning'))),{'document'});s.assertEqual(H.holds(home(),True),{'document'})
 def test_say(s):s.assertEqual(H.say({'flood','bushfire'}),'flood warning and bushfire warning')
 def test_unknown_crime_is_not_clear(s):
  t=lambda a,n:G.crime(dict(data=[('High-density contours',f'At point {a} · within 200 m {n} · suburb vs NSW -32.7%')]))
  s.assertEqual(t('none','none'),([],[],-32.7));s.assertEqual(t('unknown','unknown'),(None,None,-32.7));s.assertEqual(t('none','unknown'),([],None,-32.7));s.assertEqual(t('Robbery','Robbery 0.0 m, Theft 12.5 m'),(['Robbery'],['Theft'],-32.7))
if __name__=='__main__':unittest.main()
