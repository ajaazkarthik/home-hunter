#!/usr/bin/env python3
"""Fail-closed, dated discovery coverage audit for authorized first-party REA alerts.

Every recommendation refresh must carry a current-day authenticated Gmail search manifest.
This does not guarantee full listing-market coverage: no licensed complete REA/Domain feed.
"""
import datetime,json,pathlib,re,sys,hashlib
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
D=ROOT/'data';today=datetime.datetime.now(ZoneInfo('Australia/Sydney')).date().isoformat()
def norm(s):return re.sub(r'[^a-z0-9]','',re.sub(r'\bnsw\b','',str(s).casefold()))
def fail(message):raise SystemExit('COVERAGE_BLOCKED: '+message)
manifest=json.loads((D/'property_discovery_coverage_manifest_current.json').read_text())
if manifest.get('checked_on')!=today:fail('Fresh same-day authenticated Gmail manifest required; never reuse outdated alert coverage')
alerts=json.loads((D/'rea_saved_search_alerts_latest.json').read_text())
feed=json.loads((D/'property_first_candidates.json').read_text())
expected=set(manifest['known_saved_search_email_ids']);actual=set(alerts['imported_email_ids'])
missing=sorted(expected-actual)
if missing:fail('Saved-search email IDs were located but NOT imported: '+repr(missing))
if sum(a.get('new_to_market_alerts_found',0) for a in manifest['accounts'])!=len(expected):fail('Manifest count differs from retrieved IDs')
for cat in manifest['required_saved_search_categories']:
 if not any(cat.casefold() in r.get('source_saved_search','').casefold() for r in alerts['candidates']):
  fail('No imported evidence for REA saved-search category '+cat)
from property_policy import POLICY,OWNER_SEARCH_POLICY
if OWNER_SEARCH_POLICY['max_purchase_price_aud']!=1000000 or OWNER_SEARCH_POLICY['max_commute_minutes_each_way']!=90 or any(p['stretch']!=1000000 for p in POLICY.values()):fail('Owner price/commute policy is outdated')
by_address={norm(x['address']):x for x in feed['rows']};seen=[]
for item in manifest['core_regression_properties']:
 r=by_address.get(norm(item['address']))
 if not r:fail('Missing known relevant property: '+item['address'])
 if r.get('property_type_screen')!=item['expected_type'] or int(r.get('beds') or 0)!=item['expected_beds'] or int(r.get('bathrooms') or 0)!=item['expected_bathrooms']:
  fail('Invalid type or room count for '+item['address'])
 if item.get('expected_reject') and not r.get('budget_screen','').startswith('REJECT'):
  fail('Failed to reject <2 bathroom case '+item['address'])
 if item.get('expected_auction') and r.get('price_kind')!='AUCTION_OR_NONBINDING_GUIDE':
  fail('Auction guide wrongly treated as firm capped price '+item['address'])
 if 'expected_max_price_aud' in item and (int(float(r.get('guide_high') or 0))>item['expected_max_price_aud'] or not r['budget_screen'].startswith('BUDGET PASS')):
  fail('Known Westmead $799k lead not budget classified '+item['address'])
 seen.append({'address':r['address'],'type':r['property_type_screen'],'budget_status':r['budget_screen'],'status':r['feed_screen']})
result={'checked_on':datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(),'status':'PASS_KNOWN_ALERT_MESSAGES_AND_CORE_PROPERTIES_ONLY','imported_verified_ids':len(expected),'source_categories':manifest['required_saved_search_categories'],'feed_rows':len(feed['rows']),'core_properties':seen,'warnings':manifest['limitations'],'feed_sha256':hashlib.sha256((D/'property_first_candidates.json').read_bytes()).hexdigest()}
p=D/'search_coverage_audit_current.json';p.write_text(json.dumps(result,indent=2)+'\n')
print('COVERAGE PASS',len(expected),'authenticated REA alert IDs',len(seen),'core regression leads',len(feed['rows']),'total leads; NOT exhaustive public market')
