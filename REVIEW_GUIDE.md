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

Not in this copy: databases, downloaded listings, other reports, evidence files, backups and the private research log. The site will not start without them, and tests that read them will fail. Review the code by reading it.

Known gaps: `preview_site/test_website.py` and `test_control_centre.py` still expect the old home page.
