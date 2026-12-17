"""Sold homes on the site (owner ask, 16 Dec 2026: a Sold filter on Ranked homes, the usual home page for a sold home,
and the sale price set against every number we gave it).

Read only. Sources:
 - framework table monitor_tracked_home_sold (REA sold listings saved by the search's sold step, twice_weekly/rea_sold.py)
 - what we recorded before the sale: the home's row in the newest dated Family Home Review that still held it
   (reports/Family-Home-Review-<date>-<review>.html) and that review's history and assessment (monitor_home_decisions)
 - our numbers: saved by the site each day (table estimates, from 16 Dec 2026) and recalculated as of the sale date
   (accuracy.json: the value model and offer rules run with only register sales from before that day)
A home counts as sold only when a REA sold listing matched its full street address."""
import datetime as dt, html, json, re, sqlite3, threading
from contextlib import closing
E=lambda x:html.escape(str(x if x is not None else ''),quote=True)
LOCK=threading.Lock();CACHE={};ROWS={}
STATUS={'SOLD':'Sold','SOLD_PRICE_WITHHELD':'Sold, price withheld'}
LOOKED='the site’s saved numbers (from 16 Dec 2026), the recalculation as of the sale date (accuracy check) and the REA sold listing'
def M(v):return f'${v:,.0f}' if isinstance(v,(int,float)) and v else None
def day(s):
 try:return dt.date.fromisoformat(str(s)[:10])
 except (TypeError,ValueError):return None
def nice(s):
 d=day(s);return f'{d:%-d %b %Y}' if d else (s or '')
def reports(A):
 """Dated Family Home Review files, newest first: [(path, date, short review id)]."""
 out=[]
 for p in A.ROOT.glob('reports/Family-Home-Review-*.html'):
  m=re.match(r'Family-Home-Review-(\d{4}-\d{2}-\d{2})-([0-9a-f]+)\.html$',p.name)
  if m:out.append((p,m.group(1),m.group(2)))
 return sorted(out,key=lambda t:t[1],reverse=True)
def rows_of(path):
 """Rows of one report file (cached by file time; the files are large)."""
 sig=path.stat().st_mtime_ns
 if ROWS.get(path,(None,))[0]!=sig:
  m=re.search(r'<script type="application/json" id="data">(.*?)</script>',path.read_text(),re.S)
  ROWS[path]=(sig,[r for r in json.loads(m.group(1)) if not r.get('intake')] if m else [])
 return ROWS[path][1]
def tracked(A):
 with closing(sqlite3.connect(f'file:{A.DB.resolve()}?mode=ro',uri=True,timeout=10)) as c:
  c.row_factory=sqlite3.Row
  try:return [dict(x) for x in c.execute('select * from monitor_tracked_home_sold order by sold_date desc,address')]
  except sqlite3.Error:return []
def records(A):
 """One record per sold home, newest sale first. Each looks like a site home row (same fields the home page uses)
 built from the last report that held it, plus _sold (the sale), _was (its group then), _report and _review."""
 from listing_facts import address_key
 with LOCK:
  files=reports(A)
  sig=(A.DB.stat().st_mtime_ns,tuple((p.name,p.stat().st_mtime_ns) for p,_,_ in files),A.BASELINE.stat().st_mtime_ns if A.BASELINE.exists() else 0)
  if CACHE.get('sig')==sig:return CACHE['v']
  sold=[s for s in tracked(A) if s['status'] in STATUS];want={s['dwelling_key']:s for s in sold};found={}
  cur={}
  try:cur=json.loads(A.BASELINE.read_text())['properties']
  except (OSError,ValueError,KeyError):pass
  with closing(sqlite3.connect(f'file:{A.DB.resolve()}?mode=ro',uri=True,timeout=10)) as c:
   for path,date,short in files:
    left=[k for k in want if k not in found]
    if not left:break
    here={address_key(r['a']):r for r in rows_of(path)}
    rid=c.execute("select review_id from monitor_home_decisions where review_id like ? limit 1",(short+'%',)).fetchone()
    rid=rid[0] if rid else None
    for k in left:
     r=here.get(k)
     if not r:continue
     r=json.loads(json.dumps(r));h=a={}
     if rid:
      z=c.execute('select history,assessment from monitor_home_decisions where review_id=? and dwelling_key=?',(rid,k)).fetchone()
      if z:h,a=json.loads(z[0] or '{}'),json.loads(z[1] or '{}')
     r.update(_key=k,_was=r['g'],g='Sold',_report=path.name,_report_date=date,_review=rid or short,_history=h,_location=a.get('address_location',{}),
      _exact_location=a.get('address_resolved',False),_curated=cur.get(k),_current_analysis=False,_audit={},prank=None,_inside=False)
     found[k]=r
  out=[]
  for s in sold:
   k=s['dwelling_key'];r=found.get(k)
   if not r:  # sold, but no dated report held it: keep the sale with what the sold step saved
    r=dict(a=s['address'],g='Sold',_was=None,_key=k,_report=None,_report_date=None,_review=None,_history={},_location={},_exact_location=False,_curated=None,
     _current_analysis=False,_audit={},prank=None,_inside=False,lo=s['last_guide_low'],hi=s['last_guide_high'],b=[None,None,None],t='',data=[],url=s['source_url'],rank=None,
     yr=None,tr=None,trip=None,ratings=[None,None],warn='Sold before a dated report recorded it.',facts='')
   r['_sold']=s;out.append(r)
  CACHE.update(sig=sig,v=out);return out
def find(A,k):return next((r for r in records(A) if r['_key']==k),None)
def recalc(A,r):
 """Our numbers rebuilt as of the sale date (accuracy.json row) or None."""
 import accuracy as AC
 z=AC.load() or {};d=r['_sold']['sold_date']
 rows=[x for x in z.get('rows',[]) if x['k']==r['_key']]
 return next((x for x in rows if x['date']==d),rows[-1] if rows else None)
def saved(A,r):
 """Last numbers the site saved for this home while it was for sale (or its newest row), or None."""
 import estimates as ES
 last,gone,newest=ES.before(A,r['_key']);return last or newest
def pct(price,v):return None if not price or not v else 100*(price/v-1)
def vs(price,v):
 p=pct(price,v)
 if p is None:return ''
 if abs(price-v)<500:return 'same'
 return f"{M(abs(price-v))} {'above' if price>v else 'below'} ({p:+.1f}%)"
def lines(A,r):
 """[(label, saved value, recalculated value, note)] for every number we give a home."""
 s=r['_sold'];sv=saved(A,r) or {};rc=recalc(A,r) or {}
 ask_lo=sv.get('ask_lo') or s.get('last_guide_low') or r.get('lo');ask_hi=sv.get('ask_hi') or s.get('last_guide_high') or r.get('hi')
 rng=lambda lo,hi:(lo+hi)/2 if lo and hi else lo or hi
 return [('Last asking price',rng(ask_lo,ask_hi),rng(rc.get('ask_lo'),rc.get('ask_hi')),(M(ask_lo) or '')+(' to '+M(ask_hi) if ask_hi and ask_hi!=ask_lo else '')+(' (middle of the range used)' if ask_hi and ask_hi!=ask_lo else '')),
  ('Fair value',sv.get('fair'),rc.get('est'),(f"recalculated likely range {M(rc['low'])} to {M(rc['high'])}, {rc.get('conf')} confidence" if rc.get('low') else '')),
  ('First offer',sv.get('offer_first'),rc.get('first'),''),
  ('Aim to pay',sv.get('offer_aim'),rc.get('aim'),''),
  ('Walk-away price',sv.get('walk_away'),rc.get('walk'),'')],sv,rc
def why_missing(sv,rc,label,a=None,c=None):
 out=[]
 if a:pass
 elif not sv:out.append('the site had stopped listing this home before it started saving numbers on 16 Dec 2026')
 elif label=='Fair value':out.append('saved: the value model gave no fair value (too few similar sales)')
 elif label=='Walk-away price':out.append('saved: no walk-away was set. '+(sv.get('offer_note') or 'the offer rules give one only when the asking price leaves room above the aim'))
 elif sv.get('offer_note'):out.append('saved: '+sv['offer_note'].rstrip('.'))
 if c:pass
 elif not rc:out.append('the accuracy check has no recalculation for this sale (price withheld or not in its sales list)')
 elif rc.get('why'):out.append('recalculation: '+rc['why'])
 elif label in('First offer','Aim to pay','Walk-away price') and not rc.get('ask_lo'):out.append('recalculation: no REA asking price before the sale, so no offer could be rebuilt')
 return '; '.join(out)
def head(r):
 s=r['_sold'];p=M(s['sold_price'])
 return (f"Sold for {p} on {nice(s['sold_date'])}" if p else f"Sold on {nice(s['sold_date'])}, price withheld")
def panel(A,r):
 """On a sold home's page: the sale, and the sale price set against each of our numbers."""
 s=r['_sold'];price=s['sold_price'];L,sv,rc=lines(A,r)
 url=s.get('source_url') or '';url=url if url.startswith('https://www.realestate.com.au/') else ''
 b=f'<section class="panel shsold" id="soldnow"><h2>{E(head(r))}</h2><p>From the REA sold listing'+(f' (<a href="{E(url)}" rel="noopener noreferrer" target="_blank">open ↗</a>)' if url else '')+f'. Last seen for sale {E(nice(s.get("last_seen_for_sale")))}.'
 if r.get('_report'):b+=f' Everything else on this page is what we recorded before the sale: the search of {E(nice(r["_report_date"]))}, when it was in “{E(A.TITLES.get(r["_was"],r["_was"]))}”.'
 else:b+=' No dated search report held this home, so only the sale and its last asking price are known.'
 b+='</p>'
 svh='Saved by the site'+(f"<small>{E(nice(sv['saved_on']))}</small>" if sv else '')
 b+=f'<div class="table-scroll"><table class="shcmp"><thead><tr><th>Our number</th><th>{svh}</th><th>Sold vs saved</th><th>Recalculated as of the sale date</th><th>Sold vs recalculated</th></tr></thead><tbody>'
 for label,a,c,note in L:
  miss=why_missing(sv,rc,label,a,c) if not a or not c else ''
  b+=(f"<tr><th scope=\"row\">{E(label)}{('<small>'+E(note)+'</small>') if note else ''}</th><td>{E(M(a) or 'Not found')}</td><td>{E(vs(price,a) or '–')}</td>"
   f"<td>{E(M(c) or 'Not found')}</td><td>{E(vs(price,c) or '–')}</td></tr>"+(f'<tr class="shmiss"><td colspan="5">Not found for {E(label.lower())}: {E(miss)}.</td></tr>' if miss else ''))
 b+='</tbody></table></div>'
 n=[]
 if sv and day(sv['saved_on']) and day(s['sold_date']) and day(sv['saved_on'])>=day(s['sold_date']):
  n.append(f"The site began saving its numbers on 16 Dec 2026. These were saved on {nice(sv['saved_on'])}, after the sale date, but from the search data of {nice(r.get('_report_date') or '')}: the asking price then, and NSW sales register prices up to October. The sale itself was not in them.")
 if rc:n.append('Recalculated = today’s value model and offer rules run as if on the sale date, using only NSW register sales from before that day and none within 120 days of the sale. It is worked out after the fact, not a number we saved before the sale.')
 n.append('“Sold vs” is the sale price minus our number; plus means it sold above our number. Looked in '+LOOKED+'.')
 return b+''.join(f'<p class="muted">{E(x)}</p>' for x in n)+'</section>'
def card(A,r):
 """A sold home's card for Ranked homes: the sale first, then our numbers beside it."""
 s=r['_sold'];link=E(A.propurl(r['_key']));L,sv,rc=lines(A,r);price=s['sold_price']
 b=[x if x is not None else '–' for x in (r.get('b') or [])]+['–']*3
 parts=r['a'].split(', ');street=parts[0];sub=parts[-1] if len(parts)>1 else ''
 nums=[]
 for label,a,c,_ in L[1:]:
  v=a or c
  if v:nums.append(f"{label} {M(v)}"+(' (recalculated)' if not a else '')+(f", sold {vs(price,v)}" if price else ''))
 return ('<article class="home shcard"><header><span class="rank">Sold</span><div><h2><a href="'+link+'">'+E(sub or street)+'</a></h2><p>'+E(street if sub else '')+'</p></div></header>'
  '<div class="money"><strong>'+E(M(price) or 'Price withheld')+'</strong><span class="cut">'+E(nice(s['sold_date']))+'</span></div>'
  +'<p class="beds"><b>'+E(b[0])+'</b> bed <b>'+E(b[1])+'</b> bath <b>'+E(b[2])+'</b> car <span>'+E(str(r.get('t') or '').title())+'</span></p>'
  +'<p class="offer">Last asking '+E(L[0][3] or 'not found')+'</p>'
  +''.join('<p class="shnum">'+E(x)+'</p>' for x in nums)+('' if nums else '<p class="shnum">Our fair value and offers: not found (see the home page for why).</p>')
  +('<p class="say">Was “'+E(A.TITLES.get(r['_was'],r['_was']))+'” in the search of '+E(nice(r['_report_date']))+'.</p>' if r.get('_was') else '')+'</article>')
def table(A,keys=()):
 """For /estimates: every sold home with the sale price against each of our numbers."""
 rr=records(A)
 if not rr:return ''
 h=('<section class="panel" id="soldvs"><h2>Sold homes: sale price against each of our numbers</h2><p>For each home the search found sold, the sale price next to our last asking price, fair value, first offer, aim-to-pay and walk-away price. '
  'Each number is the one the site saved, or if there is none, the one recalculated as of the sale date (marked R). Plus means it sold above our number.</p>'
  '<div class="table-scroll"><table><thead><tr><th>Home</th><th>Sold for</th><th>Last asking</th><th>Fair value</th><th>First offer</th><th>Aim to pay</th><th>Walk-away</th></tr></thead><tbody>')
 for r in rr:
  s=r['_sold'];L,sv,rc=lines(A,r);price=s['sold_price'];cells=[]
  for label,a,c,_ in L:
   v=a or c
   p=pct(price,v)
   cells.append(f"<td>{E(M(v) or 'Not found')}{' R' if v and not a else ''}<small>{E(f'{p:+.1f}%' if p is not None else '')}</small></td>")
  h+=(f"<tr><td><a href=\"{E(A.propurl(r['_key']))}\">{E(r['a'])}</a><small>{E(A.TITLES.get(r['_was'],r['_was']) or '')}</small></td>"
   f"<td>{E(M(price) or 'Withheld')}<small>{E(nice(s['sold_date']))}</small></td>"+''.join(cells)+'</tr>')
 return h+'</tbody></table></div><p class="muted">R = recalculated as of the sale date (not saved before the sale). Not found = neither source has it; each home’s page says why. Looked in '+E(LOOKED)+'.</p></section>'
