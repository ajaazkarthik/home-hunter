#!/usr/bin/env python3
"""Source-attributed NSW Valuer General-derived completed-sales research reports.

Private non-commercial home-buying research. The complete bank/Cotality report
has NOT been downloaded. An asking price and comparable prices do not establish
legal title, building similarity, actual market valuation or a safe home.
"""
import datetime,html,json,pathlib,statistics
from zoneinfo import ZoneInfo

ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
REPORTS=ROOT/"reports"
DOC=DATA/"valuer_general_sales_20261117.json"
AVM=DATA/"cross_source_evidence_20261117.json"
GOV=DATA/"nsw_official_parcels_current.json"
def E(s):return html.escape(str(s),quote=True)
def dollar(n):
 return ("$"+f"{int(n):,}") if isinstance(n,(int,float)) else "Unknown"
def url(h,txt):
 if not h or not str(h).startswith("https://"):return E(txt)
 return "<a href='"+E(h)+"' target='_blank' rel='noopener noreferrer'>"+E(txt)+"</a>"
def load():return json.loads(DOC.read_text()),json.loads(AVM.read_text()),json.loads(GOV.read_text())
CSS="""body{font-family:Inter,system-ui,Arial,sans-serif;max-width:1200px;margin:16px auto;background:#f5f7fb;color:#1b2a40;padding:16px;font-size:14px;line-height:1.52}header,section{background:white;border:1px solid #dfe5f0;border-radius:12px;padding:20px;margin-bottom:16px}h1{font-size:28px;margin:6px 0}h2{font-size:21px}h3{font-size:16px}.muted{color:#53627c;font-size:12px}.warn{background:#fff8e9;border-left:3px solid #c18422;padding:12px}table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:10px;border-bottom:1px solid #e1e7f0;text-align:left;vertical-align:top}th{background:#f3f6fa}.chip{display:inline-block;background:#edf2fa;border-radius:7px;margin:5px;padding:10px}a{color:#1b60af}small{font-size:12px}.good{color:#165b32}.hold{color:#8b4513}"""
def get_known_layouts():
 return {
 "18 tyler st":{"beds":4,"baths":2,"cars":1,"land":129.3,
  "url":"https://www.realestate.com.au/sold/property-house-nsw-jordan%2Bsprings-150597924",
  "verification":"Public sold listing, NOT government dataset"},
 "25 carcoola way":{"beds":3,"baths":2,"cars":1,"land":174.4,
  "url":"https://www.realestate.com.au/property/25-carcoola-way-jordan-springs-nsw-2747/",
  "verification":"Public listing / agent sold listing, NOT government dataset"},
 "37 carcoola way":{"beds":3,"baths":2,"cars":2,"land":174.4,
  "url":"https://www.realestate.com.au/sold/property-house-nsw-jordan%2Bsprings-148130048",
  "verification":"Public sold listing, NOT government dataset"},
 "49 navy rd":{"beds":3,"baths":2,"cars":1,"land":300.0,
  "url":"https://www.realestate.com.au/property/49-navy-rd-jordan-springs-nsw-2747/",
  "verification":"Property portal attributes, independent check before offer"},
 }
def norm(s):return " ".join(str(s).strip().lower().split())
def match_record(doc,suburb,street,number):
 r=next(x for x in doc["subject_comparisons"] if x["subject"]["suburb"]==suburb)
 # comparse with saved selected closest-size comps
 from valuer_sales import fetch
 rows=fetch(suburb,"2025-01-01")
 for x in rows:
  if norm(x["street"])==norm(street) and str(x["house_number"]).strip()==str(number):
   return x
 return None
def report():
 data,web,gov=load()
 j=next(x for x in data["subject_comparisons"] if x["subject"]["address"].startswith("16 Tyler"))
 candidate=next(x for x in web["properties"] if x["address"].startswith("16 Tyler"))
 gp=next(x for x in gov["properties"] if x["address"].startswith("16 Tyler"))
 exact=gp["cadastre_parcels"][0]
 known=get_known_layouts()
 comparisons=[
 ("18 Tyler St","Jordan Springs","Tyler St","18","NEXT DOOR, same subdivision and almost same land"),
 ("25 Carcoola Way","Jordan Springs","Carcoola Way","25","Same 3 beds/2 baths; land approx 35% bigger"),
 ("37 Carcoola Way","Jordan Springs","Carcoola Way","37","Same 3 beds/2 baths and 2 cars; land approx 35% bigger"),
 ("49 Navy Rd","Jordan Springs","Navy Rd","49","Recent 3-bed sale, but land more than twice as large"),
 ]
 comp=[]
 for title,suburb,street,num,notes in comparisons:
  vg=match_record(data,suburb,street,num)
  if not vg:continue
  layout=known.get(norm(title),{})
  comp.append({"label":title,"address":vg["property_address"],"price":vg["price"],
   "contract_date":vg["contract_date"],"settlement_date":vg["settlement_date"],
   "area_m2":vg["area_m2"],"lot_reference":vg["legal"],
   "beds":layout.get("beds"),"baths":layout.get("baths"),"cars":layout.get("cars"),
   "layout_source":layout.get("url"),"fit_note":notes,"is_actual_vg_derived_completed_sale":True})
 projection={"address":"16 Tyler Street, Jordan Springs NSW 2747","guide_low":879950,"guide_high":929950,
  "guide_mid":904950,"indicative_avm_midpoints":[850000,883000],
  "avm_ordinary_mean":866500,"avm_mean_is_not_formal_valuation":True,
  "government_land_parcel":exact,"completed_sales_comps":comp,
  "market_reference_since_2025_nonSP_residential_sales_n":j["valid_2025_to_2026_nonSP_residence_sales_count"],
  "market_reference_median_not_3bed_specific":j["all_nonSP_residence_sale_median_since_2025"],
  "suburb_outcome_is_not_subject_valuation":True,
  "legal_3bed_2bath_status":"Advertised 3 bedrooms and 2 bathrooms; legal building approvals NOT checked",
  "tenancy_status":"Leased Sept 2026 per listing history: vacant possession NOT verified",
  "structure_settlement":"Penrith Jordan Springs East settlement issues require lot-specific s10.7/engineering investigation",
  "title_and_estate_fees":"Government parcel confirms Lot 7 DP1205411 spatial reference only. Legal title, restrictions/easements and estate levies NOT verified.",
  "insurance_rates":"NOT RETRIEVED",
  "flood":"Council s10.7 and overland flood mapping NOT VERIFIED",
  "commute":"NO real AM and PM peak commute measured door-to-door",
  "condition":"Building/pest/structural inspection NOT CONDUCTED",
  "research_conclusion":"Indicative relative pricing evidence: neighbour's 4-bed on 129.3m2 completed at $950k; two 3-bed/2-bath 174.4m2 sales completed at $900k in 2025. A 3-bed/2-bath smaller-lot subject guide $880k-$930k is NOT a proven bargain. Investigate near the low end rather than assume upper guide is warranted, subject to physical condition, actual layout, vacant possession and lot restrictions.",
  "negotiation_framework":"A buyer might investigate an initial offer around $875k-$900k only AFTER contract, independent inspection, title, engineering and finance; this is NOT a professional market valuation or recommendation to buy.",
  "full_cotality_pdf_acquired":False,"bank_report_provider":"Police Bank / Cotality contact details required; no contact consent given",
  "evidence_provenance":"NSW Valuer General PSI-derived sales via nswpropertysalesdata.com 16 Nov 2026 archive, with 2025-2026 public listings for bed/bath confirmation."
 }
 output=DATA/"tyler_independent_valuation_research_20261117.json"
 output.write_text(json.dumps(projection,indent=2)+"\n",encoding="utf8")
 markup=["<!doctype html><html><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><style>"+CSS+"</style><title>Independent property valuation research: 16 Tyler Street</title></head><body>"]
 markup.append("<header><small>NSW FIRST HOME HUNTER / PROPERTY RESEARCH / 17 NOV 2026</small><h1>16 Tyler Street, Jordan Springs</h1><p>Independent completed-sales research using NSW Valuer General-derived public records. <strong>NOT A COTALITY / POLICE BANK PDF, FORMAL VALUATION, OR PROPERTY INSPECTION.</strong></p>")
 for title,val in [("Vendor guide","$879,950–$929,950"),("Government parcel","Lot 7 / DP1205411"),("Lot size","129.587 m²"),("3-bed/2-bath comps","$900k (2025)")]:
  markup.append("<span class='chip'><strong>"+E(title)+"</strong><br>"+E(val)+"</span>")
 markup.append("</header>")
 markup.append("<section><h2>Comparable completed sales</h2><p>Official-derived PSI price/date/lot-size records; layouts checked separately using public sold advertisements. Not professionally adjusted for home condition or bedrooms.</p><table><tr><th>Address and fit</th><th>Completed price</th><th>Official land</th><th>Beds / baths / parks*</th><th>Contract, settlement</th></tr>")
 for c in comp:
  attrs=f"{c['beds']}/{c['baths']}/{c['cars']}" if c["beds"] else "Not verified"
  markup.append("<tr><td>"+url(c["layout_source"],c["label"])+"<p class='muted'>"+E(c["fit_note"])+"</p></td><td><strong>"+dollar(c["price"])+"</strong></td><td>"+E(c["area_m2"])+" m²</td><td>"+E(attrs)+"</td><td>"+E(c["contract_date"])+"; "+E(c["settlement_date"])+"</td></tr>")
 markup.append("</table><p class='muted'>*Beds, bathrooms and parking from independent advertised listing data, NOT NSW PSI dataset.</p>")
 markup.append("<h3>18 Tyler Street: unusually relevant next-door comp</h3><p>It sold for <strong>$950,000</strong> (contract 31 March, settlement 7 July 2026), on 129.3 m², Lot 6/DP1205411. Listing advertises <strong>4 bedrooms, 2 bathrooms, 1 car space</strong>; subject has advertised 3/2/2. Same development and almost the same land area makes this an important comparison, but the additional fourth bedroom and physical condition prevent treating $950k as the same home's value.</p></section>")
 markup.append("<section><h2>AVM comparison (not formal valuation)</h2><table><tr><th>Published model</th><th>Midpoint</th><th>Uncertainty</th></tr>")
 for avm in candidate["estimates"]:
  markup.append("<tr><td>"+url(avm["source"],avm["provider"])+"</td><td>"+dollar(avm.get("mid"))+"</td><td>"+dollar(avm.get("low"))+"–"+dollar(avm.get("high"))+" (published "+E(avm.get("as_of"))+")</td></tr>")
 markup.append("</table><p>Simple average of the two model midpoints: <b>$866,500</b> (not a formal estimate). Guide midpoint: <b>$904,950</b>. The automated models may share overlapping data and can misprice individual homes.</p></section>")
 markup.append("<section><h2>What a cautious buyer should conclude</h2><p>"+E(projection["research_conclusion"])+"</p><p><strong>Negotiation context only:</strong> "+E(projection["negotiation_framework"])+"</p><p class='warn'><strong>Legal and engineering blocker:</strong> Obtain registered title (including estate restrictions/levies), independent structural or geotechnical records, Penrith s10.7 planning certificate, verified vacant possession, insurance quote and a weekday Parramatta commute in both directions. No offer-ready conclusion is possible.</p></section>")
 markup.append("<section><h2>Evidence method and limitations</h2><ul><li>Actual sales: "+url("https://www.nsw.gov.au/housing-and-construction/land-values-nsw/how-to-find-property-sales-information","NSW Valuer General PSI")+", processed and republished by "+url("https://www.nswpropertysalesdata.com/","nswpropertysalesdata.com")+", updated 16 Nov 2026. The official download itself was blocked; records are derived, not directly downloaded from government.</li><li>Public sold advertisements identify bed/bath attributes; these were not present in government sales records.</li><li>Both strata status and legal Torrens title unverified despite DP references.</li><li>Full Police Bank / Cotality PDF not accessed: "+url("https://www.propertyvalue.com.au/policebank","Police Bank report")+". A contact form and marketing/privacy handling are involved. No user contact details submitted.</li><li>Personal non-commercial use; third-party source terms and official data licensing apply. No source raw dataset redistributed.</li></ul></section></body></html>")
 pdf_path=REPORTS/"tyler_independent_valuation_research.html"
 pdf_path.write_text("\n".join(markup),encoding="utf8")
 print("VALUATION_RESEARCH_OUTPUT",pdf_path,output,"completed_sale_comps",len(comp))
 return projection
def report_portfolio():
 dataset=json.loads(DOC.read_text())
 meta=dataset["provenance"]
 blocks=["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><style>"+CSS+"</style><title>NSW VG property-first sold comparables</title></head><body>"]
 blocks.append("<header><small>NSW FIRST HOME HUNTER / VERIFIED-DERIVED COMPLETED SALE PRICES</small><h1>NSW completed-sales comparables</h1><p>Source: <a href='https://www.nswpropertysalesdata.com/'>nswpropertysalesdata.com</a> independently cleans and republishes the NSW Valuer General's <a href='https://www.nsw.gov.au/housing-and-construction/land-values-nsw/how-to-find-property-sales-information'>Property Sales Information</a>. Raw source last modified "+E(meta.get("mirror_http_last_modified","unknown"))+". "+E(meta["total_source_rows"])+" raw records downloaded into a private local archive; indexed "+E(meta.get("subset_rows_distinct"))+" records for selected suburbs, dates 2023 onward. These are <b>completed transactions</b>, not vendor guides or automated model values. Government original download was blocked; this version comes from the independently maintained secondary source.</p><p class='warn'>It does not provide verified bedrooms/bathrooms, true detached title, property condition, flood or AM+PM peak Parramatta commute. Residence/DP designation is not proof of a freestanding home. Comparing lots solely by area is a discovery heuristic, not a valuation. Non-market, part-interest, strata-plan and multi-parcel dealings excluded from the indicated comparable list.</p></header>")
 for q in dataset["subject_comparisons"]:
  subj=q["subject"];records=q.get("recent_similar_parcel_sales") or []
  blocks.append("<section><h2>"+E(subj["address"])+"</h2><div><span class='chip'>Advertised guide: "+dollar(subj["guide_low"])+"–"+dollar(subj["guide_high"])+"</span><span class='chip'>Subject land: "+E(subj["area_m2"])+" m²</span><span class='chip'>Usable 2025–2026 suburb residences: "+E(q["valid_2025_to_2026_nonSP_residence_sales_count"])+"</span><span class='chip'>All-size residential median: "+dollar(q.get("all_nonSP_residence_sale_median_since_2025"))+"</span></div>")
  if subj["address"].startswith("16 Tyler"):
   blocks.append("<p><strong>Critical exact-neighbour comparison:</strong> <a href='tyler_independent_valuation_research.html'>Open the individual buyer report</a> with completed sale prices matched to advertised legal layout details. Next-door 18 Tyler St sold $950,000 (contract March 31, settled July 7 2026), Lot 6/DP1205411, 129.3 m², advertised 4-bed/2-bath/1-car.</p>")
  blocks.append("<table><tr><th>Completed-sale address</th><th>Registered price</th><th>Contract → Settlement</th><th>Recorded land</th><th>Recorded lot reference</th><th>Parcel area factor</th></tr>")
  for t in records[:10]:
   blocks.append("<tr><td>"+E(t["property_address"])+"</td><td><strong>"+dollar(t["price"])+"</strong></td><td>"+E(t["contract_date"])+" → "+E(t["settlement_date"])+"</td><td>"+E(t["area_m2"])+"m²</td><td>"+E(t["legal"])+"</td><td>"+E(t["raw_land_area_ratio"])+"x</td></tr>")
  blocks.append("</table><p class='muted'>Only source data with non-market and part-interest flags false, one parcel and absence of an SP marker included. Lawful bedrooms and bathrooms, actual spatial distance, land hazards, renovations and development approvals require independent confirmation.</p></section>")
 blocks.append("<section><h2>Licensing and verification</h2><p>Private noncommercial buyer research. Original NSW PSI site currently returns an access challenge for automated download. The third-party cleaned archive is linked and labelled; its underlying government data and terms must be respected. No raw sale records are republished here beyond individually selected research examples. The owner has NOT received a full Cotality/Police Bank property PDF.</p></section></body></html>")
 target=REPORTS/"valuer_general_comparables.html"
 target.write_text("\n".join(blocks),encoding="utf8")
 print("VG_OVERVIEW_REPORT",target,"subjects",len(dataset["subject_comparisons"]))
if __name__=="__main__":
 report()
 report_portfolio()

