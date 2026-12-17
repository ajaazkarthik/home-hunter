"""Owner 17 Dec 2026 ("Save it after the search"): save the Daily changes panel's "new inside your limits" count
right after the morning search, instead of waiting for the website's hourly keeper. Never fails the run.
Owner 17 Dec 2026 ("AI also should be able to make sense out of it and it recommend"): then start the AI market read
(local_buyer_site/market_read.py) in the background, so the search never waits for the AI."""
import pathlib, sys, traceback
SITE = pathlib.Path(__file__).resolve().parent.parent / 'local_buyer_site'
sys.path.insert(0, str(SITE))
try:
    import server as A, dailychanges as DC
    rr, st = A.data()
    print('daily changes saved', DC.record(A), 'run', st['current_search_run'], flush=True)
except Exception:
    print('daily changes not saved (the website keeper will retry hourly):', flush=True)
    traceback.print_exc()
try:
    import market_read as MR
    MR.start('after the morning search')
    print('AI market read started in the background (log: local_buyer_site/ai_runs/market/market.log)', flush=True)
except Exception:
    print('AI market read not started (the page keeps the last read):', flush=True)
    traceback.print_exc()
