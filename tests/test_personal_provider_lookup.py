import json,tempfile,unittest
from pathlib import Path
from personal_provider_lookup import validate_receipt,save
def receipt():
    return {'closed':True,'results':[{'route':'LIGHTPANDA_HEADLESS','reason':'SUCCESS','task':'EXACT_ADDRESS_VALUATION','status':200,'address':'16 Tyler Street, Jordan Springs','stableSamples':4,'low':1030000,'mid':1140000,'high':1280000}]}
class PersonalProviderLookup(unittest.TestCase):
    def test_exact_stable_saved(self):
        r=validate_receipt(receipt(),'16 Tyler Street','Jordan Springs','2747')
        self.assertEqual(r['mid'],1140000)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'observations.json';p.write_text('{"records":[{"status":"historical"}]}')
            save(r,p);saved=json.loads(p.read_text())
            self.assertEqual(len(saved['records']),2)
            self.assertEqual(saved['records'][1]['address'],'16 Tyler Street, Jordan Springs NSW 2747')
    def test_invalid_receipts(self):
        for field,value in [('address','18 Tyler Street, Jordan Springs'),('stableSamples',3),('mid',0),('status',403),('route','WEBKIT_HEADLESS')]:
            r=receipt();r['results'][0][field]=value
            with self.assertRaises(ValueError):validate_receipt(r,'16 Tyler Street','Jordan Springs','2747')
        r=receipt();r['closed']=False
        with self.assertRaises(ValueError):validate_receipt(r,'16 Tyler Street','Jordan Springs','2747')
