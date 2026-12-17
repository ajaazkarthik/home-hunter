"""Private loopback-only buyer dashboard. Canonical facts read only; feedback stored separately."""
import argparse, collections, datetime, hashlib, html, json, os, re, secrets, sqlite3, sys, threading
from pathlib import Path
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs,urlencode,quote
from contextlib import closing
ROOT=Path(os.environ.get('HOME_HUNTER_ROOT') or next((p for p in (Path(__file__).resolve().parent.parent,) if (p/'data').is_dir()),Path.home()/'Projects/NSW_First_Home_Hunter'))
sys.path.insert(0,str(ROOT))
from listing_facts import address_key
import control_centre as cc
import visuals as V
import mine as MY
import presentation as P
import glance as G
import outlook as OL
import negotiate as NG
import hazard as HZ
import evidence as EV
import contract_web as CW
import homes_map as HM
import ai_rank as AI
import prefrank as PR
import estimates as ES
import soldhomes as SH
import photo_check as PC
import decision as D
cc.init(sys.modules[__name__])
HERE=Path(__file__).resolve().parent
# Local private-access settings; environment overrides allow isolated tests.
try: MOBILE_ACCESS=json.loads((HERE/'mobile_access.json').read_text())
except (OSError,ValueError): MOBILE_ACCESS={}

REPORT=ROOT/'reports/family_home_review_current.html'
DB=ROOT/'data/search_twice_weekly/listing_history.sqlite'
CURATED=ROOT/'reports/NSW_Home_Buyer_Analysis_2026-12-15.html'
BASELINE=HERE/'analysis_baseline.json'
FEEDBACK=Path(os.environ.get('BUYER_FEEDBACK_DB',str(ROOT/'data/buyer_website_feedback.sqlite')))
ORDER=['House','Townhouse','Verify first','Hold','Title or attached','Older dwelling','Auction or open guide','Range over $1m','Works or land','Status or occupancy','Commute over limit','Outside or type check','Address unresolved','Under offer']
TITLES={'House':'Ranked houses','Townhouse':'Ranked townhouses','Verify first':'Verify first','Hold':'On hold','Title or attached':'Title / attached dwelling','Older dwelling':'Older dwelling','Auction or open guide':'Auction / open guide','Range over $1m':'Guide exceeds ceiling','Works or land':'Major works / land','Status or occupancy':'Availability / occupancy','Commute over limit':'Commute too long','Outside or type check':'Outside preferences','Address unresolved':'Address unverified','Under offer':'Under offer'}
STATUS=['Interested','Inspect','Needs investigation','Not interested','General feedback']
LOCK=threading.Lock(); CACHE={}
def esc(s):return html.escape(str(s if s is not None else 'Not available'),quote=True)
def clean(s):return ' '.join(str(s or '').split())
class Text(HTMLParser):
 def __init__(self):super().__init__(convert_charrefs=True);self.out=[]
 def handle_data(self,d):self.out.append(d)
def plain(s):
 p=Text();p.feed(s);return clean(' '.join(p.out))
def hashrow(r):return hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
def read_rows():
 raw=REPORT.read_text()
 m=re.search(r'<script type="application/json" id="data">(.*?)</script>',raw,re.S)
 if not m:raise ValueError('Family report data missing')
 rr=[r for r in json.loads(m.group(1)) if not r.get('intake')]
 keys=[address_key(r['a']) for r in rr]
 if len(keys)!=len(set(keys)):raise ValueError('Duplicate property identities')
 with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as c:
  st=dict(c.execute('select name,value from monitor_state'));rid=st['inventory_review_id']
  rows={k:(g,json.loads(a)) for k,g,a in c.execute('select dwelling_key,disposition,assessment from monitor_home_decisions where review_id=?',(rid,))}
 if set(keys)!=set(rows):raise ValueError('Family report does not match current database scope')
 for r,k in zip(rr,keys):
  if r['g']!=rows[k][0] or (r['g'] in ('House','Townhouse') and r['rank']!=rows[k][1]['scorerank']):raise ValueError('Family report/database rank mismatch')
 return rr,st
def initialise_analysis():
 rr,st=read_rows(); d={address_key(r['a']):r for r in rr if r['g']!='Under offer'}
 raw=CURATED.read_text(); result={}
 for card in re.findall(r'<article\b[^>]*>.*?</article>',raw,re.S):
  title=re.search(r'<h3>(.*?)</h3>',card,re.S)
  if not title:raise ValueError('Missing article title')
  k=address_key(plain(title.group(1)));r=d.get(k)
  if not r or k in result:raise ValueError('Unmatched or duplicate curated record '+k)
  facts=[]
  for body in re.findall(r'<p class="fact">(.*?)</p>',card,re.S):
   label=re.search(r'<b>(.*?)</b>',body,re.S)
   if label:facts.append([plain(label.group(1)).rstrip(':'),plain(body[label.end():])])
  analyses={}
  for name in ('plus','minus','verdict'):
   m=re.search(r'<span class="'+name+r'">.*?</span>(.*?)</p>',card,re.S)
   if m:analyses[name]=plain(m.group(1))
  if (r['g'] in ('House','Townhouse')) != (set(analyses)=={'plus','minus','verdict'}):raise ValueError('Missing / unexpected narrative '+k)
  result[k]={'digest':hashrow(r),'address':r['a'],'rank':r['rank'],'group':r['g'],'facts':facts,'analysis':analyses,'date':'2026-12-15'}
 if set(result)!=set(d):raise ValueError('Curated scope differs from active inventory')
 if BASELINE.exists():raise ValueError('Baseline already exists; never silently rebase old analysis')
 BASELINE.write_text(json.dumps({'review':st['inventory_review_id'],'inventory_run':st['current_search_run'],'source_sha256':hashlib.sha256(raw.encode()).hexdigest(),'properties':result},ensure_ascii=False,separators=(',',':')))
 print('Imported',len(result),'curated records;',sum(bool(x['analysis']) for x in result.values()),'individual buyer assessments')
def data():
 # Check report and DB publication metadata each request; atomic replacement reloads evidence.
 with LOCK:
  stat=REPORT.stat()
  with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as c:
   state=dict(c.execute('select name,value from monitor_state'))
  audit_path=ROOT/'reports/property_quality_audit/latest.json'
  sig=(stat.st_mtime_ns,stat.st_size,BASELINE.stat().st_mtime_ns,state.get('inventory_review_id'),state.get('current_search_run'),audit_path.stat().st_mtime_ns if audit_path.exists() else 0)
  if CACHE.get('sig')==sig:return CACHE['value']
  rr,st=read_rows();cur=json.loads(BASELINE.read_text())['properties'];audit={}
  try:
   a=json.loads((ROOT/'reports/property_quality_audit/latest.json').read_text())
   if a['summary']['review']==st['inventory_review_id']:
    audit=json.loads((Path(a['path'])/'blind_assessments.json').read_text())['assessments']
  except (KeyError,OSError,ValueError):pass
  for r in rr:
   k=address_key(r['a']);r['_key']=k;r['_curated']=cur.get(k);r['_current_analysis']=bool(cur.get(k) and cur[k]['digest']==hashrow({a:v for a,v in r.items() if not a.startswith('_')}));r['_audit']=audit.get(k,{})
  with closing(sqlite3.connect(DB.resolve().as_uri()+'?mode=ro',uri=True)) as c:
   histories={k:json.loads(h) for k,h in c.execute('select dwelling_key,history from monitor_home_decisions where review_id=?',(st['inventory_review_id'],))}
   decisions={k:json.loads(a) for k,a in c.execute('select dwelling_key,assessment from monitor_home_decisions where review_id=?',(st['inventory_review_id'],))}
   cards=dict(c.execute('select listing_id,inspection from monitor_search_cards where run_at=?',(st['current_search_run'],)))
  for r in rr:
   source=decisions.get(r['_key'],{})
   r['_program_score']=source.get('score')
   r['_program_parts']=source.get('parts') or {}
   r['_checks']=source.get('notes') or []
   r['_costs']=(source.get('value_cost_context') or {}).get('costs') or {}
   r['_capture']=st['current_search_run'] if str(r.get('id')) in cards else None
   r['_inspection']=cards.get(str(r.get('id'))) or ''
   r['_history']=histories.get(r['_key'],{})
   r['_location']=decisions.get(r['_key'],{}).get('address_location',{})
   r['_exact_location']=decisions.get(r['_key'],{}).get('address_resolved',False)
  G.S.school_extra(sys.modules[__name__],rr)
  G.S.apply_age(sys.modules[__name__],rr,st,decisions)
  PR.apply(rr,AI.RV.every(rr))
  rr.sort(key=lambda r:(ORDER.index(r['g']) if r['g'] in ORDER else 999,r['rank'] or 9999,r['a'].casefold()))
  val=(rr,st);CACHE.update(sig=sig,value=val);return val
def connect_feedback(path=FEEDBACK):
 c=sqlite3.connect(path,timeout=10)
 c.row_factory=sqlite3.Row
 c.execute('PRAGMA foreign_keys=ON')
 return c
def init_feedback():
 with closing(connect_feedback()) as c,c:
  c.executescript("""CREATE TABLE IF NOT EXISTS feedback(id INTEGER PRIMARY KEY, property_key TEXT NOT NULL, address TEXT NOT NULL, listing_id TEXT, review_id TEXT, rank_at_review INTEGER, group_at_review TEXT, category TEXT NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL, resolved_at TEXT, resolution TEXT); CREATE INDEX IF NOT EXISTS feedback_property ON feedback(property_key,created_at);""")
  EV.init(c);MY.init(c);ES.init(c)
 os.chmod(FEEDBACK,0o600)
def feedback_rows(k=None):
 with closing(connect_feedback()) as c:
  if k is not None:return [dict(x) for x in c.execute('select * from feedback where property_key=? order by id desc',(k,))]
  return [dict(x) for x in c.execute('select * from feedback order by id desc')]
def save_feedback(k,cat,note,r,st):
 if cat not in STATUS or not note.strip() or len(note)>4000:raise ValueError('Choose a category and enter 1–4000 characters of feedback.')
 with closing(connect_feedback()) as c,c:
  return c.execute('insert into feedback(property_key,address,listing_id,review_id,rank_at_review,group_at_review,category,note,created_at) values(?,?,?,?,?,?,?,?,?)',(k,r['a'] if r else 'General website feedback',str(r['id']) if r else None,st['inventory_review_id'],r['rank'] if r else None,r['g'] if r else None,cat,note.strip(),datetime.datetime.now().astimezone().isoformat(timespec='seconds'))).lastrowid
def money(v):return f'${v:,.0f}' if isinstance(v,(int,float)) else 'Not available'
def guide(r):return money(r['lo'])+(' – '+money(r['hi']) if r['hi']!=r['lo'] else '')
def badge(r):return ('H' if r['g']=='House' else 'T')+str(r['rank']) if r['g'] in ('House','Townhouse') else TITLES.get(r['g'],r['g'])
def field(r,l):return next((str(v) for k,v in r['data'] if k==l),'Not available')
def school(r):
 a=r.get('ratings') or [None,None];return ' / '.join(str(x) if x is not None else 'Not available' for x in a)
def nav():
 main=[('/','Home'),('/ai','AI shortlist'),('/buyers','Program ranks'),('/mine','My homes')]
 more=[('/compare','Compare homes'),('/map','Map'),('/changes','Daily changes'),('/market','Market'),('/suburbs','Suburbs'),('/movements','Price changes'),('/listing-map','Price change map'),('/contracts','Property documents'),('/auctions','Auction results'),('/estimates','Our numbers vs sold'),('/inventory','All listings'),('/coverage','Evidence coverage'),('/criteria','Search criteria'),('/schedules','Schedules'),('/database','Database'),('/feedback','Feedback'),('/about','About')]
 a=lambda z:''.join('<a href="'+h+'">'+t+'</a>' for h,t in z)
 return '<nav class="top" aria-label="Main navigation"><a class="brand" href="/">Home Hunter</a><div class="nav-links">'+a(main)+'<details class="more"><summary>More</summary><div>'+a(more)+'</div></details></div><form class="find" action="/buyers" role="search"><input type="search" name="q" aria-label="Find a home by street or suburb" placeholder="Find a street or suburb"><button>Find</button></form></nav>'
def page(title,body):return '<!doctype html><html lang="en-AU"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="#165a4b"><link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/icon-192.png"><script src="/pwa.js" defer></script><title>'+esc(title)+' | Home Hunter</title><link rel="stylesheet" href="/vendor/leaflet.css"><link rel="stylesheet" href="/style.css"></head><body><a class="skip-link" href="#main-content">Skip to main content</a>'+nav()+'<main id="main-content" tabindex="-1">'+P.html_dates(body)+'</main><footer>Private access · No public publishing · Research, not purchase clearance.</footer></body></html>'
def buyers_return(raw):
 # Preserve only internal filter and paging state; never trust a return URL or scheme from a form.
 try:u=urlsplit(raw)
 except ValueError:return '/buyers'
 if u.scheme or u.netloc or u.path!='/buyers':return '/buyers'
 allowed={'q','group','budget','sort','feedback','location','show','page'}
 try:q={k:x[0][:120] for k,x in parse_qs(u.query,max_num_fields=30).items() if k in allowed and x}
 except ValueError:return '/buyers'
 return '/buyers'+('?'+urlencode(q) if q else '')
def propurl(k,back=None):return '/property?'+urlencode({'key':k,**({'back':buyers_return(back)} if back else {})})
def option(v,label,selected):return f'<option value="{esc(v)}"'+(' selected' if v==selected else '')+'>'+esc(label)+'</option>'
def summary_note(r):
 a=r.get('_curated') or {};z=a.get('analysis') or {}
 if r['_current_analysis'] and z:return z['verdict']
 if z:return 'Earlier buyer assessment needs review after a data change.'
 return r.get('warn') or 'Not individually assessed; see current screening reasons.'
def landing(q):
 rr,st=data(); notes=feedback_rows(); per=collections.Counter(x['property_key'] for x in notes if not x['resolved_at'])
 active=[r for r in rr if r['g']!='Under offer'];cnt=collections.Counter(r['g'] for r in rr);query=q.get('q',[''])[0].strip()[:120];group=q.get('group',['ranked'])[0];budget=q.get('budget',[''])[0];sort=q.get('sort',['rank'])[0];has=q.get('feedback',[''])[0]
 if query and 'group' not in q:group='every'  # a search looks at every home, not only the ranked ones
 location=q.get('location',[''])[0]
 sold=SH.records(sys.modules[__name__]);pool=sold if group=='sold' else rr+sold if group=='every' else rr
 filtered=[r for r in pool if (group in('every','sold') or group=='all' and r['g']!='Under offer' or group=='ranked' and r['g'] in ('House','Townhouse') or group=='other' and r['g'] not in ('House','Townhouse','Under offer') or group==r['g']) and (not query or query.casefold() in r['a'].casefold() or query==badge(r)) and (budget not in ('800000','900000','1000000') or isinstance(r['hi'],(int,float)) and r['hi']<=int(budget)) and (not has or per[r['_key']]) and (not location or location=='review' and not r['_exact_location'] or location=='recovered' and bool(r['_location'].get('point')) or location=='street' and r['_location'].get('status')=='STREET_ONLY_MATCH')]
 if sort=='yours':filtered.sort(key=lambda r:(r['prank'] or 10**6,r['a']))
 if sort=='price':filtered.sort(key=lambda r:(r['lo'] or float('inf'),r['a']))
 if sort=='commute':filtered.sort(key=lambda r:(r['trip'] if r['trip'] is not None else float('inf'),r['a']))
 if sort=='reduction':filtered.sort(key=lambda r:(-(r.get('sig') or 0),r['a']))
 show=q.get('show',[''])[0];filtered=[r for r in filtered if ((not show) if r.get('_sold') else G.keep(sys.modules[__name__],r,show))];total=len(filtered)
 try:pg=max(1,min(int(q.get('page',['1'])[0]),(total+23)//24 or 1))
 except ValueError:pg=1
 filtered=filtered[(pg-1)*24:pg*24]
 out=['<div class="heading"><div><h1>'+('Homes matching “'+esc(query)+'”' if query else 'Sold homes' if group=='sold' else 'Ranked homes')+'</h1><p class="muted">'+('Homes from our search that REA now shows as sold, newest sale first, with what we recorded before the sale · ' if group=='sold' else '')+'Captured '+esc(st['current_search_run'][:10])+' · up to $1m · at least 3 bed, 1 bath, 1 car</p></div>'+('<a class="button secondary" href="/buyers?group=ranked">Back to ranked homes</a>' if group=='sold' else '<a class="button secondary shlink" href="/buyers?group=sold">Sold homes ('+str(len(sold))+')</a>')+'</div>'+AI.switch('program')+'<details class="filter-panel"'+(' open' if query or show or budget or sort!='rank' or location or has else '')+'><summary>Filters and sort</summary>'+G.chips(q,show)]
 out.append('<form class="filters" method="get" action="/buyers"><input type="hidden" name="location" value="'+esc(location)+'"><input type="hidden" name="show" value="'+esc(show)+'"><label>Address or suburb<input name="q" placeholder="e.g. Ermington, Bardia" value="'+esc(query)+'"></label><label>Group<select name="group">'+''.join(option(v,l,group) for v,l in [('ranked','All ranked homes'),('every','Every home (sold too)'),('all','All active homes'),('other','Other active homes')]+[(g,TITLES[g]) for g in ORDER]+[('sold','Sold ('+str(len(sold))+')')])+'</select></label><label>Upper asking price<select name="budget">'+''.join(option(v,l,budget) for v,l in [('','Any guide'),('800000','Up to $800k'),('900000','Up to $900k'),('1000000','Up to $1m')])+'</select></label><label>Sort<select name="sort">'+''.join(option(v,l,sort) for v,l in [('rank','Current rank / group'),('yours','Your rank (every home)'),('price','Lowest guide'),('commute','Shortest commute'),('reduction','Most recorded reductions')])+'</select></label><label class="check"><input type="checkbox" name="feedback" value="1"'+(' checked' if has else '')+'> Has open feedback</label><button>Apply filters</button></form></details>')
 back=buyers_return('/buyers?'+urlencode(q,doseq=True))
 out.append('<p class="result-count">'+str(total)+' homes</p><form id="cmp" action="/compare" class="cmpbar"><input type="hidden" name="back" value="'+esc(back)+'"><button>Compare ticked homes</button><span class="muted">Tick two to four homes on this page.</span></form><div class="homes">')
 sold_rows=[r for r in filtered if r.get('_sold')]
 if sold_rows:
  import sold_review as SR
  sold_models=dict(zip((r['_key'] for r in sold_rows),SR.models(sys.modules[__name__],sold_rows)))
 else:sold_models={}
 for r in filtered:out.append(SH.card(sys.modules[__name__],r,sold_models[r['_key']]) if r.get('_sold') else G.card(sys.modules[__name__],r,per[r['_key']],True,back=back))
 out.append('</div>'+G.pages(q,total,pg));return page('Ranked homes',''.join(out))
def note_cards(notes):
 if not notes:return '<p class="muted">No feedback saved yet.</p>'
 return ''.join('<article class="note"><div class="row"><strong>'+esc(n['category'])+'</strong><span class="tag">'+('Resolved' if n['resolved_at'] else 'Open')+'</span></div><p class="muted">'+esc(n['created_at'])+' · #'+str(n['id'])+'</p><p class="pre">'+esc(n['note'])+'</p>'+('<p class="muted">Resolution: '+esc(n['resolution'])+'</p>' if n['resolved_at'] else '')+'</article>' for n in notes)
def form(k,token,action='property'):
 return '<form method="post" action="/feedback" class="feedbackform"><input type="hidden" name="csrf" value="'+esc(token)+'"><input type="hidden" name="key" value="'+esc(k)+'"><input type="hidden" name="return" value="'+action+'"><label>Feedback type<select name="category">'+''.join(option(s,s,'Needs investigation') for s in STATUS)+'</select></label><label>Your observation or correction<textarea name="note" required maxlength="4000" rows="4" placeholder="e.g. Check whether the 550 m² land size is correct, or why crime was flagged."></textarea></label><button>Save feedback</button><p class="muted">Your note is saved with the property identity, current rank and database review. It does not automatically change the ranking.</p></form>'
def photos_panel(r):
 try:return PC.panel(sys.modules[__name__],r)
 except Exception:return ''
def safe_listing(r):
 url=r.get('url') or ''
 return url if urlsplit(url).scheme=='https' and urlsplit(url).hostname in ('www.realestate.com.au','realestate.com.au') else ''
def detail(k,token,saved=False,back="/buyers"):
 rr,st=data();r=next((x for x in rr if x['_key']==k),None) or SH.find(sys.modules[__name__],k)
 if not r:return None
 if r.get('_sold') and not r.get('_report'):return page(r['a'],'<p><a href="/buyers?group=sold">← Back to sold homes</a></p><div class="heading"><div><p class="eyebrow">Sold</p><h1>'+esc(r['a'])+'</h1></div></div>'+SH.panel(sys.modules[__name__],r))
 sold=bool(r.get('_sold'));A=sys.modules[__name__]
 c=r.get('_curated') or {};z=c.get('analysis') or {};audit=r['_audit'];current=r['_current_analysis']
 original=safe_listing(r)
 out=['<p class="backlink"><a href="'+('/buyers?group=sold">← Back to sold homes' if sold else esc(buyers_return(back))+'">← Back to properties')+'</a></p><div class="heading property-heading"><h1>'+esc(r['a'])+'</h1>'+('<a class="button secondary" href="'+esc(original)+'" rel="noopener noreferrer" target="_blank">Original listing ↗</a>' if original else '')+'</div>']
 if saved:out.append('<div class="callout success" role="status">Feedback saved. It is now in the review inbox.</div>')
 if sold:
  out.append(SH.panel(A,r))
 else:
  out.append('<section class="panel property-decision" aria-label="Buyer decision">'+D.render(A,r,detail=True)+D.ratings(A,r,placement='detail',include_your=True)+'</section>')
  out.append('<nav class="property-jumps" aria-label="On this page"><a href="#costs">Costs</a><a href="#location">Commute &amp; schools</a><a href="#contract">Risks &amp; contract</a><a href="#history">Price history</a><a href="#negotiation">Negotiation</a><a href="#program-rating">Program score</a></nav>')
  out.append(MY.panel(A,r)+MY.button(A,r,token)+AI.panel(A,r)+photos_panel(r))
 if not sold and z:
  out.append('<section class="panel"><h2>Buyer assessment</h2><p class="muted">LLM-written review · '+esc(c.get('date'))+(' · written before the sale' if sold else ' · matches current stored report' if current else ' · earlier assessment; current data has changed, re-review required')+'</p>')
  for name,label in [('plus','Pros'),('minus','Cons'),('verdict','My view')]:out.append('<div class="judgment"><strong>'+label+'</strong><p>'+esc(z[name])+'</p></div>')
  out.append('</section>')
 elif not sold:out.append('<section class="panel"><h2>Recommendation status'+(' before the sale' if sold else '')+'</h2><p>'+esc(TITLES.get(r.get('_was') or r['g'],r.get('_was') or r['g']))+'. '+('The AI’s reading of this home is above. The longer written review (pros, cons, my view) was made for some homes only, and this is not one of them. ' if AI.has_read(sys.modules[__name__],r) else 'No AI reading or written review is available for this home yet. ')+esc(r.get('warn'))+'</p></section>')
 if sold:out.append(HM.mini(A,r)+G.S.panel(A,r)+EV.contract(A,r,token,forms=False))
 else:
  out.append('<section class="panel" id="costs"><h2>Recurring costs, not a total</h2><p>'+esc(D.costs_text(r,all_charges=True))+'</p><p class="muted">Stored annual figures only; check their source and whether water or insurance is included in strata. Special levies, maintenance and loan costs are separate. Missing amounts are not $0.</p><p><a href="#facts">See source evidence and ownership assumptions</a></p></section>')
  parts=r.get('_program_parts') or {}
  if r['g'] in ('House','Townhouse'):
   split=' · '.join(str(k).replace('_',' ').capitalize()+' '+f'{n:+g}' for k,n in parts.items() if isinstance(n,(int,float)))
   score='<p>'+esc(badge(r))+' within '+('houses' if r['g']=='House' else 'townhouses')+(' · '+esc(f'{r["_program_score"]:.1f}')+' points' if isinstance(r.get('_program_score'),(int,float)) else '')+'</p>'
  else:split='';score='<p>Not ranked · '+esc(TITLES.get(r['g'],r['g']))+'.</p>'
  out.append('<section class="panel" id="program-rating"><h2>Program rating, independent of AI</h2>'+score+('<p>'+esc(split)+'</p>' if split else '')+'<p class="muted">The program uses stored points, ranked separately for houses and townhouses. An unknown build year adds no deduction. Positions do not certify a home.</p></section>')
  transport=HZ.field(r,'Transport') or 'Property-level route not available'
  legs=re.fullmatch(r'([\d.]+)\s*/\s*([\d.]+) min(.*)',transport)
  if legs:transport=f'{legs[1]} min to Parramatta (AM) · {legs[2]} min return (PM){legs[3]}'
  out.append('<section class="panel" id="location"><h2>Commute &amp; local schools</h2><p>'+esc(transport)+'</p><p>'+esc(D.school(r))+'</p><p class="muted">Planned travel and mapped catchments are not a live trip or an enrollment guarantee.</p></section>'+HM.mini(A,r))
  out.append(G.FV.panel(A,r))
  model_date=esc(NG.D.get('as_of',''))
  intro='<p class="muted"><strong>Program negotiation model</strong>'+(' · calibration '+model_date if model_date else '')+'. Independent of the dated AI assessment; estimates are not instructions to act.</p>'
  if not D.offer_allowed(A,r):model='<details class="model-scenario"><summary>Program negotiation scenario · resolve checks first</summary>'+intro+NG.panel(A,r,token)+'</details>'
  else:model=intro+NG.panel(A,r,token)
  out.append('<div id="negotiation">'+model+'</div>'+ES.panel(A,r)+EV.contract(A,r,token)+OL.panel(A,r)+G.S.panel(A,r))
 h=r['_history'];out.append('<section class="panel visual-panel" id="history"><div class="row"><h2>Asking-price history</h2>'+V.change(h.get('net_pct'))+'</div>'+V.history(h.get('events',[]))+V.legend()+'<details><summary>Recorded price events</summary>'+cc.history_table(h.get('events',[]))+'</details></section>')
 archive_note=('<p class="muted">Context from the archived listing report of '+esc(r.get('_report_date'))+'. It may be from the sale day or later. Only the dated comparison above is counted as prior evidence.</p>' if sold else '')
 out.append('<section class="panel" id="facts"><h2>Property facts</h2>'+archive_note+('' if sold else G.tiles(r))+'<dl class="facts">')
 facts=c.get('facts') if current else None
 if not facts:
  facts=[('Land / recorded area',field(r,'Title & area')),('Build year',r['yr'] or 'Unknown'+(' · '+G.S.age(sys.modules[__name__],r)[0] if G.S.age(sys.modules[__name__],r) else '')),('Parramatta commute',r['tr']),('School academic index (NSW = 100)',school(r)),('School catchments',r.get('sch')),('Crime',field(r,'High-density contours')),('Flood and bushfire',field(r,'Map screening')),('Recent guide reductions',str(r.get('sig') or 0)),('Suburb 3 / 6 / 12 month median', ' / '.join(field(r,'Suburb '+str(n)+' month median trend').split(' · ')[0] for n in (3,6,12))),('Annual fees',field(r,'Annual charges'))]
 fl=HZ.flood(r,EV.rows(sys.modules[__name__],'contract_findings',r['_key']))
 if fl[0]=='unknown':facts=[(l,str(v).replace('Flood: no point intersection','Flood: not confirmed').replace('Flood no point hit','Flood not confirmed')) for l,v in facts]
 facts=list(facts)+[('Flood map',fl[1]+': '+fl[2]+('. Ask the agent for the council planning certificate (section 10.7) before you sign anything' if fl[0]!='clear' else ''))]
 for label,value in facts:out.append('<div><dt>'+esc(label)+'</dt><dd>'+esc(value)+'</dd></div>')
 out.append('</dl><p class="muted">Academic index NSW = 100, not an official letter grade. Map no-hit is not legal or insurance clearance. Reported area for attached homes may not be exclusive land.</p></section>')
 loc=r.get('_location') or {}
 if loc:
  pt=loc.get('point') or {};station=loc.get('station') or {};comm=loc.get('commute') or {};street=loc.get('street_evidence') or {};out.append('<section class="panel"><h2>Address and location verification</h2><p><strong>'+esc(loc.get('status','').replace('_',' ').title())+'</strong> · '+esc(loc.get('scope'))+'</p><p>Official address: '+esc(pt.get('official_address','Not available'))+'</p>'+('<p>Nearest station: '+esc(station.get('station'))+' · '+esc(station.get('straight_km'))+' km straight-line (site level, not walking distance)</p>' if station else '')+('<p>Planned site-level Parramatta journeys (AM / PM): '+esc(comm['value'])+' min · '+esc(comm.get('journey_date'))+' · confirm current itinerary and unit access</p>' if comm.get('value') else '')+('<p>Street sample: '+esc(street.get('sample_count'))+' official points; station sample range '+esc(street.get('sampled_straight_km_range'))+' km, not a property distance</p>' if street else '')+'<p class="muted">Completion, occupancy certificate, legal dwelling identity and whole-site checks remain separate.</p></section>')
 if loc.get('site_hazards'):
  out.append('<section class="panel"><h2>Development site map screening</h2>'+''.join('<p><strong>'+esc(field.title())+':</strong> '+esc(sum(x['code']=='N' for x in hs['points']))+' no point intersection · '+esc(sum(x['code']=='H' for x in hs['points']))+' mapped hit · '+esc(sum(x['code']=='R' for x in hs['points']))+' unavailable. '+esc(hs['scope'])+'</p>' for field,hs in loc['site_hazards'].items())+'</section>')
 out.append('<section class="panel"><h2>Independent review &amp; checks</h2><p><strong>'+esc(audit.get('verdict','Not available').replace('_',' ').title())+'</strong></p>')
 for item in audit.get('review',[])+audit.get('hard',[]):out.append('<p>'+esc(item)+'</p>')
 for label in ('Current decision','Property-specific hold','Flood separate document / other evidence','Bushfire separate document / other evidence','Other mapped layers','Annual charges'):
  for key,value in r['data']:
   if key==label:out.append('<p><strong>'+esc(label)+':</strong> '+esc(value)+'</p>')
 out.append('<details><summary>Source evidence and additional checks</summary><dl class="facts evidence">')
 for label,value in r['data']:
  out.append('<div><dt>'+esc(label)+'</dt><dd>'+esc(value)+'</dd></div>')
 out.append('</dl></details></section><section class="panel" id="feedback"><h2>'+('Saved feedback' if sold else 'Tell us what needs fixing')+'</h2>'+('' if sold else form(k,token)+'<h3>Saved feedback</h3>')+note_cards(feedback_rows(k))+'</section>')
 return page(r['a'],''.join(out))
def inbox(token,saved=False):
 notes=feedback_rows();rr,st=data();keys={r['_key'] for r in rr}
 out=['<div class="heading"><div><p class="eyebrow">Owner review queue</p><h1>Feedback inbox</h1><p class="muted">Open notes are available for future assistant review. Nothing here changes canonical rankings.</p></div></div>']
 if saved:out.append('<div class="callout success">Feedback saved.</div>')
 out.append('<section class="panel"><h2>General website suggestion</h2>'+form('__general__',token,'inbox')+'</section><h2>All feedback ('+str(len(notes))+')</h2>')
 for n in notes:
  out.append('<section class="panel"><h3>'+('<a href="'+esc(propurl(n['property_key']))+'">'+esc(n['address'])+'</a>' if n['property_key'] in keys else esc(n['address']))+'</h3>'+note_cards([n])+'</section>')
 if not notes:out.append('<p class="muted">No suggestions yet.</p>')
 return page('Feedback inbox',''.join(out))
TOKEN=secrets.token_urlsafe(32)
class Handler(BaseHTTPRequestHandler):
 server_version='LocalBuyer/1'
 def hosts(self):return tuple(f'{h}:{self.server.server_port}' for h in ('127.0.0.1','localhost'))
 def remote_host(self):return os.environ.get('HOME_HUNTER_TAILSCALE_HOST',MOBILE_ACCESS.get('host',''))
 def remote_request(self):
  host=self.remote_host()
  return bool(host and self.headers.get('Host','') in (host,host+':443'))
 def allowed(self):
  if self.headers.get('Host','') in self.hosts():return True
  if not self.remote_request():return False
  # Serve removes spoofed headers; backend stays loopback-only.
  login=self.headers.get('Tailscale-User-Login','')
  return bool(login and login in os.environ.get('HOME_HUNTER_TAILSCALE_LOGINS',','.join(MOBILE_ACCESS.get('logins',[]))).split(','))
 def allowed_origin(self,origin):
  if self.remote_request():return origin=='https://'+self.remote_host()
  return not origin or origin in tuple('http://'+h for h in self.hosts())
 def send(self,code,body,typ='text/html; charset=utf-8'):
  b=body.encode() if isinstance(body,str) else body;self.send_response(code);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','same-origin');self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data: https://maps.six.nsw.gov.au; form-action 'self'; manifest-src 'self'; worker-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'");self.end_headers();self.wfile.write(b)
 def do_GET(self):
  if not self.allowed():return self.send(403,'Invalid local host','text/plain')
  u=urlsplit(self.path);q=parse_qs(u.query)
  try:
   if u.path=='/listing-map.js':return self.send(200,(HERE/'listing-map.js').read_bytes(),'application/javascript; charset=utf-8')
   if u.path=='/suburb-map.js':return self.send(200,(HERE/'suburb-map.js').read_bytes(),'application/javascript; charset=utf-8')
   assets={'/manifest.webmanifest':'application/manifest+json','/pwa.js':'application/javascript; charset=utf-8','/sw.js':'application/javascript; charset=utf-8','/icon-192.png':'image/png','/icon-512.png':'image/png'}
   if u.path in assets:return self.send(200,(HERE/u.path[1:]).read_bytes(),assets[u.path])
   if u.path=='/style.css':return self.send(200,(HERE/'style.css').read_bytes(),'text/css; charset=utf-8')
   if u.path=='/health':
    rr,st=data();return self.send(200,json.dumps({'ok':True,'inventory':st['current_search_run'],'active':sum(r['g']!='Under offer' for r in rr),'total':len(rr),'ranked':sum(r['g'] in ('House','Townhouse') for r in rr),'written_current':sum(bool(r['_current_analysis'] and (r.get('_curated') or {}).get('analysis')) for r in rr),'feedback':len(feedback_rows())}),'application/json')
   if u.path=='/buyers' or (u.path=='/' and q):return self.send(200,landing(q))
   if u.path=='/contracts':return self.send(200,CW.page(sys.modules[__name__],TOKEN))
   if u.path=='/contract-pdf':
    d=CW.C.get(int(q.get('id',['0'])[0]));p=CW.C.path_for(d)
    return self.send(200,p.read_bytes(),'application/pdf') if p else self.send(404,'PDF not found','text/plain')
   if u.path=='/property':
    res=detail(q.get('key',[''])[0],TOKEN,'saved' in q,q.get('back',['/buyers'])[0]);return self.send(200 if res else 404,res or page('Not found','<h1>Property not found</h1>'))
   if u.path=='/map':return self.send(200,HM.render(sys.modules[__name__],q))
   if u.path in ('/vendor/leaflet.js','/vendor/leaflet.css','/real-map.js'):return self.send(200,(HERE/u.path[1:]).read_bytes(),('text/css' if u.path.endswith('.css') else 'application/javascript')+'; charset=utf-8')
   if u.path=='/ai':
    res=AI.page(sys.modules[__name__],TOKEN,q.get('run',[None])[0],register=q.get('view',[''])[0]=='register');return self.send(200 if res else 404,res or page('Not found','<h1>Report not found</h1>'))
   if u.path=='/estimates':return self.send(200,ES.page(sys.modules[__name__]))
   if u.path=='/changes':
    import dailychanges as DC
    return self.send(200,DC.page(sys.modules[__name__],q))
   if u.path=='/mine':return self.send(200,MY.page(sys.modules[__name__]))
   if u.path=='/compare':return self.send(200,G.S.compare(sys.modules[__name__],q))
   if u.path=='/auctions':return self.send(200,EV.page(sys.modules[__name__]))
   if u.path=='/feedback':return self.send(200,inbox(TOKEN,'saved' in q))
   if u.path=='/about':return self.send(200,page('About','<h1>About Home Hunter</h1><section class="panel"><p>See the latest listing capture on Home and the dated independent review on AI shortlist. The AI rating combines a shortlist and earlier verdicts. The Program rating uses separate scoring, with houses and townhouses ranked separately. Your rank is a secondary preference order. Neither rating clears a listing, legal or safety check.</p><p><a href="/ai">AI review method and dates</a> · <a href="/coverage">Evidence and source coverage</a></p><p>Older written assessments stay dated and flag changed evidence. Owner feedback is stored separately and never applied automatically. Access is private. No public service or external tracking.</p></section>'))
   res=cc.dispatch(u.path,q,TOKEN)
   if res is not None:return self.send(200,res)
   self.send(404,page('Not found','<h1>Not found</h1>'))
  except Exception as e:self.log_error('%s',type(e).__name__);self.send(503,page('Data temporarily unavailable','<h1>Data temporarily unavailable</h1><p>Current report and database may be refreshing. Please reload after the next successful publication.</p>'))
 def do_POST(self):
  if not self.allowed() or self.path not in ('/feedback','/auction-result','/contract-finding','/ai-run','/follow','/criteria-change','/schedule-change','/contract-upload'):return self.send(403,'Forbidden','text/plain')  # 16 Dec 2026: the two Save forms were missing here, so every save got Forbidden
  origin=self.headers.get('Origin')
  # 16 Dec 2026: pages used Referrer-Policy no-referrer, so browsers sent "Origin: null" on every form and all posts got 403. Policy is now same-origin; log any refused origin.
  if not self.allowed_origin(origin):self.log_error('refused post origin %r host %r',(origin or '')[:120],self.headers.get('Host','')[:120]);return self.send(403,'Forbidden','text/plain')
  try:
   if self.path=='/contract-upload':
    loc=CW.upload(sys.modules[__name__],self,TOKEN);self.send_response(303);self.send_header('Location',loc);self.end_headers();return
   n=int(self.headers.get('Content-Length','0'))
   if n<=0 or n>20000:raise ValueError('Invalid feedback size')
   if not self.headers.get('Content-Type','').startswith('application/x-www-form-urlencoded'):raise ValueError('Invalid content type')
   p=parse_qs(self.rfile.read(n).decode());v=lambda k:p.get(k,[''])[0]
   if not secrets.compare_digest(v('csrf'),TOKEN):return self.send(403,'Invalid form token','text/plain')
   if self.path=='/ai-run':
    if not AI.RV.running():AI.RV.start('asked')
    self.send_response(303);self.send_header('Location','/ai');self.end_headers();return
   if self.path=='/criteria-change':
    try:
     if os.environ.get('HOME_HUNTER_READ_ONLY')=='1':raise ValueError('This copy is read-only. Change the search criteria on the main site.')
     msg=cc.CP.C.save(cc.CP.form_values(p),v('digest'),v('confirm'));return self.send(200,cc.CP.render(cc,TOKEN,msg))
    except (ValueError,RuntimeError,OSError) as e:return self.send(400,page('Criteria not changed','<h1>Search criteria not saved</h1><p>'+esc(e)+'</p><p><a href="/criteria">Return to criteria</a></p>'))
   if self.path=='/schedule-change':
    try:msg=cc.scheduler.apply(v('job'),v('time'),p.get('day',[]),v('digest'),v('confirm'));return self.send(200,cc.schedules(TOKEN,msg))
    except (ValueError,RuntimeError,OSError) as e:return self.send(400,page('Schedule not changed','<h1>Schedule change not completed</h1><p>'+esc(e)+'</p><p><a href="/schedules">Return to schedules</a></p>'))
   k=v('key');rr,st=data();r=next((x for x in rr if x['_key']==k),None)
   if not r and k!='__general__':raise ValueError('Property not found')
   if self.path=='/follow':
    if not r:raise ValueError('Property not found')
    MY.follow(sys.modules[__name__],r,v('on')=='1');self.send_response(303);self.send_header('Location',propurl(k));self.end_headers();return
   if self.path in ('/auction-result','/contract-finding'):
    if not r:raise ValueError('Property not found')
    if self.path=='/auction-result':EV.add_auction(sys.modules[__name__],r,v('day'),v('outcome'),v('source'),v('url'),v('note'))
    else:EV.add_finding(sys.modules[__name__],r,v('topic'),v('level'),v('pages'),v('finding'),v('wording'),v('document'))
    self.send_response(303);self.send_header('Location',propurl(k)+('#negotiate' if self.path=='/auction-result' else '#contract'));self.end_headers();return
   save_feedback(k,v('category'),v('note'),r,st)
   loc='/feedback?saved=1' if k=='__general__' or v('return')=='inbox' else propurl(k)+'&saved=1#feedback'
   self.send_response(303);self.send_header('Location',loc);self.end_headers()
  except ValueError as e:self.send(400,page('Feedback not saved','<h1>Feedback not saved</h1><p>'+esc(e)+'</p><p><a href="/">Return to properties</a></p>'))
  except Exception:self.send(500,page('Feedback not saved','<h1>Feedback not saved</h1><p>Database error. Please retry.</p>'))
def main():
 p=argparse.ArgumentParser();p.add_argument('--init-analysis',action='store_true');p.add_argument('--port',type=int,default=8792);p.add_argument('--list-feedback',action='store_true');p.add_argument('--resolve',type=int);p.add_argument('--resolution');a=p.parse_args()
 if a.init_analysis:initialise_analysis();return
 init_feedback()
 if a.list_feedback:print(json.dumps(feedback_rows(),indent=2,ensure_ascii=False));return
 if a.resolve is not None:
  if not a.resolution or not a.resolution.strip():p.error('--resolution required')
  with closing(connect_feedback()) as c,c:
   n=c.execute('update feedback set resolved_at=?, resolution=? where id=? and resolved_at is null',(datetime.datetime.now().astimezone().isoformat(timespec='seconds'),a.resolution.strip(),a.resolve)).rowcount
  print('resolved',n);return
 if os.environ.get('AI_AUTO')=='1':threading.Thread(target=AI.RV.watch,daemon=True).start()
 rr,st=data();print('Ready:',len(rr),'properties',flush=True)
 threading.Thread(target=ES.keeper,args=(sys.modules[__name__],),daemon=True).start()
 ThreadingHTTPServer(('127.0.0.1',a.port),Handler).serve_forever()
if __name__=='__main__':main()
