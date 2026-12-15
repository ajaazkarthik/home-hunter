# NSW First Home Hunter — Jordan Springs omission root cause and Sydney-wide fix (15 Nov 2026)

## Incident
The first home-buying shortlist did not include Jordan Springs despite source-backed 3-bed/2-bath advertised detached-house leads under AUD $950,000. The user correctly identified this as missing geographic coverage. The discovery process was structurally incomplete, not a finding that Jordan Springs failed price or commute criteria.

## Root causes confirmed in code
1. **Closed manual search list**: `config.json["suburbs"]` had 24 hand-selected suburbs then grew only through later requests; no complete Sydney locality/price discovery. Jordan Springs absent.
2. **Wrong geographic market source scope**: `hunter.py market()` read only agent.casa Liverpool LGA house medians (~29 values), not Greater Sydney. A report labelled house-price declines could not infer other regions.
3. **Incorrect median gate**: a suburb's median house value is not an upper limit on individual legal 3-bed/2-bath detached properties. Jordan Springs median ~$1.13m across 169 sales, yet individual marketed houses show guides below $950k. Filtering only affordable *median* suburbs would still miss it.
4. **No upstream commute search**: `listing_verification` accepted a numeric commute field with no source, rush-hour direction or departure date; commute was investigated after already selecting a suburb.
5. **School discovery also had a manual fixed NAMES set**; newly discovered suburbs lacked automatic school inventory coverage.
6. **Postcode-centroid route error exposed in QA**: many 2770 suburbs shared identical centroid; St Clair had NSW name collision at postcode 2330 and 2759. Fixed with Lat_precise/Long_precise and Parramatta-nearest duplicate selection.
7. **Market provider disagreement**: broad 2026 median table includes materially inconsistent prices or low-sample anomalies (Bringelly $744k vs REA $3.6m, Menangle Park $838k vs REA $1.25m, Macquarie Park $745k vs REA $972.5k, Lansdowne $7700 for one sale). Never classify those as verified affordable.

## Implemented and verified
- New `discover_suburbs.py` uses official NSW gazetted localities (4,516 unique), community Australian postcode precise coordinates (~3,068 NSW usable geocodes), full published Sydney house-price table (696 suburbs, 5 Nov 2025–5 Nov 2026), plus separate existing property lead suburbs. It reads source dates from publication instead of inventing.
- 1,302 official/geocoded/price universe entries, 34 published house medians <=$950k (24 with >=10 sales; 7 quality anomalies), plus 8 known property-lead suburbs even with higher medians, 42 current focused suburb candidates. Geographic coverage remains limited to supplied publication and 115km location-search radius; NOT all NSW or every current listing.
- Compare market values via `data/median_crosschecks.json` with `house_median_quality` gates. House price medians NEVER establish 3-bed/2-bath supply or active listings.
- Public OpenStreetMap OSRM no-traffic driving matrix to Parramatta centre independently routed 42 candidate suburbs in both directions; a 1.6x+15min **assumed screening proxy** flags likely/borderline. Not live traffic, not property-address door-to-door, and no verified rail/public transport times. The system explicitly reports **ZERO suburbs confirmed within 90min peak**; do not claim otherwise or exclude rail-accessible suburbs based only on car proxies.
- `hunter.py listing_verification` requires documented dated PEAK door-to-door commute both directions <=90 minutes, titled `commute_evidence_type=LIVE_OR_PUBLISHED_PEAK_DOOR_TO_DOOR` and `commute_source`; invalid source/AM or PM over 90 fails closed.
- Dynamic NSW DoE schools master selection from discovered config suburb list instead of hardcoded names: 168 school records currently.
- `config.json` expanded by 30 newly discovered affordable-median suburb names; existing Jordan Springs and similar observed leads retained, even with higher median.
- `reports/sydney_wide_discovery.html` has candidate suburb, source-dated house median, sales sample, cross-provider concern, both OSRM drive times, explicit proxy and guide/commute uncertainties.
- `reports/baseline_comparison.html` and `reports/latest.html` link wide discovery; their existing budget/type/school/flood/strata/tenure gates preserved.
- 37 watchlist leads, includes 66 Parma Crescent St Helens Park, 7 Torres Crescent Whalan, 225 Luxford Road Whalan. Legal accommodation/studio and second bathroom compliance NOT certified.
- Existing macOS LaunchAgent `com.priya.nsw-first-home-hunter` extended in `scheduled_refresh.py` to refresh discovery then crime, schools, existing Liverpool reference and both reports; not a new competing scheduled job. Weekly OSRM demo usage throttled, no Domain scraping or paid API.
- Verification on 15 Nov: 32 unit tests passed before final discovery-specific expansion. Later discovery unit tests added and passing (42), scheduled job passed all stages when run with cached no-traffic routes. Ensure final real-route weekly test and record actual count before claiming.
- Primary sources:
  - https://property.carto.au/sydney/house-prices/by-suburb/list
  - https://publicdata.au/d/au-localities-nsw/v/2026-08-17/data.csv
  - https://github.com/matthewproctor/australianpostcodes
  - https://routing.openstreetmap.de/
  - https://www.realestate.com.au/nsw/jordan-springs-2747/
  - https://transportnsw.info/trip (manual peak and public transport confirmation)

## Remaining gaps
1. Domain listing API access requires commercial/individual access approval, case sent to api@domain.com.au; no licensed current exhaustive 3-bed/2-bath house listing feed.
2. Transport for NSW/Google actual weekday AM/PM rush-hour travel from **each shortlisted property** by car and/or train/bus has NOT been verified. No actual 90min certification.
3. Exact building/title/strata/community levies, council/water rates, council flood and bushfire, school catchment and quality, local parks walking path, independent sale comps all require individual address checks.
4. 2021 public housing rentals are historical tenure; NOT crime or safety evidence. Suburb safety should be independently evaluated using recorded crime per-capita/time trends, and street risks.

## Prevention
Each future research cycle must run `discover_suburbs.py` first, expand coverage automatically, keep >$950k median suburbs with verified cheaper listings, separate traffic proxy from proof, verify contradictory median values, preserve audit logs and evidence, never present 34 or 42 as confirmed qualifying listings/commutes. Do not repeat a manual-only suburb shortlist or assume pricing from Liverpool-only data.
