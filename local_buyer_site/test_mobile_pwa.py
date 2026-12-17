"""Mobile PWA checks with isolated feedback storage; no external network."""
import http.client,json,os,re,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from urllib.parse import urlencode
HERE=Path(__file__).resolve().parent
HOST='test-home.example.ts.net'; LOGIN='test@example.com'
class Mobile(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.tmp=tempfile.TemporaryDirectory();cls.port=18794
  env={**os.environ,'BUYER_FEEDBACK_DB':str(Path(cls.tmp.name)/'feedback.sqlite'),'HOME_HUNTER_READ_ONLY':'1','HOME_HUNTER_TAILSCALE_HOST':HOST,'HOME_HUNTER_TAILSCALE_LOGINS':LOGIN,'AI_AUTO':'0'}
  cls.proc=subprocess.Popen([sys.executable,str(HERE/'server.py'),'--port',str(cls.port)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  for _ in range(100):
   try:
    if cls.req('GET','/health')[0]==200:return
   except OSError:pass
   time.sleep(.2)
  raise RuntimeError('Server failed to start')
 @classmethod
 def tearDownClass(cls):
  cls.proc.terminate();cls.proc.wait(timeout=8);cls.tmp.cleanup()
 @classmethod
 def req(cls,method,path,body=None,headers=None):
  c=http.client.HTTPConnection('127.0.0.1',cls.port,timeout=15)
  try:
   c.request(method,path,body,headers or {});r=c.getresponse();return r.status,r.read(),dict(r.getheaders())
  finally:c.close()
 def test_manifest_assets(self):
  h={'Host':HOST,'Tailscale-User-Login':LOGIN}
  status,body,head=self.req('GET','/',headers=h);self.assertEqual(status,200);self.assertIn(b'/manifest.webmanifest',body);self.assertIn(b'/pwa.js',body);self.assertIn("manifest-src 'self'",head['Content-Security-Policy']);self.assertEqual(head['Cache-Control'],'no-store')
  status,body,head=self.req('GET','/manifest.webmanifest',headers=h);self.assertEqual(status,200);self.assertEqual(json.loads(body)['display'],'standalone')
  for asset in ['/pwa.js','/sw.js','/icon-192.png','/icon-512.png']:
   self.assertEqual(self.req('GET',asset,headers=h)[0],200)
 def test_remote_identity(self):
  for h in [{'Host':HOST},{'Host':HOST,'Tailscale-User-Login':'stranger@example.com'},{'Host':'evil.example','Tailscale-User-Login':LOGIN}]:self.assertEqual(self.req('GET','/health',headers=h)[0],403)
  self.assertEqual(self.req('GET','/health',headers={'Host':HOST,'Tailscale-User-Login':LOGIN})[0],200)
 def test_remote_origin(self):
  h={'Host':HOST,'Tailscale-User-Login':LOGIN,'Content-Type':'application/x-www-form-urlencoded'}
  s,b,_=self.req('GET','/feedback',headers=h);self.assertEqual(s,200)
  token=re.search(rb'name="csrf" value="([^"]+)"',b).group(1).decode()
  form=urlencode({'csrf':token,'key':'__general__','category':'Needs investigation','note':'Mobile test only','return':'inbox'})
  for origin in [None,'null','http://'+HOST,'https://evil.example']:
   self.assertEqual(self.req('POST','/feedback',form,{**h,**({'Origin':origin} if origin is not None else {})})[0],403)
  self.assertEqual(self.req('POST','/feedback',form,{**h,'Origin':'https://'+HOST})[0],303)
if __name__=='__main__':unittest.main(verbosity=2)
