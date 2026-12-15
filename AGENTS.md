# Rules for anyone changing this project

**Safety**
- This repo is public. Never commit contracts, saved notes, databases, sign-ins or copied advert text.
- Never spend money, turn on a paid service, contact an agent or submit the buyer's details without a clear yes.
- Do not bulk-read property listing pages. If a site shows a CAPTCHA, sign-in or refusal, stop and report it.
- Do not change the live site, search rules, ranking or schedules unless the buyer asks.

**Facts**
- Unknown is never shown as clear. A map that does not cover an area gives "not checked", not "no hit".
- Never suggest paying more than $1,000,000. No offer for homes under offer, going to auction or with a guide above the limit.
- No walk-away price without a usable value estimate. Show the confidence beside every offer.
- Read warnings from labelled fields, not by searching text for a word.
- Every fact keeps its source and date. Keep conflicting facts side by side. A failed check never replaces a good one.
- Suburb travel time does not prove a home's travel time. Plan registration dates do not prove a build year.

**Code**
- Build on the existing files. Do not start a second version of something that exists.
- Add a test for each fix and run `python3 run_tests.py`. With the private data: `python3 run_tests.py --data ~/Projects/NSW_First_Home_Hunter`.
- Use `script_json` in `listing_facts.py` for any data placed inside a page script.

Older instructions and work logs are in `docs/history/`. If they disagree with this page, this page wins.

## Two rankings
`home_review_agent.py` is a points program with no AI in it. The separate AI recommended order lives in `preview_site/ai_picks.json`; see `preview_site/AI_RANKING.md`. Keep both. Neither may change the other.
