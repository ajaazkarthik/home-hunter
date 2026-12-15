import unittest,sys,tempfile,datetime,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
import search_criteria as C
from twice_weekly import area as A
class Discovery(unittest.TestCase):
 def test_radius(self):
  self.assertEqual([C.discovery_radius(m) for m in (60,90,100,120,180)],[80,80,89,107,160])
  self.assertEqual(C.validate(dict(C.DEFAULT,max_commute_minutes=120))['max_commute_minutes'],120)
 def test_actual_preview(self):
  with patch.object(A,'trip_with_fallback',side_effect=AssertionError('preview must not make network calls')):
   for m,n,pending,alln in [(90,556,0,831),(100,603,42,873),(120,676,113,944),(180,786,360,1191)]:
    p=A.preview(m);self.assertEqual((p['qualified'],p['pending'],p['candidates']),(n,pending,alln))
 def test_resume_and_publish(self):
  # Exercise actual build/persistence logic without live API or production files.
  with tempfile.TemporaryDirectory() as t:
   p=Path(t);out=p/'area.json';cache=p/'cache.json';pending=p/'pending.json'
   rows=[dict(suburb='Old',postcode='2000',sal_code='1',lat=-33.8,lon=151.0,straight_km=5,distance_raw=5),dict(suburb='New',postcode='2001',sal_code='2',lat=-34.5,lon=151.0,straight_km=91,distance_raw=91)]
   old=dict(rows[0],pt_minutes=85,pt_legs=2,status='OK',within_90=True)
   original=dict(anchor='Parramatta station',built_at=A.stamp(),journey_date=A.next_weekday().isoformat(),suburbs=[old])
   out.write_text(json.dumps(original));before=out.read_bytes()
   with patch.multiple(A,OUT=out,CACHE=cache,PENDING=pending),patch.object(A,'candidates',return_value=rows),patch.dict(A.SEARCH,max_commute_minutes=120),patch.object(A.commute_official,'load_api_key',return_value='fake'):
    with patch.object(A,'trip_with_fallback',side_effect=TimeoutError) as f:
     with self.assertRaises(RuntimeError):A.build()
     self.assertEqual(f.call_count,1);self.assertEqual(out.read_bytes(),before);self.assertTrue(pending.exists())
    with patch.object(A,'trip_with_fallback',return_value=({'planned_minutes':115,'number_of_legs':2},'suburb centre')) as f:
     doc=A.build();self.assertEqual(f.call_count,1)
     self.assertEqual(doc['within_90'],2);self.assertEqual(doc['radius_km'],107);self.assertFalse(pending.exists())
    with patch.object(A,'trip_with_fallback',side_effect=AssertionError('fresh results must be reused')):
     doc=A.build();self.assertEqual(doc['within_90'],2)
 def test_identity(self):
  x=dict(sal_code='1',postcode='2000',lat=-33.8,lon=151.0)
  self.assertNotEqual(A.identity(x),A.identity(dict(x,lat=-33.81)))
if __name__=='__main__':unittest.main(verbosity=2)
