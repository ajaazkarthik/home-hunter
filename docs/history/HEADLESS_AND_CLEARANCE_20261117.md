# Home Hunter: headless Playwright, REA/Domain restrictions, commute/title/flood clearance — 17 Nov 2026

## Request / corrected implementation boundary
Owner asked for Playwright/headless scraping of **all** Domain and realestate.com.au listings after Domain refused individual API access, and wanted property-specific commute, title and flood risk verified. We reviewed live site terms rather than pretending that headless automation fixes API access:
- https://about.realestate.com.au/terms-use/ section "Restrictions on use of our Platforms" expressly prohibits any automated software/process to retrieve/scrape/index site content.
- https://www.domain.com.au/group/conditions-of-use/ section 3.1(b)(ix)-(x) prohibits scraping/indexing and building property-information databases from their product.
**Do not build unattended headless crawlers, bypass technical blocks/CAPTCHA, mask identity or claim complete live inventory.** Domain personal user API approval not available. Legitimate listing inputs remain owner's REA saved-search alert emails, manually researched individual listings and provider-approved licensed exports/API if obtained in writing; the prior Mac weekly runner does not automatically read new Gmail alerts.

## Proven headless Playwright on Mac, allowed sites ONLY
- `official_playwright_probe.mjs` uses existing installed playwright-core (local experiment package), Chrome headless isolated temporary session, and STRICT allowed government hostname list only.
- Checks existing Mac resource-governor health snapshot (must have heavy_job_advisory_ok=true and fresh <=660 sec), stops with MAC_RESOURCE_DEFER otherwise; never opens/closes user or agent Chrome profiles or tabs. No form filling or contact submission.
- **Live smoke:** Service NSW planning-certificate information https://www.service.nsw.gov.au/transaction/apply-online-for-a-planning-certificate returned HTTP 200 and Penrith Council planning-certificate page https://penrithcity.nsw.gov.au/building-development/planning-zoning/planning-certificates returned HTTP 200 on 17 Nov 2026; `data/headless_official_portal_probe.json` stores results. No certification inferred from site page loading.
- Reuse this legal limited headless browser for permitted property/public-sector UI, not REA/Domain crawling.

## Government land parcel verified on all current six house prospects
- Modified `nsw_official_parcels.py` to MERGE queried property records and preserve previous evidence when adding only four new houses. Every new query gets `queried_on`, and old records remain. 11 official address records stored, 10 matched, 1 unmatched.
- NEW verified exact registered-looking *spatial* lot IDs (NOT legal LRS title):
  - 28 Bandicoot Drive Woodcroft: 114//DP270508, 226.336m² official parcel.
  - 7 Torres Crescent Whalan: 977//DP231839.
  - 66 Parma Crescent St Helens Park: 1031//DP787211.
  - 225 Luxford Road Whalan: 64//DP229143.
  - Earlier: 16 Tyler St Jordan Springs 7//DP1205411 129.587m², 109 Samarai Rd Whalan 204//DP246317; previously researched other addresses.
  - 1 Chad Place St Clair remains official exact address NOT MATCHED and is ON HOLD (not proof it is fake).
- Government cadastre point DOES NOT mean Torrens ownership, absence of strata/community levies, easements or clear title. Full NSW Land Registry Services registered-title search/contract/conveyancer needed: https://online.nswlrs.com.au/ .

## Public transport commute pipeline: built, authentication blocker
- TfNSW Official Trip Planner API https://opendata.transport.nsw.gov.au/dataset/trip-planner-apis / https://opendata.transport.nsw.gov.au/developers/api-basics
- API requires free developer account and user-owned API key, passed in environment `TFNSW_API_KEY` (not currently present in hunter runtime). API gateway `https://api.transport.nsw.gov.au/v1/tp/trip`, Authorization header `apikey <key>`.
- `commute_official.py` uses official exact NSW geocoded property coordinates, next weekday 7:30am home→central Parramatta and 5:30pm central Parramatta→home, coordinates as LONGITUDE:LATITUDE:EPSG:4326. Stores planned leg durations if authorized and valid; blocks without key instead of inventing times. Since user's exact Parramatta OFFICE or school pickup destination was not given, **even valid planned trips to Parramatta central are only a reference**. Road traffic peak times require a separate actual route source (Google/Apple Maps or approved traffic API), and school-drop-off walking/transfers should be accounted.
- Current `data/tfnsw_commute_evidence.json`: 11 cases, 0 itineraries, 10 BLOCKED_TFNSW_API_KEY_REQUIRED, 1 no official address coordinate. ZERO peak-commute certifications. Cannot declare any house under 90min from the existing no-traffic OSRM proxy.
- Do not silently register for an account, invent or expose a key. Owner can create TfNSW developer key in official Open Data Hub and connect it to Mac when appropriate; then run `python3 commute_official.py`.

## Legal flood / planning facts
- Penrith Council public https://penrithcity.nsw.gov.au/building-development/planning-zoning/planning-certificates: 10.7(2) basic $71, full 10.7(2)+(5) $178, contract of sale must include a planning certificate. It details zoning, flood/bushfire/contamination/other land controls; 10.7(5) adds other known council/authority information. Fee can change; dated as Nov2026.
- Penrith Council Jordan Springs East https://penrithcity.nsw.gov.au/building-development/development/jordan-springs-east: 818 properties with 2021 engineered-fill/ground-settlement planning notations. NOT every Jordan Springs house affected; exact lot, official s10.7 and geotechnical evidence required.
- https://penrithcity.nsw.gov.au/services/other-services/floodplain-management ongoing Cambridge Park/Jordan Springs overland-flow study; lack of portal overlay is not clearance.
- NSW SES https://flooddata.ses.nsw.gov.au/ has studies but explicitly says primary source of flooding at property is local council. Need council property-specific written flood advice, appropriate insurer quotes, and where relevant independent engineer/building inspections. Do not issue flood-free certification from a generic map.
- Full legal title, easements, covenants and community/strata fees require registered NSW LRS title and plan and legal review (often fees), not spatial DP or advertised "house" category. No fees/spending or user signups performed.

## New fail-closed work product
- `property_clearance.py`: builds `data/prepurchase_clearance_current.json` and `reports/prepurchase_clearance.html` with individual property, advertised guide, official parcel, council/cert fee, flood, school, pending legal title, community/strata fees, planned commute evidence and property costs. Six current under-$950k house-labelled leads plus five other held/researched = 11 cases, **10 spatial matches** but **ZERO actual legal/flood/commute purchase clearances**. The report identifies concrete next evidence required and official URLs.
- Existing `scheduled_refresh.py` now runs `commute_official.py` then `property_clearance.py` after property_feed and BEFORE the main report. Main `reports/latest.html`, `reports/baseline_comparison.html`, and `reports/property_first_shortlist.html` link the offer-readiness report. This does not add a duplicate job or purchase certificates.
- Tests `tests/test_clearance.py` cover no invented commute, strict failures, NSW spatial matching, Penrith 10.7 fee, authorization gate and exact separated school/office limitations. Combined 107 tests passed on 17 Nov 2026. End-to-end scheduled run should be verified before final claim.

## Remaining blockers for truly autonomous buying decisions
1. Fully live house inventory: REA and Domain disallow automated scraping; seek authorized listing/agency feed or user-managed saved search emails; Mac cannot auto-ingest connected Gmail without approved credential/connector.
2. TfNSW Open Data developer API key; exact Parramatta workplace/destination. Planned transit can be computed after connection; real car traffic needs approved maps traffic directions and school-run windows.
3. Seller contract including s10.7 certificate and title/plan/easements; conveyancer review. Often fee or agent cooperation needed.
4. Property-specific flood/overland-flow and geotechnical reports from council/insurer/engineer; cannot be auto-certified by open maps.
5. Marketed 3-bedroom/2-bathroom not proof that two full lawful bathrooms exist; inspections and council approvals needed.

## Final end-to-end QA and provenance (17 Nov 2026)
- Existing `python3 scheduled_refresh.py` manually executed **SUCCESSFULLY** through all steps, including new `commute_official.py` and `property_clearance.py`. Original Monday 07:35 Sydney LaunchAgent remains installed; its scheduled-run count was 0, so scheduled firing has NOT yet been verified by launchctl. Do not represent manual smoke as a completed unattended Monday trigger.
- Mac official headless Playwright smoke returned HTTP 200 on two official government planning/certificate pages, no login, contact data, REA/Domain access or captcha bypass.
- Six currently advertised house-labelled under-$950k leads each mapped to an official open NSW Spatial Services lot/DP. Eleven cases total (including held), ten matched official parcels, one 1 Chad Place unresolved. **No legal registered title, actual property-specific council flood clearance or real AM/PM work commute approved**.
- TfNSW gateway adapter records `NO_API_KEY` and 0 itineraries. Exact work address in Parramatta is still unknown, so even public transport to central Parramatta cannot be considered a real door-to-door route. No paid/free key guessed or invented.
- All three HTML dashboards (`reports/latest.html`, `reports/baseline_comparison.html`, `reports/property_first_shortlist.html`) link the new `reports/prepurchase_clearance.html`; verified after a follow-up link repair, new reports regenerated.
- `python3 -m unittest discover -s tests -q` **107/107 tests passed**, including 12 new clearance tests and government Playwright smoke check.
