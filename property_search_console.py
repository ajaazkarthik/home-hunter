#!/usr/bin/env python3
"""Owner local browser workbench. Uses authorized, dated local source records only.

This console does not itself navigate, scrape or index REA/Domain. Link opening is a
direct user-initiated browser action. The pipeline's provider-source evidence
and current budget policy control candidate display; no purchase certification.
"""
import datetime,html,json,pathlib
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';R=ROOT/'reports'
data=json.loads((D/'near_parramatta_new_listings_current.json').read_text())
source=json.loads((D/'search_coverage_audit_current.json').read_text())
policy=json.loads((D/'owner_search_policy_current.json').read_text())
rows=[]
for category,key in [('Priced','within_recommended_price'),('Needs review','review_holds'),('Auction guide','auction_guide_unbounded_offer_hold')]:
 for x in data[key]:
  rows.append({'address':x['address'],'suburb':x['suburb'],'type':x['type'],
   'beds_baths_parking':x['layout'],'guide_low':x['guide_low'],'guide_high':x['guide_high'],
   'price_kind':category,'url':x['listing_url'],'research_date':x['source_date'],
   'status':x['status'],'notes':x['risk_notes'],
   'confidence':'Unverified agent availability/title; source page/email still needs latest confirmation'})
payload=json.dumps(rows,ensure_ascii=True,separators=(',',':')).replace('</','<\\/')
top=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Property Search Console · Owner listings</title>
<style>
:root{{--bg:#f5f7fb;--ink:#253247;--muted:#68778d;--brand:#1f5ba7}}
*{{box-sizing:border-box}} body{{margin:0;padding:26px;font:14px/1.5 system-ui,-apple-system,sans-serif;background:var(--bg);color:var(--ink)}}
main{{max-width:1380px;margin:0 auto}} h1{{margin:0 0 6px;font-size:28px}} .sub{{color:var(--muted);margin-bottom:20px}}
header,.filters,.results{{background:#fff;border:1px solid #dde5ef;border-radius:13px;padding:17px;margin-bottom:15px}}
.summary{{display:flex;gap:16px;flex-wrap:wrap}} .stat{{min-width:165px;border-radius:10px;background:#f3f6fb;padding:13px}} .stat strong{{display:block;font-size:23px}}
.filters{{display:flex;gap:12px;flex-wrap:wrap;align-items:end}}label{{display:block;font-weight:600;font-size:12px}} input,select{{padding:10px;border:1px solid #c5cfdb;border-radius:8px;min-width:145px;font:inherit}}input[type=search]{{min-width:260px}}
table{{border-collapse:collapse;width:100%;font-size:13px}}td,th{{text-align:left;padding:10px;border-bottom:1px solid #e8edf3;vertical-align:top}}th{{background:#f3f6fa}}a{{color:var(--brand);text-decoration:none}}a:hover{{text-decoration:underline}}
.muted{{color:var(--muted);font-size:12px}}.hold{{color:#875b14}}.note{{color:#66758d;font-size:12px}}.scroll{{overflow:auto}}.foot{{margin:15px 0;color:var(--muted)}}
</style></head><body><main><header><h1>Family-home search console</h1><p><a href="housing_review_current.html"><strong>Open the current property and condition review</strong></a> for later contract findings, inspection issues and submitted listings. This screen uses historical data.</p>
<p class="sub">Westmead & nearby suburbs first · original alerts + independently reviewed listings · {html.escape(data['generated'][:16])} Sydney</p>
<div class="summary">
<div class="stat"><span>Budget maximum</span><strong>$1,000,000</strong></div>
<div class="stat"><span>Priced candidates</span><strong>{len(data['within_recommended_price'])}</strong></div>
<div class="stat"><span>Review holds</span><strong>{len(data.get('review_holds',[]))}</strong></div><div class="stat"><span>Auction holds</span><strong>{len(data['auction_guide_unbounded_offer_hold'])}</strong></div>
<div class="stat"><span>Saved-search alerts checked</span><strong>{source['imported_verified_ids']}</strong></div>
</div>
<p><strong>PRIMARY REA snapshot 24 Nov 2026:</strong> <a href="REA_MASTER_SCREENING_CONSOLE_20261124.html">2,967-property current master inventory</a> · <a href="REA_MASTER_DETAILED_REPORT_20261124.html">Dated screening report</a> · <a href="REA_MASTER_DETAILED_REPORT_20261124.pdf">PDF report</a> · <a href="REA_MASTER_DUE_DILIGENCE_MAP_20261124.html">Source-backed property map</a>. This older console uses the historical $1m/90min policy; use the REA master for current category-specific price and commute limits.</p>
<p><a href="eight_house_full_due_diligence_20261122.pdf">Full eight-house PDF (20 pages)</a> · <a href="eight_house_full_due_diligence_20261122.html"><strong>View the eight-house full due diligence report: sale history, suburb prices, crime, schools, flood, bushfire and recent comparable sales</strong></a></p>
<p class="note">Click an address to open the original listing yourself. This console filters the currently authorised local source snapshot; it does not claim to show the complete live market. Auction guides may exceed budget. No property is legally cleared.</p></header>
<div class="filters"><div><label for="q">Suburb or street</label><input id="q" type="search" placeholder="Westmead, Ermington, Wentworth…"></div>
<div><label for="type">Property type</label><select id="type"><option value="">All</option><option>House</option><option>Townhouse</option><option>Apartment</option></select></div>
<div><label for="max">Maximum published guide</label><select id="max"><option value="1000000">$1,000,000</option><option value="900000">$900,000</option><option value="850000">$850,000</option><option value="800000">$800,000</option></select></div>
<div><label for="guides">Guide type</label><select id="guides"><option value="">All</option><option value="Priced">Normal advertised prices</option><option value="Needs review">Needs review / price conflict</option><option value="Auction guide">Auction guides only</option></select></div>
<div><label for="sort">Sort</label><select id="sort"><option value="local">Near Parramatta first</option><option value="price">Lowest guide first</option><option value="new">Newest observed first</option></select></div>
</div>
<section class="results"><h2 id="count">Matching listings</h2><div class="scroll"><table>
<thead><tr><th>Address</th><th>Type</th><th>Advertised guide</th><th>Layout</th><th>Evidence date</th><th>Unresolved checks</th></tr></thead>
<tbody id="results"></tbody></table></div></section>
<p class="foot">This search console is local and offline. Price/availability, exact building-title, strata funds, flood and school zone, and commute to exact office require separate current verification.</p>
</main><script>
const list={payload};
const $=s=>document.querySelector(s);
const controls=['#q','#type','#max','#guides','#sort'];
function m(n){{return n ? new Intl.NumberFormat('en-AU',{{style:'currency',currency:'AUD',maximumFractionDigits:0}}).format(n) : 'Unknown'}}
function render(){{
 let q=$('#q').value.trim().toLowerCase(),type=$('#type').value,lim=Number($('#max').value),guide=$('#guides').value,mode=$('#sort').value;
 let filtered=list.filter(x=>(!q||x.address.toLowerCase().includes(q))&&(!type||x.type===type)&&(!guide||x.price_kind===guide)&&Number(x.guide_low||0)<=lim&&(x.price_kind==='Auction guide'||Number(x.guide_high||0)<=lim));
 if(mode==='price')filtered.sort((a,b)=>(a.guide_low||99999999)-(b.guide_low||99999999));
 if(mode==='new')filtered.sort((a,b)=>b.research_date.localeCompare(a.research_date));
 $('#count').textContent=filtered.length+' matching properties · dated and unverified';
 const table=$('#results');table.replaceChildren();
 for(let x of filtered){{
   const tr=document.createElement('tr');
   function cell(str){{const td=document.createElement('td');td.textContent=str;tr.append(td);return td;}}
   const td=document.createElement('td'),anchor=document.createElement('a');anchor.textContent=x.address;anchor.href=x.url.startsWith('https://')?x.url:'#';anchor.rel='noopener noreferrer';anchor.target='_blank';td.append(anchor);tr.append(td);
   cell(x.type);cell(m(x.guide_low)+(x.guide_high!==x.guide_low?'–'+m(x.guide_high):'')+(x.price_kind==='Auction guide'?' (auction)': ''));
   cell(x.beds_baths_parking);cell(x.research_date);cell(x.status+' — '+x.notes.slice(0,135));
   table.append(tr);
 }}
}}
controls.forEach(s=>$(s).addEventListener('input',render));render();
</script></body></html>'''
R.mkdir(exist_ok=True)
p=R/'property_search_console.html';p.write_text(top,encoding='utf8')
print('CONSOLE_CREATED',p.resolve(),len(rows),'listing records',p.stat().st_size,'bytes')
