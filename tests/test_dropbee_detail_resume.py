import sqlite3, unittest, copy
from dropbee_detail_resume import reconcile, import_guided
from test_dropbee_guided_timeline import T, A
from listing_facts import address_key

URL='https://www.dropbee.au/p/test'
class DetailResumeTest(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(':memory:')
        self.c.executescript("""
        create table monitor_state(name,value);
        insert into monitor_state values('current_search_run','run'),('inventory_review_id','review');
        create table monitor_active_research_scope(run_at,dwelling_key,address,status,payload);
        create table monitor_dossiers(review_id,dwelling_key,guide_low,guide_high);
        create table monitor_supplementary_provider_evidence(fingerprint primary key,dwelling_key,provider,observed_on,source,status,payload);
        create table monitor_active_field_coverage(run_at,dwelling_key,field,status,payload,primary key(run_at,dwelling_key,field));
        create table observations(listing_id,seen_at,source,price_low,price_high);
        insert into observations values('x','2026-11-24T00:00:00+11:00','REA',999000,999000);
        """)
        self.key=address_key(A)
        self.c.execute('insert into monitor_active_research_scope values(?,?,?,?,?)',('run',self.key,A,'OBSERVED_FOR_SALE_UNCONFIRMED','{"campaigns":["x"]}'))
        self.c.execute('insert into monitor_dossiers values(?,?,?,?)',('review',self.key,949000,999000))
        self.q=dict(inventory_run='run',properties=[dict(address=A,dwelling_key=self.key,status='DETAIL_REQUIRED',property_url=URL)])
        self.c.commit()
    def tearDown(self): self.c.close()
    def test_import_skip_recovery_and_preserve_rea(self):
        stale=copy.deepcopy(self.q)
        self.assertEqual(import_guided(self.c,self.q,A,URL,T,'2026-12-14'),'SAVED')
        self.assertEqual(self.q['counts']['missing_timeline'],0)
        self.assertEqual(self.q['properties'][0]['cut_count'],2)
        self.assertEqual(reconcile(self.c,stale),[])
        self.assertEqual(import_guided(self.c,stale,A,URL,'','2026-12-14'),'ALREADY_SAVED')
        self.assertEqual(self.c.execute('select count(*) from monitor_supplementary_provider_evidence').fetchone()[0],1)
        self.assertEqual(self.c.execute('select price_low,price_high from observations').fetchone(),(999000,999000))
        self.assertEqual(self.c.execute('select guide_low,guide_high from monitor_dossiers').fetchone(),(949000,999000))
    def test_wrong_url(self):
        with self.assertRaises(ValueError): import_guided(self.c,self.q,A,URL+'-wrong',T,'2026-12-14')
    def test_wrong_run(self):
        self.q['inventory_run']='old'
        with self.assertRaises(ValueError): reconcile(self.c,self.q)
    def test_invalid_timeline_no_write(self):
        with self.assertRaises(ValueError): import_guided(self.c,self.q,A,URL,'invalid','2026-12-14')
        self.assertEqual(self.c.execute('select count(*) from monitor_supplementary_provider_evidence').fetchone()[0],0)
    def test_future_event(self):
        with self.assertRaises(ValueError): import_guided(self.c,self.q,A,URL,T,'2026-10-01')
