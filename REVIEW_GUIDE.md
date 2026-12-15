# Review guide

Home Hunter ranks houses and townhouses for sale in Sydney and shows them on a local website.

| Folder | What it is |
|---|---|
| `preview_site/` | The new website design, port 8793. Start here. |
| `local_buyer_site/` | The current live website, port 8792. Not changed by the preview. |
| `twice_weekly/` | Scheduled search, price parsing, sales matching and enrichment |
| top level `*.py` | Evidence collection, ranking (`home_review_agent.py`) and reports |
| `tests/` | Tests for the top-level code |
| `review_data/` | Homes table, written report and page screenshots. Use this to review the data and the look |

Good places to look in `preview_site/`:
- `fair_value.py`: estimates value from registered sales, with a past-sales test and a confidence level
- `outlook.py` and `macro.json`: loan, income needed and price outlook. Figures are dated and sourced
- `evidence.py`: saved auction results and contract findings, each with its source. The saved records are private and not in this repo
- `seller.py`: seller-pressure signs (failed auctions, time, cuts, wording, purchase price). Private buyer notes are kept out of this repo
- `negotiate.py` and `negotiation.json`: first offer, target and walk-away price
- `plan_age.py` and `sold.py`: predicted building age and sold history
- `server.py`, `glance.py`, `homes_map.py`: pages, cards and map
- `hazard.py` and `flood_coverage.json`: flood and bushfire warnings, and which council plans the official flood map covers

Not in this copy: databases, downloaded listings, other reports, evidence files, backups and the private research log. The site will not start without them.

Run `python3 run_tests.py` to run every test that works without them. It names the test files it leaves out.

## Review of 15 December 2026: what changed
- Offers: none for homes under offer, going to auction or with a guide above $1m. Confidence is on the card. No walk-away price without a usable estimate. Tests now check exact figures.
- All ten listed bugs are fixed. `tests/test_review_fixes.py`, `test_hazard.py` and `test_negotiate.py` cover them.
- Flood: the official map has no data for most of these councils, so "no hit" there now reads "not checked".
- Package list, one test command, no fixed home folder paths, one-page README and AGENTS.

## Still open
- The shared money and database helpers are still repeated across the older collection scripts.
- The budget is still written in several files (`domain_api.py`, `discover_suburbs.py` and others).
- Two copies of the website stay until the buyer approves the new one.
- The browser collection scripts still use a Playwright install from another project.
- Seven older test files fail on today's data because they expect November's homes or files that have moved.
