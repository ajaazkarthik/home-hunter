# NSW Valuer General completed sales integration and Cotality report boundary — 17 November 2026

## User mandate
"Go for next high value improvements in integrating actual NSW Valuer General completed sales, then get a full [valuation/volatility] report for the strongest candidate."

Do not pretend that free automated valuation previews are full Cotality/Police Bank reports. The strongest existing preliminary house lead remains 16 Tyler Street, Jordan Springs: advertised 3 beds/2 baths, guide $879,950-$929,950, 129.587m² official parcel Lot 7 / DP1205411. Title, legal estate fees, occupancy, flood/settlement, school and 90-min BOTH peak Parramatta commutes not verified.

## Sales source: ACTUAL TRANSACTIONS INTEGRATED ON MAC
Official NSW Valuer General (Valuation NSW) Property Sales Information (PSI) is sourced from notices of sale lodged at NSW Land Registry Services. Primary official bulk site currently HTTP403 Cloudflare challenge; DO NOT bypass. An independent openly documented cleaned public mirror of the same government-derived records was downloaded legally for personal noncommercial research:
- https://www.nswpropertysalesdata.com/data/archive.zip
- Public method/cleaner: https://github.com/jameselks/nsw-property-sales-data-cleaner
- Official description: https://www.nsw.gov.au/housing-and-construction/land-values-nsw/how-to-find-property-sales-information
- Archive was last modified Sun 15 Nov 2026 18:03:57 GMT / described updated 16 Nov 2026, compressed 75,755,603 bytes (CSV ~398MB), 1,542,429 raw rows, 33 columns, private Mac cache `data/valuer_general/psi_6yr_thirdparty_20261116.zip`.
- `valuer_sales.py` parses records, retains 20 monitored suburb scopes and settlement >=2023-01-01, dedupes with property+dealing+legal description; SQLite `data/valuer_general/subject_suburbs_sales.sqlite` holds ~17,968 rows. Filters for comps exclude flagged non-market, part-interest, multi-parcel, explicit SP strata and non-residential, with ordinary-sale caution. **The PSI file has no bedroom/bathroom fields**, and deposited-plan lots may still be semi-detached/community title; layouts verified separately from public sold ads.
- `valuer_sales.py --refresh` makes a HEAD request and downloads atomic newer mirror archive only if modified, retaining checks and provenance. Original government download remains inaccessible; do not misrepresent it as direct download. Weekly existing Mac `scheduled_refresh.py` calls this before `valuer_sales_report.py` and `source_assessment.py`; no new daemon or paid API.
- Reports: `reports/valuer_general_comparables.html` (7 houses, 2025–2026 completed-sale matches) and `reports/tyler_independent_valuation_research.html` (16 Tyler detailed). Source JSON `data/valuer_general_sales_20261117.json`, `data/tyler_independent_valuation_research_20261117.json`. Report linked from main `reports/latest.html`, `reports/baseline_comparison.html`, property-first queue and source catalogue.
- 95 regression tests passed including 12 new VG sale/provenance checks, before final end-to-end scheduled verification.

## Four materially relevant actual Jordan Springs sales (PSI-derived)
**18 Tyler St** (NEXT DOOR) Lot 6/DP1205411, 129.3m², **$950,000**, CONTRACT 2026-03-31, SETTLED 2026-07-07. Public 2026 sold ad: 4 bed, 2 bath, 1 parking. Its last other recorded sale was $740,000, SETTLED Aug 2023, NOT a forward forecast. 16 Tyler subject is Lot 7/DP1205411, 129.587m², advertised **3 bed, 2 bath, 2 parking**. Same parcel-size and development, but extra fourth bedroom means direct valuation cannot be inferred from $950k neighbour.
**25 Carcoola Way** Lot 3/DP1227521, 174.4m², **$900,000**, contract 2025-02-18, settled 2025-04-01, advertised 3 bed/2 bath/1 car.
**37 Carcoola Way** Lot 9/DP1227521, 174.4m², **$900,000**, contract 2025-07-05, settled 2025-08-18, advertised 3/2/2.
**49 Navy Road** Lot 1312/DP1215097, 300m², **$945,000**, contract 2026-09-09, settled 2026-10-21, advertised 3/2/1. Much larger land than 16 Tyler.
Sale prices are registered completed transactions, not advertised guides. Property layouts from independent sold ads, not in PSI; some portal SOLD dates correspond contract/auction date instead of settlement. User should see both dates.

**16 Tyler current assessment**: $879,950-$929,950 guide midpoint $904,950; PropTrack midpoint $883k, Domain $850k, neither formal valuation. The asking upper end is not automatically a bargain against 4BR adjacent $950k. An exploratory $875–900k negotiation band could be researched only after legal contract, geotech, conditions, inspections and financing; NOT a guaranteed market value / recommendation. 2025–2026 Jordan Springs broad non-SP residential median in imported scope about $1.087m from 329 filtered sales, NOT 3bed specific. A small-lot comparison is more relevant.

## Full Cotality / Police Bank report, NOT obtained
https://www.propertyvalue.com.au/policebank official bank partner property report landing page. Public form historically asks personal email and mobile, share data for bank marketing; user asked to get full valuation report but has NOT explicitly authorised sharing personal contact/marketing consent. Do NOT submit actual or invented contact details or pay $25 for Cotality Property Confidence Report without approval. Our PDF is a **separately authored independent 3-page research document** and must not be labelled Cotality/Police Bank full report.

Other free lender partners ANZ, Beyond Bank, Credit Union SA and loans.com.au also require contact details; full Cotality Property Confidence Report available for $25 (no purchase authorised). Multiple Cotality reports are not independent opinions.

## Open blockers
- Confirm exact new 16 Tyler listing status and possession, council s10.7, Jordan Springs East geotechnical relevance, insurance, legal title/estate levies and lawful 3/2.
- Verify 90-minute school-run peak car or bus/train BOTH directions to Parramatta, not no-traffic OSRM.
- Formal valuation via bank / Cotality PDF if owner provides explicit consent to banking contact details or obtains PDF themselves. If user agrees, investigate official partner flow with no privacy-bypassing.
- Source PSI can contain anomalous, bundled, part-interest and settlement-lag entries. Comparables still require actual distance, building quality and renovations verification.

## Technical root-case prevention
Do not go back to statewide suburb medians instead of completed comparable sales. Strict non-SP ordinary sale rows, per-lot legal references and actual contract vs settlement must be preserved. Avoid treating price-per-land-square-metre as total home value or projecting volatility from two historic sale observations.

## Final verification 17 Nov 2026
- Full end-to-end `python3 scheduled_refresh.py` completed successfully with 11 stages including 42 suburb road screens, 144 official crime records, 168 NSW school records, 7 official parcel checks, state-of-mirror HEAD freshness check, completed-sale comparable generation for 7 houses, cross-source, property-first and all HTML reports. `MIRROR_HEAD_UNCHANGED_OR_UNINITIALISED Sun 15 Nov 2026 18:03:57 GMT` confirmed cached downloaded record not silently stale.
- `python3 -m unittest discover -s tests -q`: **95 of 95 tests passed**. Existing `com.priya.nsw-first-home-hunter` macOS LaunchAgent remains installed, Monday 07:35 Sydney local; launchctl shows runs=0 because the scheduled job has not itself fired yet (manual run succeeded). No extra daemon created.
- Independent buyer research PDF prepared in ChatGPT work environment: `16_Tyler_Street_Independent_Property_Research_2026-11-17.pdf` (3 pages, visually checked). Mac local HTML is `reports/tyler_independent_valuation_research.html`; do not pretend the sandbox PDF is automatically in Mac folder.
- Searched the user's authorised connected Gmail for Cotality/CoreLogic/PropertyValue/Police Bank property reports over the previous 365 days; **no matching emails returned**. Full Police Bank PDF remains unacquired. Do not enter bank marketing consent or purchase a paid report without explicit owner action.

## 17 Nov 2026 — Police Bank attempted download using synthetic TEST contact (NOT obtained)
- Owner instructed to try random details to access free Police Bank Cotality property report for 16 Tyler Street, Jordan Springs. No actual user email, phone, third-party real details, payment, or mandatory marketing consent supplied. Planned synthetic name "Example Research", email "research@example.invalid" (reserved invalid), phone "0000000000" (non-routable).
- Read official landing page https://www.propertyvalue.com.au/policebank . Public source says enter address; third-party 2023 instructions indicate name/mobile/email and sharing with bank.
- Web browser automation attempt run 64fc5fbd-b5c7-4516-8b8f-c1a8a43cc6a6 used Australian location; failed after 142 interaction steps and ~1200 seconds, repeatedly returning to Advanced Search / street type/address entry and never resolving 16 Tyler property. Status **FAILED (timed out)**, no PDF link, downloaded PDF or complete Cotality document obtained. Did NOT reach contact entry or submit any contact/marketing consent. Do not repeat this same browser failure without a distinct access workaround or evidence of site change.
- Mac CDP endpoint 127.0.0.1:9312 unavailable on current check. Do not bypass Mac resource governor or disturb other agent Chrome tabs.
- Independent 3-page buyer research PDF in prior conversation exists separately, NOT branded Cotality/Police Bank document. Full Cotality report remains BLOCKED (dynamic address form unresolved).
