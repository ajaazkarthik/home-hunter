"""Suggested first offer, target and walk-away price. Display only: no ranking points.
Time and price-cut points follow twice_weekly/enrich.py negotiation(), with a base that reflects the current market."""
import datetime as dt,json
from html import escape as E
from pathlib import Path
import fair_value as FV
from ownership_budget_scenarios import duty
HERE=Path(__file__).parent
D=json.loads((HERE/'negotiation.json').read_text())
M=lambda v:f'${v:,.0f}'
near=lambda v:int(round(v/5000)*5000)
def days_listed(r,today):
 """Days since the current campaign was first seen. A relisting starts a new count. Returns (days, is_a_minimum)."""
 start=None;known=False
 for d,k,*_ in r['_history'].get('events',[]):
  if k in('listed','relisted'):start,known=d,True
  elif start is None:start=d
 return (max(0,(today-dt.date.fromisoformat(start[:10])).days),not known) if start else (None,True)
def flagged(r):return any(w in (r.get('warn') or '').lower() for w in('flood','drainage','property-specific hold'))
def plan(r,z,today):
 ask=r['hi'] or r['lo']
 if not ask:return None
 room=D['base_pct'];why=[f"Sydney sellers are settling for less. The typical discount from the first asking price was {D['market']['discount']}% in the {D['market']['period']}, up from {D['market']['discount_year_ago']}% a year earlier. We start at {room:.0f}%."]
 n,least=days_listed(r,today);cut=r['_history'].get('net_pct') or 0
 if n is not None and n>=45:
  a=3 if n>=90 else 1.5;room+=a;why.append(f"It has been for sale for {'at least ' if least else ''}{n} days (adds {a:g} points). Sydney’s typical time is {D['market']['days']} days.")
 elif n is not None:why.append(f"We have seen it for sale for {'at least ' if least else ''}{n} days, so there is no extra pressure from time yet.")
 if cut>=5:
  a=3 if cut>=15 else 2 if cut>=10 else 1;room+=a;why.append(f'The seller has already cut the price by {cut:.0f}% (adds {a} point{"s" if a>1 else ""}).')
 sure=bool(z) and z['conf']!='Low' and not flagged(r);gap=100*(ask/z['est']-1) if z else None
 if z and z['conf']!='Low' and abs(gap)<=30:
  if gap>5:a=min(5,gap/2);room+=a;why.append(f'The asking price is {gap:.0f}% above our value estimate (adds {a:.0f} points).')
  elif gap<-5:a=min(2,-gap/5);room-=a;why.append(f'The asking price is already {-gap:.0f}% below our value estimate, so the seller may give less (takes off {a:.0f} point{"s" if round(a)!=1 else ""}).')
 room=max(2,min(12,room))
 top=ask;basis='the asking price, because there are not enough close sales to judge the value ourselves' if not z or z['conf']=='Low' or abs(gap)>30 else 'the asking price, which is below our value estimate'
 if z and z['conf']!='Low' and abs(gap)<=30:
  v=z['est']*(1-D['fall_ahead']) if sure else z['low']
  if v<top:top=v;basis='our value estimate, less the 4% fall we expect by December 2027' if sure else 'the low end of our value range, because the warning on this home is not cleared'
 top=min(top,D['limit']);walk=min(near(top),int(ask),D['limit']);target=min(near(ask*(1-room/100)),walk);first=min(near(ask*(1-min(room+3,15)/100)),near(target*.97))
 return dict(ask=ask,first=first,target=target,walk=walk,room=100*(1-target/ask),why=why,basis=basis,conf='Medium' if sure and not least and target>=.93*ask else 'Low',far=walk<.88*ask,hold=flagged(r),days=n)
def of(A,r):
 _,st=A.data();return plan(r,FV.of(A,r),dt.date.fromisoformat(D['as_of']))
def line(A,r):
 p=of(A,r)
 if not p:return ''
 if p['far']:return f'<p class="offer">Asking looks too high. Walk away above <b>{M(p["walk"])}</b></p>'
 return f'<p class="offer">Offer <b>{M(p["first"])}</b>, aim for <b>{M(p["target"])}</b>{" once the warning is cleared" if p["hold"] else ""}</p>'
def panel(A,r):
 p=of(A,r);b='<section class="panel" id="negotiate"><h2>How much can we negotiate?</h2>'
 if not p:return b+'<p>No asking price is shown, so there is nothing to negotiate from yet. Ask the agent for a price guide.</p></section>'
 off=p['ask']-p['target']
 if p['far']:b+=f'<p class="lead">The asking price is well above what the sales support. Wait for a price cut, or offer no more than <strong>{M(p["walk"])}</strong>.</p>'
 else:b+=f'<p class="lead">Aim to pay about <strong>{M(p["target"])}</strong>, which is <strong>{M(off)} ({p["room"]:.0f}%) below</strong> the asking price of {M(p["ask"])}.</p>'
 b+='<div class="offers">'+''.join(f'<div class="{c}"><span>{n}</span><strong>{M(v)}</strong><small>{100*(1-v/p["ask"]):.0f}% below asking</small></div>' for n,v,c in(('First offer',p['first'],''),('Aim for',p['target'],'aim'),('Walk away above',p['walk'],'')))+'</div>'
 if p['hold']:b+='<p class="note"><strong>Do not offer yet.</strong> This home has an unresolved warning. Clear it with your solicitor and an insurer first, then use it to ask for more off.</p>'
 b+=f'<p><strong>Confidence: {p["conf"]}.</strong> The walk-away price is based on {p["basis"]}.</p><h3>Why these numbers</h3><ul>'+''.join(f'<li>{E(w)}</li>' for w in p['why'])
 if 387000<=p['target']<p['ask']<=1290000:
  s=duty(int(p['ask']))['conditional_first_home_aud']-duty(int(p['target']))['conditional_first_home_aud']
  if s>=1000:b+=f'<li>Paying {M(p["target"])} would also cut your stamp duty by about {M(round(s,-2))}, if you qualify for the first-home discount.</li>'
 q=D['pairs'];m=D['market']
 return b+f'</ul><p class="muted">We only have {q["n"]} past sales where we know both the asking price and the sold price ({q["period"]}). They sold a middle {-q["median_pct"]}% below the top of the guide. {q["at_or_below_4"]} sold at least 4% below, {q["at_or_below_7"]} sold at least 7% below, and {q["above_guide"]} sold above it. Sellers can refuse, and other buyers can push the price up. Market figures: <a href="{E(m["url"])}" rel="noreferrer" target="_blank">{E(m["source"])}</a>. This is an estimate, not advice.</p></section>'
