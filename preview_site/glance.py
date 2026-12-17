"""At-a-glance buyer visuals. Presentation only: reads existing fields, never changes ranks."""
import html, re
from urllib.parse import urlencode
import visuals as V
import sold as S
import fair_value as FV
import negotiate as NG
import hazard as HZ
import evidence as EV
import control_centre as cc
def E(x):return html.escape(str(x if x is not None else ''),quote=True)
def field(r,label):return next((str(v) for k,v in r['data'] if k==label),'')
WORDS={'good':'Good','ok':'Fair','bad':'Weak','none':'Unknown'}
SAY={'Price':{'good':'On goal','ok':'Near goal','bad':'Over goal'},'Travel':{'good':'Short','ok':'Medium','bad':'Long'},'Crime':{'good':'Lower','ok':'Mixed','bad':'Higher'},'Schools':{'good':'Above avg','ok':'Near avg','bad':'Below avg'},'Built':{'good':'1996 or newer','bad':'Older'},'Flood':{'good':'Map clear','bad':'Warning','none':'Ask council'}}
_GAP=None
def school_gap(r):
 """Why a home has no school zone: from the 16 Dec NSW address register check (reports/school_street_probe_20261216.json)."""
 global _GAP
 if _GAP is None:
  import json,pathlib
  f=pathlib.Path(__file__).resolve().parent.parent/'reports/school_street_probe_20261216.json'
  try:_GAP={x['address']:x['result'] for x in json.loads(f.read_text())}
  except (OSError,ValueError):_GAP={}
 why=_GAP.get(r.get('a'))
 if why=='POINTS_SPLIT_ACROSS_CATCHMENTS':return 'sits on a school zone border · ask the agent which zone'
 if why in ('NO_RECORD_FOR_BUILDING_NUMBER','SOURCE_ERROR','UNPARSED'):return 'address not in the NSW address register yet · zone not checked'
 return 'school zone not found'
def word(n,l):return SAY.get(n,{}).get(l,WORDS[l])
def short(v):
 if not isinstance(v,(int,float)):return '–'
 return f'${v/1e6:.2f}m' if v>=1e6 else f'${v/1000:,.0f}k'
def span(r):
 lo,hi=r['lo'],r['hi']
 return short(lo)+('–'+short(hi) if hi and hi!=lo else '')
def crime(r):
 m=re.match(r'At point (.*?) · within 200 m (.*?) · suburb vs NSW ([+-]?[\d.]+)%',field(r,'High-density contours'))
 if not m:return None
 # Hotspots at the home and within 200 m. None means that check is unknown.
 at=None if m[1]=='unknown' else [] if m[1]=='none' else m[1].split(', ')
 near=None if m[2]=='unknown' else [] if m[2]=='none' else [x for x,d in re.findall(r'([A-Z]\w+) ([\d.]+) m',m[2]) if x not in (at or [])]
 return at,near,float(m[3])
def mark(n,l,d):
 if n=='Value':return d.split(' | ')[-1]
 if n=='Schools' and l=='none':return d.split(' · ')[0]
 return d.split(' · ')[0] if n=='Built' and 'predicted' in d else word(n,l)
def signals(r):
 """(name, level, big value, small detail). Level bands are display bands, not safety or value findings."""
 out=[];hi=r['hi'] or r['lo']
 if hi:out.append(('Price','good' if hi<=800000 else 'ok' if hi<=900000 else 'bad',short(hi),'within $800k goal' if hi<=800000 else short(hi-800000)+' over $800k goal'))
 else:out.append(('Price','none','–','no guide'))
 t=r['trip'];out.append(('Travel','none','–','not available') if t is None else ('Travel','good' if t<=45 else 'ok' if t<=60 else 'bad',f'{t:.0f} min','to Parramatta, slower way'))
 c=crime(r)
 if not c:out.append(('Crime','none','–','not checked'))
 else:
  at,near,s=c;lev='bad' if at or s>=100 else 'ok' if near or (s>0 and at is not None) else 'none' if at is None or near is None else 'good'
  big=f'{abs(s):.0f}% '+('above NSW' if s>0 else 'below NSW')
  out.append(('Crime',lev,big,('hotspot at home' if at else 'hotspot within 200 m' if near else 'suburb only, street not checked' if at is None else 'none at home, nearby not checked' if near is None else 'no hotspot within 200 m')))
 known=[x for x in (r.get('ratings') or []) if x is not None]
 if not known:
  f=r.get('school_fallback') or {};z=((f.get('primary') or f.get('secondary') or [None]))[0]
  out.append(('Schools','none','Not rated',f"background {z['value']:.0f} · {z['name'].replace(' Public School',' PS')} · average 1000") if z else ('Schools','none','–',school_gap(r)))
 else:
  a=sum(known)/len(known);out.append(('Schools','good' if a>=100 else 'ok' if a>=94 else 'bad',f'{a:.0f}','NSW average = 100'+(' · '+r['_schoolnote'] if r.get('_schoolnote') else ' · 1 of 2 scored' if len(known)==1 else '')))
 y=r.get('yr');p=None if y else S.age(cc.A,r);out.append(('Built','none','Unknown',' · '.join(p) if p else 'ask the agent') if not y else ('Built','good' if int(y)>=1996 else 'bad',str(y),'reported, not certified'))
 a,b,d=HZ.flood(r,EV.rows(cc.A,'contract_findings',r['_key']));out.append(('Flood',{'hit':'bad','clear':'good'}.get(a,'none'),b,d))
 v=FV.signal(cc.A,r);out.insert(1,(v[0],v[1],v[2],v[3]+' | '+v[4]));return out
def alerts(r,A=None):
 w=(r.get('warn') or '').lower();out=[r['_agenote']] if r.get('_agenote') else []
 if A is not None:
  import seller as SL
  d=SL.deadline(A,r)
  if d:out.insert(0,d)
 if 'leased' in w or 'tenanted' in w:out.append('Has a tenant')
 h=HZ.holds(r)
 if 'bushfire' in h:out.append('Bushfire-prone land')
 if 'mapping' in h:out.append('Flood and bushfire not checked')
 return out
def rows(r):
 return '<ul class="signals">'+''.join(f'<li class="sig {l}"><i aria-hidden="true"></i><span>{E(n)}</span><strong>{E(b)}</strong><em>{E(mark(n,l,d))}</em></li>' for n,l,b,d in signals(r))+'</ul>'
def tiles(r):
 return '<div class="glance">'+''.join(f'<div class="tile {l}"><span>{E(n)}</span><strong>{E(b)}</strong><small>{E(d.split(' · ')[-1] if 'predicted' in d else d.split(' | ')[0])}</small><em>{E(mark(n,l,d))}</em></div>' for n,l,b,d in signals(r))+'</div>'
def key():return '<p class="sigkey"><span class="sig good"><i></i>Good</span><span class="sig ok"><i></i>Fair</span><span class="sig bad"><i></i>Weak</span><span class="sig none"><i></i>Unknown</span></p>'
def where(r):
 street,_,suburb=r['a'].rpartition(', ');return (street or r['a']).title() if street.isupper() else (street or r['a']),suburb
def verdict(r):
 z=(r.get('_curated') or {}).get('analysis') or {}
 return z.get('verdict','') if r.get('_current_analysis') else ''
def holdflag(A,r,link):
 """On hold is our own warning, never the seller's. Name what it is about so the card says it without a click."""
 t=[]
 for x in EV.rows(A,'contract_findings',r['_key']):
  if x['level']=='hold' and x['topic'] not in t:t.append(x['topic'])
 if not t:t=[n.capitalize() for n in ('flood','bushfire') if n in HZ.holds(r)]
 about=(' about '+', '.join(E(x).lower() for x in t[:4])) if t else ''
 return '<p class="flag">On hold is our own warning, not the seller’s: still for sale, but our checks found points'+about+' to clear before any offer. <a href="'+link+'#hold">See why</a></p>'
def rankbox(A,r):
 """The program's rank box on a card: says which rank it is. Groups that are not a rank (On hold, Older ...) stay as a plain label."""
 import ai_rank as AI
 return AI.box(A.badge(r),'Program’s rank') if r['g'] in('House','Townhouse') else '<span class="rank">'+E(A.badge(r))+'</span>'
def progword(A,r):
 """The program's rank in words: 'Program’s rank H12', or 'No program’s rank (on hold)' for groups that are not a rank."""
 return 'Program’s rank '+A.badge(r) if r['g'] in('House','Townhouse') else 'No program’s rank ('+A.badge(r).lower()+')'
def ranks(A,r,skip=('program',)):
 """Your rank, AI rank and program's rank in one line, each named (owner, 17 Dec 2026: "I need both AI rank and program rank").
 skip leaves out the one already shown in the rank box beside it: 'your', 'ai' or 'program'."""
 import ai_rank as AI
 return ' · '.join(x for k,x in(('your',A.PR.word(r) if r.get('prank') else ''),('ai',AI.airank(A,r)),('program',progword(A,r))) if x and k not in skip)
def card(A,r,notes=0,pick=False,label=None,say=None,kind='AI rank'):
 import ai_rank as AI
 link=E(A.propurl(r['_key']));street,sub=where(r);p=r['_history'].get('net_pct');b=[x if x is not None else '–' for x in r['b']]+['–']*3
 cut=f'<span class="cut">↓ {p:.0f}% cut</span>' if isinstance(p,(int,float)) and p>=.5 else f'<span class="cut up">↑ {-p:.0f}%</span>' if isinstance(p,(int,float)) and p<=-.5 else ''
 rk=ranks(A,r,skip=(('ai',) if kind=='AI rank' else ('your',) if kind=='Your rank' else ()) if label is not None else ('program',) if r['g'] in('House','Townhouse') else ())
 return ('<article class="home"><header>'+(AI.box(label,kind) if label is not None else rankbox(A,r))+'<div><h2><a href="'+link+'">'+E(sub or street)+'</a></h2><p>'+E(street if sub else '')+'</p></div></header>'
  '<div class="money"><strong>'+E(span(r))+'</strong>'+cut+'</div>'+('<p class="prank">'+E(rk)+'</p>' if rk else '')+'<p class="beds"><b>'+E(b[0])+'</b> bed <b>'+E(b[1])+'</b> bath <b>'+E(b[2])+'</b> car <span>'+E(str(r.get('t') or '').title())+'</span></p>'
  +NG.line(A,r)+S.line(A,r)+rows(r)+(holdflag(A,r,link) if r['g']=='Hold' else '')+''.join('<p class="flag">'+E(a)+'</p>' for a in alerts(r,A))+(f'<p class="flag note">{notes} open note{"s" if notes>1 else ""}</p>' if notes else '')
  +('<p class="say">'+E(say or verdict(r))+'</p>' if say or verdict(r) else '')+('<label class="pick"><input type="checkbox" name="key" form="cmp" value="'+E(r['_key'])+'"> Compare</label>' if pick else '')+'</article>')
def scatter(A,rr):
 pts=[r for r in rr if r['g'] in('House','Townhouse') and r['trip'] is not None and r['hi']]
 W,H,L,R,T,B=860,400,62,18,18,46;x0,x1,y0,y1=600000,1010000,10,92
 X=lambda v:L+(W-L-R)*(min(max(v,x0),x1)-x0)/(x1-x0);Y=lambda v:T+(H-T-B)*(min(max(v,y0),y1)-y0)/(y1-y0)
 o=[f'<svg class="scatter" viewBox="0 0 {W} {H}" role="img" aria-label="Ranked homes by upper guide price and travel time, coloured by crime level"><rect class="sweet" x="{X(x0)}" y="{Y(y0)}" width="{X(800000)-X(x0):.1f}" height="{Y(45)-Y(y0):.1f}"/><text class="sweet-label" x="{X(x0)+10}" y="{Y(y0)+19}">Within $800k and 45 min</text>']
 for v in range(600000,1000001,100000):o.append(f'<line class="gridline" x1="{X(v):.1f}" x2="{X(v):.1f}" y1="{T}" y2="{H-B}"/><text class="axis" x="{X(v):.1f}" y="{H-B+18}" text-anchor="middle">{E("$1m" if v==1000000 else short(v))}</text>')
 for v in(15,30,45,60,75,90):o.append(f'<line class="gridline" x1="{L}" x2="{W-R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}"/><text class="axis" x="{L-8}" y="{Y(v)+4:.1f}" text-anchor="end">{v} min</text>')
 for r in pts:
  l=next(s[1] for s in signals(r) if s[0]=='Crime');cx,cy=X(r['hi']),Y(r['trip'])
  shape=f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6.5"/>' if r['g']=='House' else f'<rect x="{cx-5.5:.1f}" y="{cy-5.5:.1f}" width="11" height="11" rx="2"/>'
  o.append(f'<a class="pt {l}" href="{E(A.propurl(r["_key"]))}">{shape}<title>{E(("Program’s rank " if r["g"] in("House","Townhouse") else "")+A.badge(r)+" · "+r["a"]+" · "+span(r)+" · "+str(round(r["trip"]))+" min")}</title></a>')
 o.append(f'<text class="axis" x="{(L+W-R)/2}" y="{H-6}" text-anchor="middle">Upper asking price</text></svg>')
 return ''.join(o),len(pts)
def rankrow(A,r):
 """One short row for the phone home page: program's rank box, home, price, beds, Your rank and AI rank."""
 street,sub=where(r);b=[x if x is not None else '–' for x in r['b']]+['–']*3
 return ('<div class="airow">'+rankbox(A,r)+'<p><a href="'+E(A.propurl(r['_key']))+'"><strong>'+E(street)+(', '+E(sub) if sub else '')+'</strong></a> · '+E(span(r))
  +'<br><small>'+E(f'{b[0]} bed {b[1]} bath {b[2]} car · {str(r.get("t") or "").title()}')+(lambda x:' · '+E(x) if x else '')(ranks(A,r,skip=('program',) if r['g'] in('House','Townhouse') else ()))+'</small></p></div>')
def home(A):
 """Phone-first order (review 2, 17 Dec): today's change tiles, today's top 3 AI picks, warnings on homes he follows, his homes
 in short rows, the program's rankings in short rows, then the counts, charts and the price and travel map."""
 import ai_rank as AI,mine as MY
 rr,st=A.data();top=lambda g,n:sorted([r for r in rr if r['g']==g],key=lambda r:r['rank'])[:n]
 R=[r for r in rr if r['g'] in('House','Townhouse')];sig=lambda r,n:next(s[1] for s in signals(r) if s[0]==n)
 q=lambda **k:'/buyers?'+urlencode(k)
 counts=[(len(R),'homes ranked for you','/buyers',''),(sum((r['hi'] or 9e9)<=800000 for r in R),'within your $800k goal',q(budget=800000),'good'),(sum(r['trip'] is not None and r['trip']<=45 for r in R),'within 45 min of Parramatta',q(show='close'),'good'),(sum(sig(r,'Crime')=='good' for r in R),'in lower-crime spots',q(show='safe'),'good'),(sum((r['_history'].get('net_pct') or 0)>=.5 for r in R),'with a price cut',q(show='cut'),'good')]
 import dailychanges as DC
 dtop,drest=DC.parts(A)
 b='<div class="heading"><div><h1>Homes to look at first</h1><p class="muted">Listings captured '+E(st['current_search_run'][:10])+'. </p></div><a class="button" href="/buyers">See all ranked homes</a></div>'
 b+=dtop+AI.toprows(A)+MY.warnings(A)+MY.rows(A)
 b+=('<section class="panel" id="progtop"><h2>Program’s rankings</h2><p class="muted">The program’s points, by group. Your rank and AI rank are shown beside each home.</p>'
  '<h3>Top houses</h3>'+''.join(rankrow(A,r) for r in top('House',3))+'<h3>Top townhouses</h3>'+''.join(rankrow(A,r) for r in top('Townhouse',3))+'<p><a href="/buyers">See all ranked homes</a></p></section>')
 b+='<h2 class="lane" id="details">More detail</h2><div class="counts">'+''.join(f'<a href="{E(h)}" class="{c}"><strong>{n}</strong><span>{E(l)}</span></a>' for n,l,h,c in counts)+'</div>'
 b+=drest
 svg,n=scatter(A,rr)
 b+='<section class="panel"><h2>Which homes are cheaper and closer?</h2><p class="muted">Top left is best. Circles are houses, squares are townhouses. Colour shows crime level. Select a mark to open the home.</p><div class="scatter-wrap">'+svg+'</div>'+key()+'<p class="muted">'+str(n)+' ranked homes shown.</p></section>'
 return A.page('Home',b)
SHOW=[('','All'),('safe','Lower crime'),('close','Under 45 min'),('cut','Price cut'),('school','Better schools'),('sold','Asking below last sale'),('value','Looks underpriced')]
def keep(A,r,show):
 if show=='sold':
  g=S.gain(A,r);return g is not None and g<=-.5
 s={x[0]:x[1] for x in signals(r)}
 return {'safe':s['Crime']=='good','close':s['Travel']=='good','cut':(r['_history'].get('net_pct') or 0)>=.5,'school':s['Schools']=='good','value':s['Value']=='good'}.get(show,True)
def chips(q,show):
 base={k:v[0] for k,v in q.items() if k not in('show','page') and v[0]}
 return '<div class="chips">'+''.join('<a'+(' class="on" aria-current="true"' if v==show else '')+' href="/buyers?'+E(urlencode({**base,**({'show':v} if v else {})}))+'">'+l+'</a>' for v,l in SHOW)+'</div>'
def pages(q,n,p,size=24):
 last=max(1,(n+size-1)//size);base={k:v[0] for k,v in q.items() if k!='page' and v[0]}
 a=lambda i,t:'<a class="button secondary" href="/buyers?'+E(urlencode({**base,'page':i}))+'">'+t+'</a>'
 return '<div class="pager">'+(a(p-1,'Previous') if p>1 else '<span></span>')+f'<span>Page {p} of {last}</span>'+(a(p+1,'Next') if p<last else '<span></span>')+'</div>' if last>1 else ''
