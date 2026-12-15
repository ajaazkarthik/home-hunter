#!/usr/bin/env python3
"""Fresh widened 90-minute Parramatta queue from the SAME audited source feed, not separate stale shortlist.

This report is for inspection triage only: NO individual price, legal title, condition,
availability, strata, flood, school or commute gate is certified by inclusion.
"""
import datetime,html,json,pathlib,re
from zoneinfo import ZoneInfo
from property_policy import POLICY,kind,budget_status,OWNER_SEARCH_POLICY
D=pathlib.Path(__file__).resolve().parent/'data';R=D.parent/'reports'
now=datetime.datetime.now(ZoneInfo('Australia/Sydney'))
feed=json.loads((D/'property_first_candidates.json').read_text())
audit=json.loads((D/'search_coverage_audit_current.json').read_text())
if audit['status']!='PASS_KNOWN_ALERT_MESSAGES_AND_CORE_PROPERTIES_ONLY':raise RuntimeError('Source coverage not audited')
near={'westmead':0,'wentworthville':0,'northmead':1,'parramatta':1,'north parramatta':1,'rydalmere':1,'ermington':1,
 'south wentworthville':1,'pendle hill':1,'girraween':1,'mays hill':1,'toongabbie':2,
 'seven hills':2,'merrylands':2,'constitution hill':2,'granville':2,'blacktown':3,
 'doonside':3,'marayong':3,'woodcroft':3,'quakers hill':3,'schofields':3,
 'jordan springs':4,'cranebrook':4,'glenmore park':4,'penrith':4,'kingswood':4,
 'colyton':4,'st marys':4,'st clair':4,'rooty hill':3,'blackett':4,'whalan':4,
 'shanes park':4,'londonderry':4,'tregear':4,'lethbridge park':4,
 'ingleburn':5,'leumeah':5,'kearns':5,'campbelltown':5,'rosemeadow':5,
 'bardia':5,'austral':5,'edmondson park':5}
def suburb(a):
 m=re.search(r',\s*([A-Za-z\- ]+?)\s+(?:NSW\s+)?\d{4}$',str(a))
 return m.group(1).casefold().strip() if m else ''
def recent(r):
 timestamps=[r.get('research_date',''),r.get('alert_date','')]
 dates=[]
 for t in timestamps:
  try:dates.append(datetime.date.fromisoformat(str(t)[:10]))
  except ValueError:pass
 return max(dates) if dates else None
rows=[];held=[];review_holds=[]
for r in feed['rows']:
 place=suburb(r['address']);ty=kind(r)
 if place not in near or ty not in POLICY:continue
 if any(w in str(r.get('status','')).upper() for w in ('SOLD','UNDER_OFFER','UNDER OFFER','WITHDRAWN','DEPOSIT_TAKEN','OFFMARKET','OFF_MARKET')):continue
 try:
  b,ba,c=(int(r.get(x) or 0) for x in ('beds','bathrooms','parking'))
  lo=float(r.get('guide_low') or 0);hi=float(r.get('guide_high') or 0)
 except ValueError:continue
 if (b,ba,c)[0]<3 or ba<2 or c<1:continue
 freshness=recent(r)
 if freshness is None or (now.date()-freshness).days>7:continue
 is_auction=r.get('price_kind')=='AUCTION_OR_NONBINDING_GUIDE'
 if not is_auction and (hi<=0 or hi>OWNER_SEARCH_POLICY['max_purchase_price_aud']):continue
 if is_auction and (lo<=0 or lo>OWNER_SEARCH_POLICY['max_purchase_price_aud']):continue
 detail={
 'address':r['address'],'suburb':place,'type':ty,'layout':f'{b}/{ba}/{c}',
 'guide_low':lo,'guide_high':hi,'price_is_auction_only':is_auction,
 'listing_url':r.get('listing_url',''),'source_date':freshness.isoformat(),'source_alert':r.get('first_party_alert_id',''),
 'status':r.get('feed_screen',''),'risk_notes':str(r.get('risk_notes',''))[:320],
 'readiness':'PRE_INSPECTION ONLY; verify title, contract, accurate price, flood, strata, schools and commute'
 }
 is_conflict=(str(r.get('feed_screen','')).startswith(('HOLD','STALE','PRICE OR TITLE','INACTIVE'))
  or str(r.get('alternative_listing_screen','')).startswith('HOLD')
  or str(r.get('status','')).upper().startswith(('GUIDE_CONFLICT','PRICE_GUIDE_CONFLICT')))
 detail['needs_review']=bool(is_conflict)
 (held if is_auction else review_holds if is_conflict else rows).append(detail)
def order(r):return (0 if r['type']=='House' else 1 if r['type']=='Townhouse' else 2, near[r['suburb']],0 if r['source_alert'] else 1,-datetime.date.fromisoformat(r['source_date']).toordinal(),r['guide_high'])
rows.sort(key=order);held.sort(key=order);review_holds.sort(key=order)
doc={'generated':now.isoformat(),'source':'AUDITED owner first-party REA alerts and individually checked public listing reviews, NOT exhaustive live portal','owner_price_cap':1000000,'within_recommended_price':rows,'review_holds':review_holds,'auction_guide_unbounded_offer_hold':held,'limitations':'Not agent-confirmed; registered title, strata, commute, hazard and contract must be investigated separately'}
(D/'near_parramatta_new_listings_current.json').write_text(json.dumps(doc,indent=2)+'\n')
def esc(s):return html.escape(str(s),quote=True)
def trs(seq):
 out=[]
 for r in seq:
  money='$'+f"{int(r['guide_low']):,}"+('–$'+f"{int(r['guide_high']):,}" if r['guide_high']!=r['guide_low'] and r['guide_high'] else '')
  href=r['listing_url'] if r['listing_url'].startswith('https://') else 'https://www.google.com/search?q='+r['address'].replace(' ','+')
  out.append('<tr><td><a href="'+esc(href)+'">'+esc(r['address'])+'</a></td><td>'+esc(r['type'])+'</td><td>'+esc(r['layout'])+'</td><td>'+esc(money)+'</td><td>'+esc(r['source_date'])+'</td><td>'+esc(r['status'])+'</td><td>'+esc(r['risk_notes'])+'</td></tr>')
 return ''.join(out)
thead='<thead><tr><th>Address</th><th>Type</th><th>Layout</th><th>Guide (not sale)</th><th>Source date</th><th>Review status</th><th>Unresolved notes</th></tr></thead>'
htmltext='''<!doctype html><html><head><meta charset="utf-8"><title>Fresh near Parramatta family property leads</title><style>body{font:14px system-ui;margin:25px;color:#283444;background:#f7f9fc}table{border-collapse:collapse;width:100%;background:white}td,th{padding:9px;border-bottom:1px solid #ddd;vertical-align:top}th{text-align:left;background:#e9eef5}a{color:#17538e}h2{margin-top:30px}</style></head><body><h1>House-first family homes within Parramatta 90-minute target · recently reviewed</h1><p><strong>Hard cap A$1 million all property types, layout 3/2/1, with family houses first, expanded through Jordan Springs and comparable locations. Planned commuter routes still require individual checks.</strong> This is a dated, source-linked inspection queue, NOT a full market feed, valuation, or clearance to offer. Includes every known matching alert after authenticated Gmail reconciliation of all REA categories.</p>'''
htmltext+='<h2>Price-guided homes under A$1m ('+str(len(rows))+')</h2><table>'+thead+'<tbody>'+trs(rows)+'</tbody></table>'
htmltext+='<h2>Other available guides needing extra verification ('+str(len(review_holds))+')</h2><table>'+thead+'<tbody>'+trs(review_holds)+'</tbody></table>'
htmltext+='<h2>Auction guide only — reserve could exceed budget ('+str(len(held))+')</h2><table>'+thead+'<tbody>'+trs(held)+'</tbody></table>'
htmltext+='</body></html>'
(R/'near_parramatta_fresh_listings.html').write_text(htmltext)
print('FRESH_NEAR_PARRAMATTA',len(rows),'priced inspection candidates',len(review_holds),'additional holds',len(held),'auction holds; report',R/'near_parramatta_fresh_listings.html')
