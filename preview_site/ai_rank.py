"""AI recommended order, kept beside the program's rank. Read only: the opinion is a dated file (ai_picks.json), no AI service is called.
See AI_RANKING.md for how to make a new one."""
import json
from html import escape
import ai_packets as P
from ownership_budget_scenarios import duty
from pathlib import Path
E=lambda x:escape(str(x if x is not None else ''),quote=True);FILE=Path(__file__).with_name('ai_picks.json')
def load():
 try:return json.loads(FILE.read_text())
 except (OSError,ValueError):return {'picks':[],'near':[]}
def state(p,r):
 if not r or not r['active'] or r['g']=='Under offer':return 'gone'
 return 'same' if P.digest(r)==p['digest'] else 'changed'
SAY={'gone':'No longer for sale in the latest search.','changed':'The price or a main fact has changed since the AI read this home. It needs a new look.'}
def picks(A):
 """[(AI place, pick, row or None, state)], in the AI's order; a place is never reused when a home sells."""
 by={r['_key']:r for r in A.data()[0]};return [(i,p,by.get(p['key']),state(p,by.get(p['key']))) for i,p in enumerate(load()['picks'],1)]
def tax(r):
 lo,hi=[duty(int(v))['conditional_first_home_aud'] for v in (r['lo'] or r['hi'],r['hi'] or r['lo'])];k=lambda v:f'${round(v,-3):,.0f}'
 return 'No stamp duty at this price, if you qualify as a first-home buyer' if hi<1 else 'Stamp duty about '+(k(hi) if round(lo,-3)==round(hi,-3) else ('$0' if lo<1 else k(lo))+' to '+k(hi))+', if you qualify as a first-home buyer'
def program(A,r):return 'Program’s rank: '+(A.badge(r) if r['g'] in('House','Townhouse') else 'not ranked ('+A.badge(r).lower()+')')
def reasons(p):return '<dl class="aiwhy"><dt>Why</dt><dd>'+E(p['why'])+'</dd><dt>Main worry</dt><dd>'+E(p['worry'])+'</dd><dt>Check first</dt><dd>'+E(p['check'])+'</dd></dl>'
def switch(on):return '<div class="chips" role="group" aria-label="Choose a ranking">'+''.join('<a'+(' class="on" aria-current="true"' if k==on else '')+f' href="{h}">{t}</a>' for k,h,t in(('ai','/ai','AI recommended'),('program','/buyers','Program’s rank')))+'</div>'
def full(A,i,p,r,s):
 import glance as G
 if s=='gone':return f'<article class="home ai gone"><header><span class="rank">{i}</span><div><h2>{E(p["address"])}</h2><p>{SAY[s]}</p></div></header></article>'
 street,sub=G.where(r);b=r['b']
 return (f'<article class="home ai"><header><span class="rank">{i}</span><div><h2><a href="{E(A.propurl(r["_key"]))}">{E(street)}, {E(sub)}</a></h2><p>{E(p["fit"])} fit · {E(program(A,r))}</p></div></header>'
  f'<div class="money"><strong>{E(G.span(r))}</strong></div><p class="beds"><b>{E(b[0])}</b> bed <b>{E(b[1])}</b> bath <b>{E(b[2])}</b> car <span>{E(r["t"].title())}</span></p><p class="tax">{E(tax(r))}</p>'
  +G.NG.line(A,r)+(f'<p class="flag">{SAY[s]}</p>' if s=='changed' else '')+reasons(p)+'</article>')
def page(A):
 d=load();X=picks(A)
 if not X:return A.page('AI recommended',switch('ai')+'<h1>AI recommended</h1><p>No AI review has been saved yet.</p>')
 by={r['_key']:r for r in A.data()[0]};old=sum(s!='same' for *_,s in X)
 b=switch('ai')+'<div class="heading"><div><h1>AI recommended for you</h1><p class="muted">Written by AI ('+E(d['by'])+') on '+E(d['made_on'])+' from listings captured '+E(d['listings_as_of'])+'.</p></div></div>'
 b+='<section class="panel"><p><strong>Judged for:</strong> '+E(d['buyer'])+'</p><p>The AI read the stored facts for '+E(d['homes_read'])+' homes up to $1m without seeing the program’s points, then read the adverts of the '+E(d['adverts_read'])+' most promising. The program adds up fixed points. The AI weighs everything together and explains why.</p><p class="muted">It is an opinion, not a fact check. It has not seen the homes. It does not update by itself after a new search.</p>'+(f'<p class="flag">{old} of {len(X)} picks have changed or sold since this review.</p>' if old else '')+'</section>'
 b+='<div class="ailist">'+''.join(full(A,*x) for x in X)+'</div>'
 n=[(p,by.get(p['key'])) for p in d['near']]
 b+='<section class="panel"><h2>Looked at closely, not picked</h2>'+''.join('<p>'+('<a href="'+E(A.propurl(r['_key']))+'"><strong>'+E(p['address'])+'</strong></a> · '+E(program(A,r)) if r else '<strong>'+E(p['address'])+'</strong>')+'<br>'+E(p['why'])+('<br><span class="flag">'+SAY[state(p,r)]+'</span>' if state(p,r)!='same' else '')+'</p>' for p,r in n)+'</section>'
 return A.page('AI recommended',b)
def top(A,n=3):
 """The AI's first picks still for sale and unchanged, for the Home page."""
 import glance as G
 X=[x for x in picks(A) if x[3]=='same'][:n]
 if not X:return ''
 return '<h3 class="lane">AI recommended for you</h3><p class="muted">An AI read the facts for '+E(load()['homes_read'])+' homes and picked these for your budget and commute. <a href="/ai">See all the AI picks and reasons</a></p><div class="homes">'+''.join(G.card(A,r,label=f'AI {i}',say=p['why']) for i,p,r,_ in X)+'</div>'
def panel(A,r):
 """On a home's own page: what the AI said, if it picked or passed on this home."""
 d=load();s=lambda p:'<p class="flag">'+SAY[state(p,r)]+'</p>' if state(p,r)!='same' else ''
 for i,p in enumerate(d['picks'],1):
  if p['key']==r['_key']:return f'<section class="panel" id="ai"><h2>AI recommendation: pick {i} of {len(d["picks"])}</h2><p class="muted">{E(p["fit"])} fit · {E(program(A,r))} · written by AI on {E(d["made_on"])} · <a href="/ai">all AI picks</a></p>{s(p)}{reasons(p)}<p>{E(tax(r))}.</p></section>'
 for p in d['near']:
  if p['key']==r['_key']:return f'<section class="panel" id="ai"><h2>AI recommendation: looked at closely, not picked</h2><p class="muted">{E(program(A,r))} · written by AI on {E(d["made_on"])} · <a href="/ai">all AI picks</a></p>{s(p)}<p>{E(p["why"])}</p></section>'
 return ''
