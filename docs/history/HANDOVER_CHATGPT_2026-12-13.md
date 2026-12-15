# Owner update · 14 December 2026 · all qualifying suburbs

Read MASTER_PROPERTY_RESEARCH.md and the current policy first. Prefer AUD 800,000 or less for houses and townhouses. AUD 1,000,000 inclusive is the absolute purchase limit for either type. The preferred price is a preference, never a search cutoff. These amounts supersede all earlier $900k objectives and lower category limits. Accept a genuine drop from a higher prior guide into budget. Never recommend paying more than $1m. Keep guides straddling the cap as negotiation leads. No current numeric REA guide means exclusion even when an older guide is known. Priced auctions remain visible with their sale method. An opening bid or guide cannot establish the reserve. Under offer is for separate follow-up only. No changes to saved properties or agent contact.

Use the same rules across suburbs. Minimum 3/1/1, second bathroom preferred. Transport to central Parramatta must fit 90 minutes each way for houses and 60 for townhouses. No new dedicated build-year research. Missing age or prior price history alone does not disqualify. Separate demolition, fire damage, land, off-plan and construction language from move-in candidates. VERIFY is for otherwise promising homes with incomplete descriptions. Preserve safety, title, strata, condition and legal checks. No ranking grants purchase clearance.

# Handover: ChatGPT chat "Find Property Build Year" (13 Dec 2026)

Written by Claude from a full read of the chat on 13 Dec 2026, 6 PM Sydney. Continue in a fresh chat from here.

## First read these on the Mac
- ~/Projects/AGENTS.md and ~/Projects/NSW_First_Home_Hunter/AGENTS.md
- ~/Projects/NSW_First_Home_Hunter/MASTER_PROPERTY_RESEARCH.md (13 Dec sections)
- ~/Projects/NSW_First_Home_Hunter/PROPERTY_ARCHITECTURE_FINAL.md
- Obsidian vault /Users/priya/workspace/obsidian-vault: Playbooks/AI secondary memory - read before resume and save after.md and every Engineering/NSW First Home Hunter note

## Owner rules (do not change without asking Karthik)
- House and townhouse, guide up to $1M, within 90 min of Parramatta, at least 3 bed / 1 bath / 1 car.
- Drop any listing with no price. No street address = new construction / house-and-land: exclude from research, label "New construction".
- REA only in his signed-in Brave. No Playwright, headless crawl or Chrome. Don't bulk-read single REA listing pages.
- Extend the existing framework (hunter.py review, rea_master_screening.py -> rea_master_report.py, due diligence modules). Never build a parallel or weaker version.
- Ignore sold and under-offer homes for new research (keep sold history for comparison).
- Build-year research is PAUSED by owner ("no need to spend for the built year").
- Proplo collection paused by owner.
- Supplementary sites (Knest, PropRadar, Property Rove, StMate, Archistar): no bulk or systematic collection without written permission or an authorised API. Use their published original government sources instead.
- DropBee: owner-directed. Manual/suburb-page reads and storage of first-listed vs current asking prices for the active inventory are allowed when the owner asks. Do not treat DropBee as blocked behind written permission.
- Mark every missing fact and say where it was looked for. Store every outcome (found or not) in SQLite.

## Architecture now
1. Collect new listings from REA (Mon + Thu 5:20 AM LaunchAgent com.priya.nsw-home-search-twice-weekly; saved list Mon 7:35).
2. Gate STRICT_ADDRESS_V1 (property_incremental.py, used by framework_bridge.py): keep raw history; drop no price / no street address / lower guide > $1M / crime above limit.
3. Existing home: record price change (campaign events). New home: run checks, cache-first.
4. Central DB: data/search_twice_weekly/listing_history.sqlite (monitor_* tables), backed up.
5. Build desktop report (reports/housing_review_current.html) and phone report (reports/phone_report_current.html) from the same saved review. Canonical review 5b5a260d (775 homes; 694 active, rest under offer).

## What was built in this chat
- Build year: building_age.py + data/building_age_cache.sqlite (one-off backfill, then paused). Strata age proxy = NSW Strata Hub registration date (not build year).
- Schools: school_metrics.py, one standard NSW_NAPLAN_RN_V1 (NSW = 100) for every school.
- Size: monitor_property_size (size for 667/775). Unknown sizes recorded as not found.
- Outgoings: monitor_listing_fee_observations (agent figures), monitor_official_fee_validation, monitor_property_fee_summary. Government land-value council rates for Blacktown, Liverpool, Parramatta; Sydney Water estimate for all. House = council + water; strata = + levy.
- REA description archive: 56-home batch done (16:07). Wider: 204 full, some partial, 442 active homes still without archived description. A 456-home REA batch was started by mistake and stopped at 14 (owner did not want another REA batch).
- Asking-price history: 2,125 dated observations for the active homes; 252 have an exact registered past sale, 442 none.
- Description-derived clues stored: privacy, street, orientation, title/strata wording, slope (agent-reported). 43 unsupported area observations quarantined. 17,350 field-coverage records.
- Government site-context layer (from Knest's published sources): elevation, 5 m terrain gradient, zoning, height limit, minimum lot size, FSR, heritage for 628/694 (90.5%).
- Extra government checks: EPA contaminated-land register (2,012 sites), electricity transmission lines, Planning Portal overlays (acid sulfate, salinity, biodiversity, riparian, land acquisition, airport noise), DA archive. 6,246 field outcomes.
- Rental bond data (Sep-Nov 2026, 71,279 records; benchmark for 508 active homes) and ABS SEIFA 2021 (533 matched).
- Own valuation (Proplo alternative) from 1.54 M Valuer-General sales: backtest on 500 sales, median error 9.82%, bias +4.8% (overestimates), 50% within 10%. Covers 353/694; excludes strata; no bedroom/condition adjustment yet. Example 5 Stephen St Blacktown: ours $1,068,750 vs Proplo $1,195,000 vs asking $900,000.
- MCP tools (14) on the Mac gateway / tunnel: nsw_property_site_context, nsw_property_dossier, nsw_property_inventory, nsw_property_price_history, nsw_property_ownership_costs, nsw_property_area_title, nsw_property_neighbourhood, nsw_property_listing_evidence, nsw_property_research_coverage, nsw_property_valuation, nsw_rental_benchmark, nsw_suburb_growth, nsw_suburb_demographics, nsw_property_comparables. Remote catalogue discovery not verified.

## Where the chat stopped (last request)
Investigate original sources for: bus stops and frequency, main-road class, traffic volume, crashes, bushfire history, sunlight, watercourses, sewer/drainage, backyard orientation.
- Done: TfNSW GTFS bus frequency for Mon 14 Dec saved (616/694 have a served stop within 500 m).
- Found usable: road classification dictionary (Transport Theme API), crash datasets, watercourses, fire history.
- Not working yet: traffic-count and crash download routes returned HTTP 403.
- Not started / estimate only: sunlight, overlooking, backyard orientation, sewer/drainage.
- Integration of these into DB/reports/MCP was not confirmed when the chat hit its limit.

## Open items
- First live run of the new flow: Mon 14 Dec 5:20 AM. Check logs and that Brave capture worked.
- test_price_history fails (43 Cribbin case).
- "New construction" label for no-street-address homes not built yet.
- Framework negotiation target is a flat $800k for every home; owner wants per-home achievable price (guide, cuts, same-type suburb sales p25/median, seller pressure). Claude's prototype: ~/workspace/home_rank/rank3.py.
- Owner policy steps 11-14 (saved policy vs search) to fix later, on his word.
- Proposed MCP tools not built: inspection planner, comparison, negotiation calculator, mortgage calculator, quota monitor, Mac monitor, data refresh, video status, research archive search.

## Claude-side notes
- Claude reads this ChatGPT app read-only with ~/.agents/claude-duet/skills/chatgpt-app (never clicks inside the app).
- Claude's online phone page (artifact 4Zcevus61sDCRhgjJN1A5Z) is older than review 5b5a260d.
