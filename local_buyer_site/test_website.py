import http.client, os, re, sqlite3, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from urllib.parse import urlencode
HERE=Path(__file__).resolve().parent
class Website(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.temp=tempfile.TemporaryDirectory();cls.db=Path(cls.temp.name)/'feedback.sqlite'
  cls.port=18792
  cls.proc=subprocess.Popen([sys.executable,str(HERE/'server.py'),'--port',str(cls.port)],env={**os.environ,'BUYER_FEEDBACK_DB':str(cls.db),'HOME_HUNTER_READ_ONLY':'1'},stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  for _ in range(40):
   try:
    if cls.req('GET','/health')[0]==200:break
   except OSError:pass
   time.sleep(.2)
  else:raise RuntimeError('Server did not start')
 @classmethod
 def tearDownClass(cls):
  cls.proc.terminate();cls.proc.wait(timeout=8);cls.temp.cleanup()
 @classmethod
 def req(cls,method,url,body=None,headers=None):
  c=http.client.HTTPConnection('127.0.0.1',cls.port,timeout=10)
  try:
   c.request(method,url,body,headers or {});r=c.getresponse();return r.status,r.read().decode(),dict(r.getheaders())
  finally:c.close()
 def test_01_coverage(self):
  import json
  s,b,_=self.req('GET','/health');self.assertEqual(s,200)
  j=json.loads(b);self.assertEqual(j['active'],685);self.assertEqual(j['total'],768);self.assertEqual(j['ranked'],172);self.assertEqual(j['written_current'],172)
  for g,n in [('House',104),('Townhouse',68),('all',685),('other',513),('Under offer',83)]:
   s,b,_=self.req('GET','/?'+urlencode({'group':g}));self.assertEqual(s,200);self.assertEqual(b.count('<article class="property">'),n)
 def test_02_detail(self):
  s,b,_=self.req('GET','/?group=all&q=Stewart+Street');self.assertEqual(s,200);self.assertIn('20/46 Stewart Street',b)
  s,b,_=self.req('GET','/?group=House&q=Bardia');self.assertEqual(s,200);self.assertIn('6 Brallos Street',b)
  link=re.search(r'href="(/property\?[^"]+)">6 Brallos Street',b).group(1).replace('&amp;','&')
  s,b,_=self.req('GET',link);self.assertEqual(s,200);self.assertIn('Buyer assessment',b);self.assertIn('Pros',b);self.assertIn('Cons',b);self.assertIn('2019',b);self.assertIn('Save feedback',b)
  key=re.search(r'name="key" value="([^"]+)"',b).group(1);token=re.search(r'name="csrf" value="([^"]+)"',b).group(1)
  payload=urlencode({'key':key,'csrf':token,'return':'property','category':'Needs investigation','note':'Test-only feedback <script>alert(1)</script>'})
  h={'Content-Type':'application/x-www-form-urlencoded','Origin':f'http://127.0.0.1:{self.port}'}
  s,_,head=self.req('POST','/feedback',payload,h);self.assertEqual(s,303)
  s,b,_=self.req('GET','/feedback');self.assertEqual(s,200);self.assertIn('Test-only feedback &lt;script&gt;',b);self.assertNotIn('<script>alert(1)</script>',b)
  with sqlite3.connect(self.db) as c:
   x=c.execute('select address,rank_at_review,group_at_review from feedback').fetchone();self.assertEqual(x,('6 Brallos Street, Bardia',8,'House'))
  s,_,_=self.req('POST','/feedback',payload.replace(token,'bad'),h);self.assertEqual(s,403)
  s,_,_=self.req('POST','/feedback',payload,{**h,'Origin':'https://example.com'});self.assertEqual(s,403)
  s,_,_=self.req('GET','/health',headers={'Host':'example.com'});self.assertEqual(s,403)
 def test_03_unknown(self):
  s,b,_=self.req('GET','/property?key=notfound');self.assertEqual(s,404)
if __name__=='__main__':unittest.main(verbosity=2)
