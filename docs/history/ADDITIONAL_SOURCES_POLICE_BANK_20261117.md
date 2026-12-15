# Additional property research sources and Police Bank CoreLogic report — 17 November 2026

Current objective: find truly detached, legal 3-bedroom/2-bathroom houses advertised ≤AUD $950,000, independently verify both peak-hour Parramatta commute directions ≤90 minutes, and then check schools, legal title, easements, strata/community levies, rates/insurance, flood and bushfire. Apartment hard cap $800k remains.

## Police Bank special PropertyValue report — EXACT OFFICIAL LINK
https://www.propertyvalue.com.au/policebank
Verified current public landing page says "Police Bank is here to help you" with property-address input. **The owner has NOT received this full free CoreLogic/Cotality PDF through the model**; all earlier PropertyValue estimates were **public preview amounts/ranges**, NOT the complete PDF. OzBargain 11 June 2023 records procedure address -> Get Free Report -> email + phone -> download PDF, with details disclosed to Police Bank for product marketing. That 2023 flow may have changed even though the landing page remains accessible. Mac direct request to website gave HTTP 403, so do not fake a report, bypass protection, submit invented phone/email, or consent on behalf of owner. Local Mac Downloads and project were searched and no Police Bank/CoreLogic property-report PDFs matched. Download only with explicit owner agreement to contact-data handling or owner-provided actual PDF.

Other bank Cotality reports available on official portals include ANZ, CommBank, NAB, Beyond Bank and loans.com.au; all may have terms, consent or registration. They are *alternatives*, not necessarily independent valuation models if all powered by the same Cotality estimate. Don't count multiple CoreLogic reports as statistically independent value opinions.

## NEW: genuinely used NSW Government authoritative parcel API
The public NSW Spatial Services ArcGIS layers https://portal.spatial.nsw.gov.au/server/rest/services/ are live on the Mac. Two read-only open endpoints:
- NSW_Geocoded_Addressing_Theme_multiCRS/FeatureServer/1/query (official address point)
- NSW_Land_Parcel_Property_Theme_multiCRS/FeatureServer/8/query (parcel polygon by point)
Use nsw_official_parcels.py to independently match exact NSW addresses and spatial polygons, limit 15 per run and throttle; source attribution © NSW Government Spatial Services CC BY.

Live on 17 Nov 2026: 7 addresses queried, **six exact official geocoded address and parcel matches**:
- 16 Tyler Street Jordan Springs: 7//DP1205411, 129.587 m² official parcel area
- 3 Monroe Street Blacktown: 251//DP878619, area absent from returned attribute
- 6 Brallos Street Bardia: 2046//DP1200782, 217.839 m²
- 73 Greygums Road Cranebrook: 32//DP261705, area unknown
- 109 Samarai Road Whalan: 204//DP246317, area unknown
- 58 Karuah Street Doonside: 7//DP1036775, area unknown
- **1 Chad Place, St Clair: official exact address-point lookup MISSING/AMBIGUOUS**; do NOT fabricate lot/plan or infer the property is fake. It may be known by a unit/subdivision or amended address. HOLD until a written legal street/title reference and registered LRS title are obtained.

Parcel number / DP is **not proof of freehold title, no easements, no community association or no strata**. Full title, easements and instruments require NSW LRS title/contract search. No registered title document retrieved.

Data: data/nsw_official_parcels_current.json, data/additional_source_catalog_20261117.json, data/additional_research_status_current.json. Reports: reports/additional_research_sources.html, reports/cross_source_assessment.html, reports/property_first_shortlist.html, reports/latest.html and reports/baseline_comparison.html. `nsw_official_parcels.py` records missing/no-match/errors, not guesses. `additional_sources.py` creates 14-source directory and seven-house official parcel/consent report.

## Other high-value sources (some LOOKUP ONLY, not yet queried per property)
Priority 1: NSW Valuer General sales and land-value portal https://valuation.property.nsw.gov.au/embed/propertySalesInformation ; official sales after 2001, PSI bulk LGA weekly DAT files; licence CC BY-NC-ND 4.0 personal use, commercial or distribution restrictions. Direct Mac query 403, DO NOT circumvent bot challenge. No NSW PSI sale file downloaded in this turn.
Priority 1: NSW Planning Portal Spatial Viewer https://www.planningportal.nsw.gov.au/spatialviewer/ ; zoning, EPI controls, overlays, property planning report. No legal s10.7 title/flood certificate or property report downloaded yet.
Priority 1: NSW LRS https://online.nswlrs.com.au/ ; free identifiers and generally paid legal title/easement instruments. No purchased title.
Priority 1: NSW SES https://flooddata.ses.nsw.gov.au/ and NSW RFS bushfire prone https://www.rfs.nsw.gov.au/plan-and-prepare/building-on-bush-fire-prone-land/bush-fire-prone-land ; public studies, NOT council property-specific flood certificate or legal bushfire planning determination.
Priority 1: NSW School Finder https://schoolfinder.education.nsw.gov.au/school-finder ; exact address catchments still NOT established.
Priority 1: TfNSW trip planner https://transportnsw.info/trip ; still ZERO actual AM+PM door-to-door peak <=90 minute property certifications.
Priority 2: SIX Maps https://maps.six.nsw.gov.au/ for title-plan visualization; not a land registry title search.
Priority 2: Official ANZ / CBA / NAB bank property report links for owner-controlled PDF, not already generated nor a fresh independent model from Cotality.

## Integration and QA
- nsw_official_parcels.py: read-only public NSW Government ArcGIS address and land parcel observations, 6/7 match, no registered title claim.
- source_assessment.py: includes government parcel data and flags 1 Chad as HOLD if exact government address missing.
- property_feed.py: parcels and mismatch feed into property-first property references; provisional house-labelled ≤$950k group fell from 7 to **6** when Chad was held. These 6 are *not purchase ready*; legal title, actual current listed availability, commute, risk, full costs unknown.
- additional_sources.py: 14 source links with integration status and per-property verified government parcel evidence. No personal details submitted to Police Bank.
- scheduled_refresh.py will run official parcel checking, recompute source assessment, generate additional source report, re-rank property feed, and render main reports in existing Monday 7:35am job; it cannot automatically download paid / blocked bank or Valuer General records.
- Comprehensive tests including official parcel, bank privacy and portfolio screening: 83/83 passing (pre-final scheduled smoke test).
- Avoid presenting the source directory as 14 fully used APIs: only government NSW parcel service was newly queried, the others are verified links/lookup/consent-gated.
