import unittest, datetime, json, tempfile, sqlite3, io, contextlib, signal
from pathlib import Path
from unittest.mock import patch
from twice_weekly import enrich,rea_search as rs
import buyer_rules as rules, opportunity_review as rank, property_monitor as pm
from property_incremental import retry_due
from listing_facts import price_parse

def sample():
    return dict(category='house',address='Sample',guide=price_parse('$800,000'),strict={'result':'WITHIN SCREEN','failed':[],'missing':[]},
        fields={'layout':{'value':[3,1,1]}},market={'listing_text':1200,'negotiation':dict(available=True,target_price=790000,opening_offer=775000)},
        notes=[{'check':'crime_hotspots','source':'BOCSAR','date':'2026-12-07','summary':{str(i):{'mapped_density':[]} for i in range(11)}}],
        nearby_crime_hotspots={'status':'CHECKED','categories':[]},availability='For sale')

class OwnerReview(unittest.TestCase):
    def test_construction(self):
        for phrase in ['House & land package','House and land package','To be built','Demolish and rebuild','Vacant land','Off the plan','KDR','knock-down rebuild','uninhabitable','fire damaged','off–the–plan','house + land package']:
            with self.subTest(phrase=phrase):
                d=sample()
                d['market']['works']=rules.signals(phrase)
                d['market']['condition_words']=enrich.hits(phrase,enrich.CONDITION)
                d['opportunity']=rank.assess(d)
                rules.protect(d)
                self.assertEqual(d['opportunity']['lane'],'WATCH')
                self.assertFalse(d['market']['negotiation']['available'])
    def test_context(self):
        for phrase in ['Sydney Metro (under construction)','Not a knockdown','No demolition required','A completed house, not a house & land package']:
            self.assertEqual(rules.signals(phrase),[])
        self.assertIn('vacant land',rules.signals('Not a knockdown. Vacant land.'))
    def test_missing_description(self):
        d=sample()
        d['market']['listing_text']=0
        self.assertEqual(rank.assess(d)['lane'],'VERIFY')
        d['market'].update(listing_text=300,outgoing_evidence={'description_captures':[{'coverage':'EXCERPT_ONLY'}]})
        self.assertEqual(rank.assess(d)['lane'],'VERIFY')
    def test_priced_auction(self):
        d=sample()
        d['campaigns']=[dict(listing_id='1234',observations=[{'auction':'Auction Sat 19 Dec'}])]
        rules.annotate(d)
        self.assertTrue(d['guide']['auction_guide'])
        d['opportunity']=rank.assess(d)
        self.assertEqual(d['opportunity']['lane'],'CONDITIONAL')
        self.assertEqual(d['strict']['result'],'PENDING')
        rules.protect(d)
        self.assertNotIn('opening_offer',d['market']['negotiation'])
    def test_currency_free(self):
        for guide,lo in [('990,000 to 1,050,000',990000),('800,000-850,000',800000),('930,000 - $970,000',930000)]:
            self.assertEqual(price_parse(guide)['lower_aud'],lo)
        self.assertIsNone(price_parse('600 m² land, contact agent')['lower_aud'])
    def test_latest_observation(self):
        d=sample()
        d['campaigns']=[dict(observations=[{'auction':'Auction Sat'},{'auction':''}])]
        self.assertEqual(rules.auction_text(d),'')
    def test_million(self):
        for k in ('house','townhouse'):
            for lo,hi in [(780000,800000),(800000,1000000),(1000000,1000000),(995000,1100000),(1000001,1000001),(None,None)]:
                n=enrich.negotiation(k,lo,hi,{},dict(days_seen=0,drop_pct=0),{},[])
                if n['available']:
                    self.assertLessEqual(max(n['target_price'],n['opening_offer']),1000000)
                if lo==1000000:self.assertTrue(n['available'])
                if lo is None or hi>1000000:self.assertFalse(n['available'])
    def test_current_guide_only(self):
        d=sample()
        d['campaigns']=[{'advertised_price':'$1,000,000','observations':[{'price_low':1500000},{'price_low':1000000}]}]
        d['guide']=price_parse('$1,000,000')
        rules.annotate(d)
        self.assertEqual(d['negotiation']['lower_gap_aud'],200000)
        self.assertEqual(d['negotiation']['maximum_aud'],1000000)
    def test_ranking(self):
        d=sample()
        base=rank.assess(d)['score']
        d['market']['station']={'route_km':8}
        d['market']['outgoing_evidence']={'annual_total_aud':18000}
        self.assertLess(rank.assess(d)['score'],base)
    def test_hold_overrides(self):
        d=sample()
        d['availability']='Under offer'
        d['opportunity']=rank.assess(d)
        rules.protect(d)
        self.assertFalse(d['market']['negotiation']['available'])
        self.assertEqual(d['opportunity']['lane'],'HOLD')
    def test_retry(self):
        n=[dict(date='2026-12-06',severity='unavailable')]
        self.assertTrue(retry_due(n,'parcel',None,datetime.date(2026,12,14)))
        self.assertFalse(retry_due(n,'commute',None,datetime.date(2026,12,14)))
        self.assertFalse(retry_due(n,'commute',True,datetime.date(2026,12,7)))
    def test_page_slots(self):
        rows=[dict(listing_id=i) for i in range(24)]
        self.assertEqual(rs.page_audit(25,1,rows,'')['missing'],1)
        self.assertEqual(rs.page_audit(25,1,rows,'<article data-testid="ProjectCard">')['missing'],0)
        self.assertEqual(rs.page_audit(25,1,rows+rows[:1],'')['duplicates'],1)
    def test_bad_pages(self):
        old=signal.getsignal(signal.SIGTERM)
        self.addCleanup(signal.signal,signal.SIGTERM,old)
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)
            (p/'search_latest.json').write_text('last-good')
            def db():
                c=sqlite3.connect(':memory:')
                c.execute('CREATE TABLE runs(a,b,c,d,e)')
                return c
            with patch.multiple(rs,DATA=p,PROGRESS=p/'progress',SNAP=p/'snap',load=lambda x:dict(suburbs=[dict(suburb='Test',postcode='2000',within_90=True,pt_minutes=20)]),db=db,record=lambda *args:None),patch.multiple(rs.brave_page,front_app=lambda:None,close=lambda *a:None,read=lambda *a,**k:(1,'Showing 1 – 2 of 2 properties'+' '*350,'')),patch.object(rs.time,'sleep'),patch.object(pm,'sync') as sync,contextlib.redirect_stdout(io.StringIO()):
                for mode,cap,status in [('suburbs',1,'INCOMPLETE'),('regions',1,'INCOMPLETE'),('suburbs',0,'PAGE_CAP')]:
                    doc=rs.run(max_pages=cap,mode=mode,regions=['Western Sydney'])
                    self.assertEqual(doc['status'],status)
                    self.assertEqual((p/'search_latest.json').read_text(),'last-good')
                sync.assert_not_called()
