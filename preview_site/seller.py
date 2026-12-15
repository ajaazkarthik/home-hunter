"""Seller pressure: dated, public signs that an owner may accept less. Display and offer range only, no ranking points.
The point sizes are judgement. They are not fitted, because too few sales have both an asking and a sold price."""
import collections,datetime as dt,json,re,sqlite3,threading
from contextlib import closing
from html import escape as E
from pathlib import Path
import sold as S
HERE=Path(__file__).parent;LOCK=threading.Lock();CACHE={}
MON={m:i+1 for i,m in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split())}
WORDS=(r'must (?:be )?sell',r'must be sold',r'urgent sale',r'(?:owner|vendor|seller)s? (?:is |are )?(?:very |highly )?motivated',r'motivated (?:owner|vendor|seller)s?',r'priced to sell',r'quick sale',r'keen to sell',r'price (?:reduced|reduction|drop)',r'reduced price',r'vendor committed',r'(?:vendor|owner)s? (?:has |have )?(?:already )?(?:bought|purchased)',r'mortgagee',r'deceased estate')
EMPTY=r'(?:now|currently) vacant|vacant and (?:ready|freshly)'
def auction_day(text,seen):
 """Date named by an advert's auction line, read on the day `seen`."""
 if 'Auction' not in text:return None
 if 'today' in text:return seen
 if 'tomorrow' in text:return seen+dt.timedelta(1)
 m=re.search(r'(\d{1,2}) ([A-Z][a-z]{2})',text)
 if not m or m[2] not in MON:return None
 y=seen.year+(1 if MON[m[2]]<seen.month-6 else 0)
 try:return dt.date(y,MON[m[2]],int(m[1]))
 except ValueError:return None
def named_day(obs):
 """Latest auction date named by the saved adverts."""
 day=None
 for s,_,a in obs:day=auction_day(a,s) or day
 return day
def passed(obs):
 """(auction date, last seen) when the home was still advertised, and not under offer, after its auction day."""
 day=named_day(obs)
 if not day or not obs:return None
 last,banner,_=obs[-1]
 return (day,last) if last>day and 'under offer' not in banner.lower() else None
def phrases(text):
 """Pressure wording in the agent's own advert."""
 return sorted({m.group(0).lower() for w in WORDS for m in re.finditer(w,text,re.I)}),bool(re.search(EMPTY,text,re.I))
def load(A):
 db=A.ROOT/'data/search_twice_weekly/listing_history.sqlite';ix=A.ROOT/'data/listing_descriptions/index.jsonl';
 sig=tuple(p.stat().st_mtime_ns if p.exists() else 0 for p in(db,ix))
 with LOCK:
  if CACHE.get('sig')==sig:return CACHE['v']
  obs=collections.defaultdict(list);ads={}
  with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True)) as c:
   for i,s,b,a in c.execute('select listing_id,seen_at,banner,auction from observations order by seen_at'):obs[str(i)].append((dt.date.fromisoformat(s[:10]),b or '',a or ''))
  if ix.exists():
   for l in ix.read_text().splitlines():
    x=json.loads(l);p=ix.parent/x['file']
    if p.exists():ads[x['dwelling_key']]=phrases(p.read_text().split('## Latest description')[-1].split('## Earlier')[0])
  v=dict(obs=obs,ads=ads);CACHE.update(sig=sig,v=v);return v
def rate(r,days,least,auc=None,result=None,words=(),empty=False,ad=True,sale=None,today=None):
 """Returns dict(level, points, signs[(points, text)], missing[text])."""
 s=[];miss=[];h=r['_history'];cut=h.get('net_pct') or 0
 k=result and result['outcome']
 if k in('passed_in','no_bids'):
  sure=result['source'] in('published','attended');who={'published':'A published result says so','attended':'You were there','agent':'The agent told you','other':'You were told this'}[result['source']]
  s.append((3 if sure or auc else 1.5,('The auction got no bids' if k=='no_bids' else 'The home did not sell at auction')+f'. {who}'+(f', and it was still advertised on {auc[1]:%-d %B}' if auc else '' if sure else ', and nothing else backs it up yet')))
 elif k=='withdrawn':s.append((1,'The auction was cancelled'))
 elif k in('sold','sold_before'):s.append((0,'A recorded result says this home has sold'))
 elif auc and k!='postponed':s.append((1,f'The auction date ({auc[0]:%-d %B}) passed and the home was still advertised on {auc[1]:%-d %B}. It probably did not sell, but ask the agent'))
 if days is not None and days>=45:s.append((3 if days>=90 else 1.5,f"For sale for {'at least ' if least else ''}{days} days. Sydney’s typical time is 46"))
 if cut>=5:s.append((3 if cut>=15 else 2 if cut>=10 else 1,f'The asking price has been cut by {cut:.0f}%'))
 if (h.get('counts') or {}).get('relisted'):s.append((1,'It was taken off the market and listed again'))
 if words:s.append((1,'The advert says “'+'”, “'.join(words[:2])+'”. Agents use this wording freely, so it counts a little'))
 if empty:s.append((.5,'The advert says the home is empty, so the owner is paying for it without living there or earning rent'))
 pull=sum(p for p,_ in s)
 if sale and r['lo'] and sale['date'].year>=2019:
  g=100*(r['lo']/sale['price']-1);when=f"{sale['date']:%B %Y}";paid=f"${sale['price']:,.0f}"
  if g<10:s.append((-1,f'The owner paid {paid} in {when}, so the asking price leaves them little or no profit. They may resist going lower'))
  else:s.append((0,f'The owner paid {paid} in {when}. The asking price is {g:.0f}% more, so they have room to move'))
 else:miss.append('what the owner paid')
 if not ad:miss.append('the advert wording')
 if least:miss.append('the exact listing date')
 return dict(level='High' if pull>=5 else 'Some' if pull>=2 else 'Low',points=sum(p for p,_ in s),signs=s,missing=miss)
def of(A,r,days,least,result=None):
 v=load(A);k=r['_key'];w,e=v['ads'].get(k,((),False))
 return rate(r,days,least,passed(v['obs'].get(str(r.get('id')),[])),result,w,e,k in v['ads'],S.last(A,r))
def panel(p):
 c={'High':'high','Some':'some','Low':'low'}[p['level']];say={'High':'Several signs suggest this seller may accept less.','Some':'There are some signs this seller may accept less.','Low':'We have found little sign of pressure so far. That does not prove there is none.'}[p['level']]
 b=f'<h3 id="pressure">Seller pressure: <span class="press {c}">{p["level"]}</span></h3><p>{say}</p>'
 if p['signs']:b+='<ul class="signs">'+''.join(f'<li class="{"up" if n>0 else "down" if n<0 else "flat"}">{E(t)}. <small>{"Adds "+format(n,"g")+" to the discount" if n>0 else "Takes "+format(-n,"g")+" off the discount" if n<0 else "No effect on the offer"}</small></li>' for n,t in p['signs'])+'</ul>'
 if p['missing']:b+='<p class="muted">Not known: '+E(', '.join(p['missing']))+'.</p>'
 return b+'<p class="muted">Ask the agent: Why are they selling? Have they bought another home? Did anyone offer before or after the auction? What settlement date suits them?</p>'
