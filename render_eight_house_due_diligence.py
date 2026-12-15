#!/usr/bin/env python3
"""Read-only renderer over validated deep property dossier JSON.
Produces Markdown + standalone local HTML with full source-linked property details.
"""
import datetime,html,json,pathlib,re
ROOT=pathlib.Path(__file__).resolve().parent;D=ROOT/'data';R=ROOT/'reports'
data=json.loads((D/'eight_house_full_due_diligence_20261122.json').read_text())
homes=data['homes']
assert len(homes)==8
def dollar(v):return ('$'+format(round(v),',') if isinstance(v,(int,float)) else 'Not verified')
def esc(v):return html.escape(str(v),quote=True)
def link(url,text):return '<a href="'+esc(url)+'" target="_blank" rel="noopener noreferrer">'+esc(text)+'</a>' if str(url).startswith('https://') else esc(text)
def normkey(x):return re.sub('[^a-z0-9]','',x.lower())
def plain(src):return re.sub(r'(?<!\w)(?=[A-Z])[A-Z]',' ',src).strip() if False else src
def price(h):
 return dollar(h['asking_low_aud'])+('–'+dollar(h['asking_high_aud']) if h['asking_low_aud']!=h['asking_high_aud'] else '')
def prev(h):
 p=h['previous_sold'];return (dollar(p['price'])+' · '+str(p['date'])) if p['price'] is not None else 'Not verified'
def school(h,name):
 return ', '.join(x['name'] for x in h['public_school_mapped'][name]) or 'Not mapped'
def hazard(s):
 if not s:return 'Unknown'
 if 'NO INTERSECTION' in s['status']:return 'No mapped intersection at POINT; not cleared'
 if 'MAPPED' in s['status']:return 'Mapped hazard at address point; investigate'
 return s['status']
def hotspot(h):
 x=h['crime_hotspot_layers']
 if not x:return 'No mapped 2026-Q2 hotspot contour at address point (does not mean zero crime)'
 labels=[]
 for t in x:
  name=re.sub(r'(?<!^)(?=[A-Z])',' ',t['category']).strip()
  dens=t['densities']
  mx=('High Density' if 'High Density' in dens else 'Medium Density' if 'Medium Density' in dens else 'Low Density')
  labels.append(name+': '+mx+' contour among mapped overlaps')
 return '; '.join(labels)
def pct(h):
 x=h['suburb_3_4bed_asking_difference_mid_pct']
 return (f'{abs(x):.1f}% below' if x<0 else f'{x:.1f}% above')+' suburb same-bedroom median (mid-guide only; NOT property discount/valuation)'
def notes_md(h):
 return '\n'.join('- '+x for x in h['flags'])
summary=[
'# Eight house candidates — full property due diligence (NSW First Home Hunter)',
'',
'**Report date:** 22 November 2026, Australia/Sydney. **Method:** existing Mac NSW buyer framework + the house-first 90-minute shortlist + saved NSW Spatial Services, BOCSAR hotspot and school zone polygons + TfNSW next-weekday trips + NSW VG-derived settled transactions + current public suburb median and derived crime data.',
'',
'**Owner hard rules:** Purchase <=$1,000,000; >=3 bedrooms, >=2 bathrooms, >=1 parking; houses first, townhouses second; planned public transport <=90 min EACH direction to central Parramatta. These travel estimates are NOT weekday peak driving times, exact workplace door-time, or school runs.',
'',
'## Executive findings',
'',
'- **Eight provisional houses screened. Zero properties are legally purchase-cleared.** Registered individual titles, property-specific council 10.7 certificates, overland-flow checks, insurance, building/pest, current seller reserve, condition and school eligibility remain open.',
'- **Previous exact recorded sales:** three from VG-derived settled sales, plus two older archived sold adverts. Three subjects have no established matching historic sale in currently available sources. Do not infer a home has never sold.',
'- **Crime rates:** derived suburb recorded incidents per 100,000 (Jul 2025–Jun 2026) using BOCSAR incident records and ABS 2021 populations; suburb-wide, not an address-specific safety probability. BOCSAR property-level hotspot contours are an entirely different measure.',
'- **Property value:** published suburb same-bedroom house medians and same-suburb land-size sale comparables are context, NOT a property-specific current value estimate or proof of a bargain.',
'- **Hazards:** a “no mapped hit at address point” is NOT council flood/overland-flow or bushfire clearance. Risk layers in the framework are recent but some entries date from 17 Nov.',
'- **Leading family-layout candidates for deeper inspection:** 15 Private Circuit (4/2/2) and 63 Private Circuit (4/2/1) in Jordan Springs. 16 Dianella Woodcroft offers a shorter trip but may have community title/fees; 109 Samarai Whalan has a notably higher suburb crime rate and a newly advertised second bathroom requiring approval review. This is an inspection priority, not a recommendation to buy.',
'',
'## Comparison table',
'',
'| House | Asking guide | Layout | Last identified settled sale | 3/4-bed house suburb median | Crime /100k | Flood point | Bushfire point | TfNSW AM/PM |',
'|---|---:|:---:|---|---:|---:|---|---|---:|',
]
for h in homes:
 flood=hazard(h['flood_point']);bush=hazard(h['bushfire_point'])
 summary.append('| '+h['address']+' | '+price(h)+' | '+h['layout']+' | '+prev(h)+' | '+dollar(h['suburb_market']['bedroom_median'])+' | '+f"{h['suburb_crime']['incident_rate_per_100k']:,.0f}"+' | '+flood+' | '+bush+' | '+str(h['planned_public_transport_minutes']['am'])+'/'+str(h['planned_public_transport_minutes']['pm'])+' min |')
summary+=['','## Detailed property dossiers']
for i,h in enumerate(homes,1):
 m=h['suburb_market'];c=h['suburb_crime'];p=h['previous_sold'];ph=h['flood_point'];bh=h['bushfire_point']
 summary+=['',f"### {i}. {h['address']}",'',
 '**Asking price:** '+price(h)+' · **Layout:** '+h['layout']+' · **Land:** '+(str(h['land_area_m2'])+' m² ('+h['land_area_evidence']+')' if h['land_area_m2'] else 'Not verified')+
 ' · **Listing:** '+h['listing_url'],
 '',
 '**Prior sale:** '+prev(h)+'. '+p['date_kind']+'. '+('Source: '+str(p['source']) if p.get('source') else 'No exact sale proof in available records.')+
 (' Earlier sale: '+dollar(p['earlier_advertisement']['sold_price'])+' ('+p['earlier_advertisement']['sold_date']+')' if p.get('earlier_advertisement') else ''),
 '',
 '**Suburb market:** All houses median '+dollar(m['house_median'])+' ('+str(m['house_yoy_pct'])+'% 12-month change); '+
 str(m['bedrooms'])+'-bed house median '+dollar(m['bedroom_median'])+' ('+str(m['bedroom_yoy_pct'])+'% annual, '+str(m['bedroom_sales'])+
 ' sales). '+m['period']+'. '+pct(h)+'. Source: '+m['source'],
 '',
 '**Recorded crime:** '+f"{c['incident_rate_per_100k']:,.1f}"+' incidents per 100,000 (count '+str(c['recorded_incidents'])+
 ', ABS 2021 population '+str(c['census_population_2021'])+'); Jul 2025–Jun 2026, unofficial derived rates. Source: '+c['source']+
 '. **Mapped hotspots (2026 Q2):** '+hotspot(h)+'.',
 '',
 '**Mapped schools:** Public primary — '+school(h,'primary')+'; public secondary — '+school(h,'secondary')+'. '+
 ('**Future mapped schooling (NOT current guarantee):** '+school(h,'future')+'. ' if h['public_school_mapped']['future'] else '')+
 'Verify address eligibility with NSW School Finder and current enrolment policy.',
 '',
 '**Flood and bushfire:** Flood: '+hazard(ph)+(' (checked '+str(ph['checked_on'])[:10]+')' if ph else '')+
 '; bushfire: '+hazard(bh)+(' (checked '+str(bh['checked_on'])[:10]+')' if bh else '')+
 '. Point overlay does not clear the property; request council 10.7 and full site studies.',
 '',
 '**Journey and amenities:** Proposed TfNSW public-transport time: '+str(h['planned_public_transport_minutes']['am'])+' min morning / '+
 str(h['planned_public_transport_minutes']['pm'])+' min evening to central Parramatta. Nearest station: '+
 (str(h['nearest_station']) if h['nearest_station'] else 'Unknown')+' ('+
 (str(h['station_walk_minutes']) if h['station_walk_minutes'] is not None else 'unknown')+' min modelled foot route). Parks: '+
 (', '.join(x['name']+' '+str(round(x['straight_m']))+'m' for x in h['park_nearby'][:3]) if h['park_nearby'] else 'none within queried named POIs')+
 ' — straight-line distance; not verified pedestrian accessibility.',
 '',
 '**Fees/title:** Strata, council rates and water remain '+('unverified' if not any(h['fees'].values()) else str(h['fees']))+
 '. NSW mapped parcel '+str(h['official_address_point']['lotidstring'] or 'unknown')+
 ' ('+h['official_address_point']['status']+'); NOT a registered title search.',
 '',
 '**Recent recorded-sales comparables (land-area matching only; layouts unknown):**']
 for comp in h['completed_sale_comparables_land_only'][:3]:
  summary.append('- '+comp['address']+' — '+dollar(comp['price'])+' settlement '+comp['settlement_date']+
                 '; '+str(comp['area_m2'])+'m², legal '+comp['legal']+'.')
 summary+=['','**Important individual risks and actions:**',notes_md(h)]
 if h.get('indicative_property_model'):
  est=h['indicative_property_model'];num=est.get('estimate',est.get('mid'))
  summary+=['','**Unverified external model:** '+est['model']+' indicative '+dollar(num)+', date '+est['evidence_date']+
             '. '+est['caveat']+' Source: '+est['source']]
 summary+=['','**Decision:** '+h['legal_purchase_status']]
summary+=['','## Sources and research caveats','',
'- NSW VG-derived mirror was indexed privately from nswpropertysalesdata.com and contains settlement transactions, land area and legal reference but NO home bedroom/bathroom count. Same-suburb comparables are NOT professional valuations and can include materially different condition and house designs.',
'- NSW BOCSAR official recorded incident dataset: https://csi.nsw.gov.au/content/dcj/bocsar/bocsar-home/statistics-dashboards/open-datasets/criminal-offences-data.html. Secondary provider rates may use 2021 census population rather than BOCSAR annual population; compare with care.',
'- NSW School Finder: https://education.nsw.gov.au/school-finder ; NSW Spatial Viewer and 10.7 certificate: https://www.planningportal.nsw.gov.au/spatialviewer/ . School performance and NAPLAN for individual catchments were NOT independently verified; do not invent rankings.',
'- All asking prices are advertised, not contract sale prices. No signed agent assurance or complete current licensed REA/Domain market feed.',
'- Public transport is planned central Parramatta trip, not peak driving time or actual destination door, and property point no-hits are not comprehensive council flood/overland-flow assessment.',
'- Source-level JSON: data/eight_house_full_due_diligence_20261122.json. Canonical evidence receipt and dashboard hashes were checked before dossier build.'
]
md=R/'eight_house_full_due_diligence_20261122.md'
md.write_text('\n'.join(summary)+'\n')
CSS="""body{margin:0;background:#f5f7fb;color:#23334a;font:14px/1.55 system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
main{max-width:1320px;margin:0 auto;padding:26px 20px 65px}
header,.overview,.property,.method{background:#fff;border:1px solid #dde4ed;border-radius:14px;margin-bottom:18px;padding:22px}
h1{font-size:28px;line-height:1.2;margin:3px 0 8px}h2{font-size:21px;margin:12px 0}h3{font-size:17px;margin:12px 0}
p{margin:9px 0}a{color:#175b9e}a:hover{text-decoration:underline}
.small{color:#5e6c81;font-size:12px}.muted{color:#5a6980}.metrics{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}
.metric{background:#f1f5f9;border-radius:10px;padding:10px 15px;min-width:150px}
.metric strong{display:block;font-size:18px}
table{border-collapse:collapse;width:100%;font-size:12.5px}td,th{padding:10px;text-align:left;vertical-align:top;border-bottom:1px solid #e3e9f0}
th{background:#eef2f7;color:#25364e}tr:hover td{background:#fafbfd}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(270px,1fr));gap:13px;margin:14px 0}
.panel{background:#f8fafc;border:1px solid #e5ebf1;border-radius:9px;padding:13px}
.label{font-size:11px;font-weight:bold;text-transform:uppercase;letter-spacing:.06em;color:#64748b}
.flag{border-left:3px solid #c4883f;padding:7px 10px;background:#fffbf4;margin:7px 0}
.tag{font-size:11px;border-radius:12px;background:#eef3f7;padding:5px 10px;display:inline-block}
.critical{color:#8b4715}.warn{border-left:3px solid #b47837;padding:13px;background:#fff9ec}
.nav{display:flex;flex-wrap:wrap;gap:10px;margin:15px 0}.nav a{background:#eef4fb;padding:6px 10px;border-radius:8px}
@media print{body{background:#fff}main{max-width:100%;padding:0}header,.overview,.property,.method{break-inside:avoid;border:0;border-bottom:1px solid #ccc;border-radius:0;padding:10px 0}.property{break-before:page}a{text-decoration:none;color:#23334a}}
"""
H=['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>NSW: 8 house due diligence report · 22 Nov 2026</title><style>'+CSS+'</style></head><body><main>']
H+=['<header><div class="small">NSW FIRST HOME HUNTER · EVIDENCE-GATED PROPERTY RESEARCH · 22 NOV 2026</div>',
'<h1>Eight-house due diligence report</h1><p>House-first search up to <strong>$1 million</strong>, minimum <strong>3 bedrooms / 2 bathrooms / 1 parking</strong>, and planned <strong>90 minutes each way</strong> to central Parramatta.</p>',
'<div class="metrics"><div class="metric">Properties analysed<strong>8</strong></div><div class="metric">Previous sales evidenced<strong>5 of 8</strong></div><div class="metric">Verified purchase-ready<strong>0</strong></div><div class="metric">Suburb crime periods<strong>Jul 2025–Jun 2026</strong></div></div>',
'<p class="warn"><b>Interpretation:</b> These are inspection candidates, not buyer-approved houses. Crime counts are suburb-level derived population rates; school zones and flood/bushfire layers are indicative geographic maps, not conclusive legal or safety certifications. Advertised house does not prove Torrens-freehold land. Price medians do not value individual houses.</p>',
'<div class="nav"><a href="buyer_dashboard.html">Full framework dashboard</a><a href="value_rank_current.html">Evidence gate</a><a href="property_search_console.html">Search all candidates</a></div></header>']
H+=['<section class="overview"><h2>Side-by-side comparison</h2><div style="overflow-x:auto"><table><thead><tr><th>Property</th><th>Guide</th><th>3/2/1+</th><th>Last proven sale</th><th>Suburb same-bed median</th><th>Crime per 100k</th><th>Point flood/bushfire</th><th>Public-transit AM/PM</th></tr></thead><tbody>']
for i,h in enumerate(homes):
 H+=['<tr><td><a href="#home'+str(i+1)+'">'+esc(h['address'])+'</a></td><td>'+esc(price(h))+'</td><td>'+esc(h['layout'])+'</td><td>'+esc(prev(h))+'</td><td>'+esc(dollar(h['suburb_market']['bedroom_median']))+'</td><td>'+f"{h['suburb_crime']['incident_rate_per_100k']:,.0f}"+'</td><td>'+esc(hazard(h['flood_point']))+' / '+esc(hazard(h['bushfire_point']))+'</td><td>'+esc(str(h['planned_public_transport_minutes']['am'])+'/'+str(h['planned_public_transport_minutes']['pm']))+' min</td></tr>']
H+=['</tbody></table></div></section>']
for i,h in enumerate(homes,1):
 m=h['suburb_market'];c=h['suburb_crime'];p=h['previous_sold'];ph=h['flood_point'];bh=h['bushfire_point']
 H+=['<section class="property" id="home'+str(i)+'"><div class="small">HOUSE '+str(i)+' OF '+str(len(homes))+' · '+esc(h['suburb'])+'</div><h2>'+link(h['listing_url'],h['address'])+'</h2>',
 '<div class="metrics"><div class="metric">Advertised guide<strong>'+esc(price(h))+'</strong></div><div class="metric">Layout<strong>'+esc(h['layout'])+'</strong></div><div class="metric">NSW mapped parcel / advertised lot<strong>'+esc((str(h['land_area_m2'])+' m²') if h['land_area_m2'] else 'Unknown')+'</strong></div><div class="metric">TfNSW morning / evening<strong>'+esc(str(h['planned_public_transport_minutes']['am'])+'/'+str(h['planned_public_transport_minutes']['pm']))+' min</strong></div></div>',
 '<div class="grid">',
 '<div class="panel"><div class="label">Recorded sale history</div><h3>'+esc(prev(h))+'</h3><p>'+esc(p['date_kind'])+'.</p><p>'+link(p.get('source'),'Sale or source record')+'</p>'+
 ('<p>Earlier published sale '+esc(dollar(p['earlier_advertisement']['sold_price']))+' ('+esc(p['earlier_advertisement']['sold_date'])+')</p>' if p.get('earlier_advertisement') else '')+'</div>',
 '<div class="panel"><div class="label">Suburb market context</div><h3>'+esc(dollar(m['bedroom_median']))+' — '+str(m['bedrooms'])+' bed</h3><p>Annual change '+str(m['bedroom_yoy_pct'])+'%; '+str(m['bedroom_sales'])+' transactions. All-house median '+esc(dollar(m['house_median']))+', annual change '+str(m['house_yoy_pct'])+'%.</p><p class="muted">'+esc(pct(h))+'.</p><p>'+link(m['source'],'REA suburb price source')+' · '+esc(m['period'])+'</p></div>',
 '<div class="panel"><div class="label">Suburb recorded crime (police incidents)</div><h3>'+f"{c['incident_rate_per_100k']:,.0f}"+' / 100k residents</h3><p>'+str(c['recorded_incidents'])+' incidents, ABS 2021 population '+format(c['census_population_2021'],',')+' (Jul 2025–Jun 2026).</p><p>'+link(c['source'],'Derived BOCSAR suburb rate source')+'</p><p><b>Mapped hotspots:</b> '+esc(hotspot(h))+'</p></div>',
 '<div class="panel"><div class="label">Public school catchment polygons</div><p><b>Primary:</b> '+esc(school(h,'primary'))+'</p><p><b>Secondary:</b> '+esc(school(h,'secondary'))+'</p>'+
 ('<p><b>Future school plan, NOT guaranteed current school:</b> '+esc(school(h,'future'))+'</p>' if h['public_school_mapped']['future'] else '')+
 '<p>'+link('https://education.nsw.gov.au/school-finder','Check current NSW School Finder')+'</p><p class="small">No NAPLAN-based school quality score verified.</p></div>',
 '<div class="panel"><div class="label">Flood/bushfire mapped address point</div><p><b>Flood:</b> '+esc(hazard(ph))+' ('+esc((ph or {}).get('checked_on','')[:10])+')</p><p><b>Bushfire:</b> '+esc(hazard(bh))+' ('+esc((bh or {}).get('checked_on','')[:10])+')</p><p><b>NSW map lot:</b> '+esc(h['official_address_point']['lotidstring'] or 'Unavailable')+' · '+esc(h['official_address_point']['status'])+'</p><p class="critical">Not site flood/overland flow or 10.7 certificate clearance.</p></div>',
 '<div class="panel"><div class="label">Commute, parks, carrying costs</div><p><b>Rail station:</b> '+esc(h['nearest_station'] or 'Unknown')+' · '+esc(h['station_walk_minutes'] if h['station_walk_minutes'] is not None else 'Unknown')+' min estimated foot route.</p><p><b>Park POIs:</b> '+esc(', '.join(x['name']+' ('+str(round(x['straight_m']))+'m)' for x in h['park_nearby'][:3]) if h['park_nearby'] else 'Not verified')+'</p><p><b>Strata / council / water:</b> '+esc(', '.join((k+': '+dollar(v)) for k,v in h['fees'].items() if v) or 'All not verified')+'</p><p class="small">No road driving or exact Parramatta office / school drop-off assessment.</p></div>',
 '</div>',
 '<h3>Recent NSW VG-derived settled comparables (land size only)</h3><div style="overflow-x:auto"><table><thead><tr><th>Property</th><th>Completed price</th><th>Settlement</th><th>Approx lot area</th><th>Legal description</th></tr></thead><tbody>']
 for comp in h['completed_sale_comparables_land_only'][:4]:
  H+=['<tr><td>'+esc(comp['address'])+'</td><td>'+dollar(comp['price'])+'</td><td>'+esc(comp['settlement_date'])+'</td><td>'+str(comp['area_m2'])+' m²</td><td>'+esc(comp['legal'])+'</td></tr>']
 H+=['</tbody></table></div><p class="small">Same suburb, roughly similar land. Bedrooms, finishes, quality, true detached tenure and street distance NOT verified. These cannot establish a professional appraisal.</p>',
 '<h3>Critical checks before viewing/offer</h3>']
 for note in h['flags']:H+=['<p class="flag">'+esc(note)+'</p>']
 if h.get('indicative_property_model'):
  a=h['indicative_property_model'];H+=['<p class="flag"><b>Indicative public model:</b> '+esc(a['model'])+' '+esc(dollar(a.get('estimate',a.get('mid'))))+' · '+esc(a['evidence_date'])+' — '+esc(a['caveat'])+' '+link(a['source'],'Source')+'</p>']
 H+=['<p class="warn"><b>Legal purchase status:</b> '+esc(h['legal_purchase_status'])+'</p></section>']
H+=['<section class="method"><h2>Evidence and limitations</h2><p>The source datasets were read directly from this Mac project. NSW VG-derived transaction data are from a third-party mirror, not directly retrieved original certificates; crime rates calculated by independent sources from BOCSAR and ABS 2021 population, and 2026 Q2 police hotspot maps represent neighbourhood contours, not property crime incidents. Public school catchments are mapped polygons and should be checked with the NSW Department of Education for current-year intake.</p>',
'<p>Current REA median bedroom segment (Nov 2025–Oct 2026, except Leumeah Oct 2025–Sep 2026) is a population median—not a subject-specific valuation or a true advertised discount. Some sale comparables can have different bathrooms, lot tenure, improvements and condition. No estimated resale price is asserted without validated property-specific methodology.</p>',
'<p>NSW mapped-point flood/bushfire no-hits do not guarantee absence of local overland flow or insurer exclusions. Obtain site-specific council s10.7 certificates, strata/community title search, solicitor/conveyancer review, seller documentation and independent building/structural assessments before commitment.</p>',
'<p class="small">Generated '+esc(data['generated_at'])+' from local evidence: '+esc('data/eight_house_full_due_diligence_20261122.json')+' · No unattended monitoring/purchase approvals.</p>',
'<p>'+link('https://csi.nsw.gov.au/content/dcj/bocsar/bocsar-home/statistics-dashboards/open-datasets/criminal-offences-data.html','BOCSAR source')+' · '+link('https://www.planningportal.nsw.gov.au/spatialviewer/','NSW Planning Spatial Viewer')+' · '+link('https://www.nsw.gov.au/housing-and-construction/land-values-nsw/how-to-find-property-sales-information','NSW PSI sales')+'</p></section></main></body></html>']
htmlfile=R/'eight_house_full_due_diligence_20261122.html'
htmlfile.write_text(''.join(H),encoding='utf-8')
print('RENDERED_REPORT',md,'chars',md.stat().st_size,'HTML',htmlfile,'chars',htmlfile.stat().st_size)
