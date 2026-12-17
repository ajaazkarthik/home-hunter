import hashlib, json, plistlib, re, sqlite3, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode
import scheduler as sc
from test_website import Website
class Centre(Website):
 def test_04_inventory(self):
  for scope in ('current','history'):
   s,b,_=self.req('GET','/movements?scope='+scope+'&move=all')
   self.assertEqual(s,200)
   match=re.search(r'Movement overview · ([\d,]+) listing campaigns \(one per listing ID\); (latest capture only|all historical captures)\.',b)
   self.assertIsNotNone(match,'Movement screen should identify the scoped campaign count')
   self.assertEqual(match[2],'latest capture only' if scope=='current' else 'all historical captures')
   n=int(match[1].replace(',',''));self.assertGreater(n,0)
   ids=[]
   for p in range(1,(n+74)//75+1):
    s,b,_=self.req('GET','/inventory?'+urlencode({'scope':scope,'page':p}))
    self.assertEqual(s,200);ids.extend(re.findall(r'href="/listing\?id=([^"]+)"',b))
   self.assertEqual(len(ids),n);self.assertEqual(len(set(ids)),n)
  for lid in ['153006160','152750108','122647762']:
   s,b,_=self.req('GET','/listing?id='+lid);self.assertEqual(s,200);self.assertIn('Campaign price timeline',b);self.assertIn('Search captures',b)
 def test_05_operations(self):
  for path in ['/','/movements','/movements?scope=current&move=all','/movements?scope=history&move=all','/market','/coverage','/database','/database?db=vg&table=sales','/schedules','/job-log?job=search']:
   s,b,_=self.req('GET',path);self.assertEqual(s,200,path)
  for db in ['main','age','intake','pipeline','audit','vg','vg_mirror','feedback']:
   s,b,_=self.req('GET','/database?db='+db);self.assertEqual(s,200)
  s,b,_=self.req('GET','/database?db=main&table=observations&column=listing_id&value=152750108');self.assertEqual(s,200)
  s,b,_=self.req('GET','/database?db=main&table=not_a_table');self.assertEqual(s,404)
 def test_06_schedule_is_read_only_in_tests(self):
  s,b,_=self.req('GET','/schedules');self.assertEqual(s,200)
  token=re.search(r'name="csrf" value="([^"]+)"',b)[1]
  digest=sc.info('search')['digest'];before=sc.actual_calendar('search')
  h={'Content-Type':'application/x-www-form-urlencoded','Origin':f'http://127.0.0.1:{self.port}'}
  p=urlencode({'csrf':token,'job':'search','time':'05:20','day':['1','4'],'digest':digest,'confirm':'yes'},doseq=True)
  s,b,_=self.req('POST','/schedule-change',p,h);self.assertEqual(s,400);self.assertIn('read-only',b)  # the form reaches its handler (16 Dec 2026 fix), and the test copy refuses
  self.assertEqual(sc.info('search')['digest'],digest);self.assertEqual(sc.actual_calendar('search'),before)
  s,b,_=self.req('POST','/schedule-change',p.replace(token,'invalid'),h);self.assertEqual(s,403)
 def test_07_criteria_save_reaches_its_handler_and_is_read_only_in_tests(self):
  import sys;sys.path.insert(0,str(Path(__file__).resolve().parent.parent))  # search_criteria lives in the project folder
  import search_criteria as C
  s,b,_=self.req('GET','/criteria');self.assertEqual(s,200)
  token=re.search(r'name="csrf" value="([^"]+)"',b)[1];dg=re.search(r'name="digest" value="([^"]+)"',b)[1]
  before=C.digest(C.read())
  h={'Content-Type':'application/x-www-form-urlencoded','Origin':f'http://127.0.0.1:{self.port}'}
  s,b,_=self.req('POST','/criteria-change',urlencode({'csrf':token,'digest':dg,'confirm':'yes'}),h);self.assertEqual(s,400);self.assertIn('read-only',b)
  self.assertEqual(C.digest(C.read()),before)
class Schedule(unittest.TestCase):
 def test_calendars(self):
  current={k:sc.info(k) for k in sc.JOBS}
  daily=sc.build('05:20',['0','1','2','3','4','5','6']);self.assertEqual(daily,{'Hour':5,'Minute':20})
  sc.validate_calendars('search',daily,current)
  with self.assertRaises(ValueError):sc.validate_calendars('search',sc.build('07:20',['1']),current)
  with self.assertRaises(ValueError):sc.build('24:00',['1'])
 @patch.dict('os.environ',{'HOME_HUNTER_READ_ONLY':'0'}) # every scheduler call below is replaced with a fake
 def test_apply_and_rollback(self):
  for fail in (False,True):
   with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);ag=root/'agents';ag.mkdir()
    orig={k:sc.path(k).read_bytes() for k in sc.JOBS}
    for k,v in orig.items():(ag/(sc.JOBS[k][0]+'.plist')).write_bytes(v)
    loaded=set(sc.JOBS); failed=[False]
    def info(k):
     raw,d=sc.read(k)
     return dict(schedule=d['StartCalendarInterval'],digest=hashlib.sha256(raw).hexdigest(),loaded=k in loaded,state='not running')
    def actual(k):return sc.normal_calendar(sc.read(k)[1]['StartCalendarInterval'])
    def run(args,check=True):
     k='search'
     if args[0]=='bootout':loaded.discard(k)
     if args[0]=='bootstrap':
      if fail and not failed[0]:failed[0]=True;raise RuntimeError('Injected bootstrap failure')
      loaded.add(k)
    with patch.multiple(sc,ROOT=root,AGENTS=ag,info=info,actual_calendar=actual,run=run):
     h=hashlib.sha256(orig['search']).hexdigest();new=['0','1','2','3','4','5','6']
     # Existing configured program paths refer to actual project, not patched root.
     with patch.object(sc,'read',side_effect=lambda k:(sc.path(k).read_bytes(),plistlib.loads(sc.path(k).read_bytes()))):
      if fail:
       with self.assertRaises(RuntimeError):sc.apply('search','05:20',new,h,'yes')
       self.assertEqual(sc.path('search').read_bytes(),orig['search'])
      else:
       msg=sc.apply('search','05:20',new,h,'yes');self.assertIn('Every day',msg)
       self.assertEqual(actual('search'),(5,20,set(range(7))))
       self.assertTrue(list((root/'backups/website_schedule_changes').glob('*.plist')))
      self.assertIn('search',loaded)
      for k in ('weekly','alerts'):self.assertEqual(sc.path(k).read_bytes(),orig[k])
if __name__=='__main__':unittest.main(verbosity=2)
