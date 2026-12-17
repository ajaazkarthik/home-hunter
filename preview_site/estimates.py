"""Our numbers for each home, saved once a day, so a home that goes under offer, sells or leaves the search keeps
the estimate we gave it. Stored in the site's own database (BUYER_FEEDBACK_DB, table estimates); the framework's
database is only read. The page /estimates puts the last numbers before a home went under offer or left the search
next to the sale price, when the NSW sales register, REA's sold listings (saved by the search's sold step,
twice_weekly/rea_sold.py) or a recorded auction result has one."""
import datetime as dt, html, sqlite3, threading
from contextlib import closing
E=lambda x:html.escape(str(x if x is not None else ''),quote=True)
LOCK=threading.Lock();DONE={}
COLS=('property_key','saved_on','address','review_id','grp','your_rank','inside','ai_fit','ask_lo','ask_hi','fair','fair_low','fair_high','fair_conf','offer_first','offer_aim','walk_away','offer_note','ai_short_fit')
def init(c):
 c.execute('CREATE TABLE IF NOT EXISTS estimates(property_key TEXT NOT NULL,saved_on TEXT NOT NULL,address TEXT NOT NULL,review_id TEXT,grp TEXT,your_rank INTEGER,inside INTEGER,ai_fit TEXT,ask_lo INTEGER,ask_hi INTEGER,fair INTEGER,fair_low INTEGER,fair_high INTEGER,fair_conf TEXT,offer_first INTEGER,offer_aim INTEGER,walk_away INTEGER,offer_note TEXT,PRIMARY KEY(property_key,saved_on))')
 cols={x[1] for x in c.execute('PRAGMA table_info(estimates)')}
 if 'ai_short_fit' not in cols:c.execute('ALTER TABLE estimates ADD COLUMN ai_short_fit TEXT')  # 16 Dec 2026: ai_fit is the final verdict, this keeps the short one-home read
def row(A,r,day,rid,fits,short=None):
 import fair_value as FV,negotiate as N
 try:z=FV.of(A,r)
 except Exception:z=None
 try:p=N.of(A,r)
 except Exception:p=None
 p=p if p and not p.get('stop') else {}
 return (r['_key'],day,r['a'],rid,r['g'],r.get('prank'),int(bool(r.get('_inside'))),fits.get(r['_key']),r['lo'],r['hi'],
  z and z['est'],z and z['low'],z and z['high'],z and z['conf'],p.get('first'),p.get('target'),p.get('walk'),p.get('note'),(short or {}).get(r['_key']))
def record(A,today=None):
 """Save today's numbers for every home. Runs again only when the day or the search review changes."""
 day=(today or dt.date.today()).isoformat()
 with LOCK:
  rr,st=A.data();k=(day,st['inventory_review_id'])
  if DONE.get('k')==k:return 0
  import ai_review as RV
  fits=RV.final_fits();short={a:v.get('fit') for a,v in RV.verdicts().items()}  # the one final verdict, the same one the site shows
  rows=[row(A,r,day,st['inventory_review_id'],fits,short) for r in rr]
  with closing(A.connect_feedback()) as c,c:
   init(c);c.executemany(f'insert or replace into estimates({",".join(COLS)}) values({",".join("?"*len(COLS))})',rows)
  DONE['k']=k;return len(rows)
def keeper(A,every=3600):
 import time
 while True:
  try:record(A)
  except Exception as e:print('estimates:',e,flush=True)
  try:
   import accuracy as AC
   AC.refresh(A.ROOT,A.FEEDBACK)
  except Exception as e:print('accuracy:',e,flush=True)
  try:
   import dailychanges as DC
   DC.record(A)  # saves "new inside your limits" for each search run (Daily changes panel)
  except Exception as e:print('daily changes:',e,flush=True)
  time.sleep(every)
def before(A,k):
 """Last saved numbers while the home was still for sale, and the first day we saw it under offer (or None)."""
 with closing(A.connect_feedback()) as c:
  c.row_factory=sqlite3.Row;init(c)
  rs=[dict(x) for x in c.execute('select * from estimates where property_key=? order by saved_on',(k,))]
 last=None;gone=None
 for x in rs:
  if x['grp']=='Under offer':gone=gone or x['saved_on']
  else:last=x;gone=None
 return last,gone,(rs[-1] if rs else None)
def sale_after(A,address,since):
 """First NSW sales register sale of this exact address on or after a date, or None."""
 from twice_weekly import sales as S
 import sold
 p=S.split_address(address)
 if not p:return None
 unit,house,(base,typ),sub=p;f=A.ROOT/'data/search_twice_weekly/vg_sales.sqlite'
 with closing(sqlite3.connect(f'file:{f}?mode=ro',uri=True)) as c:
  c.row_factory=sqlite3.Row
  for z in c.execute('select * from sales where suburb=? and house=? and street_base=? order by contract',(sub,house,base)):
   if typ and z['street_type'] and z['street_type']!=typ or (z['unit'] or '')!=unit:continue
   d=sold.day(z['contract']) or sold.day(z['settlement'])
   if d and z['price'] and d.isoformat()>=since:return dict(date=d,price=z['price'])
 return None
SOLDCACHE={}
def sold_map(A):
 """{property key: REA sold record} from the framework table monitor_tracked_home_sold (read only, cached until it changes).
 A home is in it only when a REA sold card matched its full street address; leaving the search never puts it there."""
 try:
  sig=(A.DB.stat().st_mtime_ns,)
  if SOLDCACHE.get('sig')==sig:return SOLDCACHE['v']
  with closing(sqlite3.connect(f'file:{A.DB}?mode=ro',uri=True,timeout=5)) as c:
   rows=c.execute('select dwelling_key,status,sold_price,price_text,sold_date,source_url from monitor_tracked_home_sold order by sold_date').fetchall()
 except (OSError,sqlite3.Error):return {}
 v={k:dict(status=st,price=p,text=t,date=d,url=u) for k,st,p,t,d,u in rows}
 SOLDCACHE.update(sig=sig,v=v);return v
def rea_sold(A,k):return sold_map(A).get(k)
def M(v):return f'${v:,.0f}' if v else '–'
def result(A,k,address,since):
 import evidence as EV,sold
 s=sale_after(A,address,since)
 if s:return s['price'],f"NSW sales register, contract {s['date']:%-d %b %Y}"
 z=rea_sold(A,k)
 if z:
  d=sold.day(z['date']);ds=f"{d:%-d %b %Y}" if d else z['date']
  if z['price']:return z['price'],f"REA sold listing, sold {ds}"
  return None,f"Sold {ds}, price withheld (REA sold listing)"
 x=EV.latest(A,k)
 if x and x['outcome'] in('sold','sold_before'):return None,f"Recorded {x['outcome'].replace('_',' ')} {x['auction_date']} (no price recorded)"
 return None,'No sale price found yet'
def panel(A,r):
 """On an under-offer home's page: the numbers we gave it while it was for sale."""
 if r['g']!='Under offer':return ''
 last,gone,_=before(A,r['_key'])
 b='<section class="panel" id="before"><h2>Our numbers before it went under offer</h2>'
 if not last:return b+'<p class="muted">The site started saving its numbers each day on 16 December 2026, and this home was already under offer then. The value and offer shown on this page use today’s data and its last asking price.</p></section>'
 price,src=result(A,r['_key'],r['a'],last['saved_on'])
 return b+f"<p>Saved {E(last['saved_on'])}: asking {M(last['ask_lo'])}"+(f" to {M(last['ask_hi'])}" if last['ask_hi'] and last['ask_hi']!=last['ask_lo'] else '')+f", our fair value {M(last['fair'])}, aim to pay {M(last['offer_aim'])}"+(f", your rank {last['your_rank']}" if last['your_rank'] else '')+(f", AI verdict {E(last['ai_fit'])}" if last['ai_fit'] else '')+f".</p><p><strong>Sold price:</strong> {M(price) if price else E(src)}"+(f" ({E(src)})" if price else '')+'</p></section>'
def dv(price,v):
 if not price or not v:return ''
 return f"<small> sold {100*(price/v-1):+.1f}%</small>"
def page(A):
 rr,st=A.data();now={r['_key']:r for r in rr}
 with closing(A.connect_feedback()) as c:
  c.row_factory=sqlite3.Row;init(c)
  keys=[x[0] for x in c.execute('select distinct property_key from estimates')]
  since=c.execute('select min(saved_on) from estimates').fetchone()[0]
 out=[]
 for k in keys:
  r=now.get(k)
  if r and r['g']!='Under offer':continue
  last,gone,newest=before(A,k);x=last or newest
  if not x:continue
  price,src=result(A,k,x['address'],x['saved_on'])
  diff=f"{100*(price/x['fair']-1):+.0f}%" if price and x['fair'] else '–'
  out.append((x['address'],'Sold' if rea_sold(A,k) else 'Under offer' if r else 'Left the search',x,price,src,diff,last is None,k))
 out.sort(key=lambda t:(t[3] is None,t[0]))
 h=f'<h1>Our numbers against what homes sold for</h1><section class="panel" id="saved"><p>Each day the site saves its fair value, offer and rank for every home (from {E(since or "today")}). When a home goes under offer or leaves the search, its last numbers while for sale stay here, next to the sale price once REA’s sold listings, the NSW sales register or a recorded auction result has it. A home shows as Sold only when a REA sold listing matches its full street address.</p></section>'
 import soldhomes as SH
 try:h+=SH.table(A)
 except Exception as e:h+=f'<section class="panel"><p class="muted">The sold homes table could not be shown ({E(e)}).</p></section>'
 import accuracy as AC
 try:h+=AC.section(A,now)
 except Exception as e:h+=f'<section class="panel"><p class="muted">The accuracy check could not be shown ({E(e)}).</p></section>'
 if not out:return A.page('Our numbers vs results',h+'<section class="panel"><p>No home has gone under offer or left the search since saving started.</p></section>')
 import soldhomes as SH
 soldk={r['_key'] for r in SH.records(A)}
 t='<section class="panel"><div class="table-scroll"><table><thead><tr><th>Home</th><th>Now</th><th>Saved</th><th>Asking</th><th>Our fair value</th><th>First offer</th><th>Aim to pay</th><th>Walk-away</th><th>Your rank / AI verdict</th><th>Sold for</th><th>Sold vs our value</th></tr></thead><tbody>'
 for a,state,x,price,src,diff,late,k in out:
  link=f'<a href="{E(A.propurl(k))}">{E(a)}</a>' if k in now or k in soldk else E(a)
  t+=f"<tr><td>{link}</td><td>{E(state)}{' (already under offer when saving began)' if late else ''}</td><td>{E(x['saved_on'])}</td><td>{M(x['ask_lo'])}{(' to '+M(x['ask_hi'])) if x['ask_hi'] and x['ask_hi']!=x['ask_lo'] else ''}</td><td>{M(x['fair'])}{dv(price,x['fair'])}</td><td>{M(x['offer_first'])}{dv(price,x['offer_first'])}</td><td>{M(x['offer_aim'])}{dv(price,x['offer_aim'])}</td><td>{M(x['walk_away'])}{dv(price,x['walk_away'])}</td><td>{E(x['your_rank'] or '–')} / {E(x['ai_fit'] or '–')}</td><td>{M(price) if price else ''}<small>{E(src)}</small></td><td>{diff}</td></tr>"
 return A.page('Our numbers vs results',h+t+'</tbody></table></div></section>')
