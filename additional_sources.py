#!/usr/bin/env python3
"""Source registry and due-diligence packet, no forms submitted.

Government NSW parcel observations are genuinely retrieved via read-only official
API. NSW PSI, Planning, SES, school catchment, LRS and lender reports are launch
links; none are property-level claims until a source record is independently read.
"""
import json,pathlib,html
from datetime import datetime
from zoneinfo import ZoneInfo
ROOT=pathlib.Path(__file__).resolve().parent
DATA=ROOT/"data"
REPORT=ROOT/"reports/additional_research_sources.html"
def E(text):return html.escape(str(text),quote=True)
def link(url,title):
 if not str(url).startswith("https://"):return E(title)
 return "<a href='"+E(url)+"' target='_blank' rel='noopener noreferrer'>"+E(title)+"</a>"
def build():
 catalog=json.loads((DATA/"additional_source_catalog_20261117.json").read_text())
 official=json.loads((DATA/"nsw_official_parcels_current.json").read_text())
 cross=json.loads((DATA/"cross_source_assessment_current.json").read_text())
 by={p["address"].casefold():p for p in official["properties"]}
 tracked=[]
 for p in cross["properties"]:
  record=by.get(p["address"].casefold(),{})
  plots=record.get("cadastre_parcels",[])
  tracked.append({"address":p["address"],"status":p["decision"],
      "official_address_check":record.get("verification","NOT_CHECKED"),
      "lot_plan":", ".join(x.get("lotidstring","") or "" for x in plots) or "ADDRESS / TITLE NOT MATCHED",
      "parcel_area_m2":plots[0].get("planlotarea") if len(plots)==1 else None,
      "government_coordinates":{k:record.get(k) for k in ("lat","lon")},
      "title_legal_status":"NOT VERIFIED BY REGISTERED LRS TITLE SEARCH",
      "flood_status":"NOT VERIFIED BY COUNCIL CERTIFICATE",
      "peak_commute":"NOT VERIFIED IN BOTH PEAK DIRECTIONS",
      "corelogic_policebank_full_pdf":"NOT OBTAINED / CONTACT CONSENT NOT PROVIDED"})
 results={"generated":datetime.now(ZoneInfo("Australia/Sydney")).isoformat(timespec="seconds"),
  "government_parcel_checked_on":official["checked_on"],
  "police_bank_full_report_downloaded":False,
  "contact_details_submitted_to_bank":False,
  "sources":catalog["sources"],"property_checks":tracked}
 (DATA/"additional_research_status_current.json").write_text(json.dumps(results,indent=2)+"\n",encoding="utf8")
 return results
def render(data):
 css="body{font:14px/1.5 system-ui,sans-serif;background:#f6f7fa;color:#213044;max-width:1400px;margin:24px auto;padding:0 16px}section{background:white;border:1px solid #e4e8ee;border-radius:12px;padding:16px;margin:18px 0;overflow-x:auto}table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:10px;border-bottom:1px solid #e2e7ef;vertical-align:top;text-align:left}h1{font-size:24px}h2{font-size:18px}a{color:#1f5fba}.warn{background:#fff5e7;padding:10px;border-left:3px solid #be7d24}.muted{font-size:12px;color:#58677e}"
 out=["<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>Additional NSW property due diligence sources</title><style>"+css+"</style></head><body>"]
 out.append("<h1>Additional NSW research sources — verified availability and actual use</h1><p>Generated "+E(data["generated"])+". Seven researched houses and "+str(len(data["sources"]))+" government/bank reference sources. No paid reports, login bypass or third-party marketing consent.</p>")
 out.append("<p class='warn'><strong>Police Bank full Cotality PDF report has NOT been downloaded.</strong> "+link("https://www.propertyvalue.com.au/policebank","Open official PropertyValue / Police Bank report page")+". The public landing page allows property address search, but full report acquisition historically asks for email and mobile phone and may share details for bank marketing. Earlier PropertyValue data are free previews only. Do not submit any owner's details without approval.</p>")
 out.append("<section><h2>New source register</h2><table><tr><th>Source</th><th>Integration status</th><th>Why it helps</th><th>What is still missing</th></tr>")
 for s in sorted(data["sources"],key=lambda x:x["priority"]):
  out.append("<tr><td>"+link(s["url"],s["name"])+"</td><td>"+E(s["status"])+"</td><td>"+E(s["purpose"])+"</td><td>"+E(s["integration"])+"</td></tr>")
 out.append("</table></section>")
 out.append("<section><h2>Actual official NSW parcel responses</h2><p class='muted'>From NSW Spatial Services public ArcGIS address and parcel services, checked "+E(data["government_parcel_checked_on"])+". An official parcel match confirms a cadastre identifier, NOT lawful Torrens freehold status or the absence of easements and estate levies. Empty match must be checked, not treated as a nonexistent house.</p>")
 out.append("<table><tr><th>Advertised property</th><th>NSW address-point match</th><th>Official lot/DP identifier</th><th>Official parcel area</th><th>Research finding</th></tr>")
 for row in data["property_checks"]:
  area=str(round(row["parcel_area_m2"],3))+" m²" if isinstance(row["parcel_area_m2"],(float,int)) else "Not published or not verified"
  out.append("<tr><td>"+E(row["address"])+"</td><td>"+E(row["official_address_check"])+"</td><td><b>"+E(row["lot_plan"])+"</b></td><td>"+E(area)+"</td><td>"+E(row["status"])+"</td></tr>")
 out.append("</table></section>")
 out.append("<section><h2>Actual NSW Valuer General-derived sales - NEW</h2><p>The completed-sale mirror has been downloaded and indexed privately, with contract/settlement prices, plans and parcel areas. "+link("valuer_general_comparables.html","Open all seven researched houses' actual sold-price comparables")+" and "+link("tyler_independent_valuation_research.html","16 Tyler Street independent detailed valuation research")+". NSW Government official bulk access was restricted; the data were obtained from independent open republisher nswpropertysalesdata.com. The government sale file does not contain verified bedroom/bathroom counts, and no PSI records are distributed in bulk. A registered title and local zoning/flood certificate remain necessary.</p></section>")
 out.append("<section><h2>How to evaluate the Police Bank PDF if obtained</h2><p>For each subject house, record: report generation date, Cotality estimated value and low/high range, confidence rating, comparable SOLD addresses/date/price/land size, days listed and sale/rent history. Compare the legal property type and building size, not just suburb median. Keep the original PDF for personal use; never treat the AVM as a bank loan valuation or use it to override council title/flood data.</p><p>Full report collection is manual/consent-gated. Once the owner has legitimately obtained the PDF, it can be reviewed against the property's public sold-sale records and our research sheet.</p></section>")
 out.append("<p class='muted'>Source attribution: NSW Spatial Services public hosted feature layers (CC BY) and original provider sites. NSW PSI personal noncommercial terms are CC BY-NC-ND 4.0; publication of transformed raw sale data or commercial reuse may require permission. Paid providers: no credentials obtained.</p>")
 out.append("</body></html>")
 REPORT.write_text("\n".join(out),encoding="utf8")
 print("ADDITIONAL_SOURCES_REPORT",REPORT,"properties",len(data["property_checks"]),"sources",len(data["sources"]))
def main():render(build())
if __name__=="__main__":main()
