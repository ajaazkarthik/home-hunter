# Home Hunter

Finds houses and townhouses for sale in Sydney, checks them against one buyer's rules, and shows them on a local website.

**Buyer rules:** house first, then townhouse. At least 3 bedrooms, 1 bathroom, 1 car space. Aim for $800,000, never over $1,000,000. Public transport to Parramatta within 90 minutes for a house, 60 for a townhouse.

## How it works
1. `twice_weekly_search.py` collects new homes on Monday and Thursday.
2. `housing_sources.py` and the `*_evidence.py` files add official checks: address, flood, bushfire, travel, crime, schools.
3. `home_review_agent.py` scores and ranks the homes. `property_quality_auditor.py` checks its work.
4. The website reads the results. It never changes them.

## Folders
| Folder | What it is |
|---|---|
| `preview_site/` | New website, port 8793. Start here |
| `local_buyer_site/` | Current live website, port 8792. Replaced by the new one when the buyer approves it |
| `twice_weekly/` | Search steps, price reading, sales matching |
| `tests/`, `test_*.py` | Tests |
| `review_data/` | Homes table, report and screenshots for reviewers |
| `docs/history/` | Old work logs. Background only, not current rules |

## Run it
```
pip install -r requirements.txt
python3 run_tests.py
python3 preview_site/server.py --port 8793
```
The tests run on a throwaway copy, so they cannot change real data or schedules. The website needs the private `data/` folder, which is not in this repo. Set `HOME_HUNTER_ROOT` if the project is not in `~/Projects/NSW_First_Home_Hunter`.

Reviewing the code? Read `REVIEW_GUIDE.md`. Changing it? Read `AGENTS.md`.
