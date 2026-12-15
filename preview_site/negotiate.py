"""Suggested first offer, target and walk-away price. Display only: no ranking points.
Time and price-cut points follow twice_weekly/enrich.py negotiation(), with a base that reflects the current market."""
import datetime as dt,json
from html import escape as E
from pathlib import Path
import fair_value as FV
import seller as SP
import evidence as EV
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
def plan(r,z,today,p=None):
 ask=r['hi'] or r['lo']
 if not ask:return None
 room=D['base_pct'];why=[f"Sydney sellers are settling for less. The typical discount from the first asking price was {D['market']['discount']}% in the {D['market']['period']}, up from {D['market']['discount_year_ago']}% a year earlier. Only about {D['auctions']['sold_pct']:.0f} in 100 Sydney auctions sold in the {D['auctions']['period']}, against {D['auctions']['year_ago_pct']:.0f} a year earlier. We start at {room:.0f}%."]
 n,least=days_listed(r,today);p=p or SP.rate(r,n,least)
 if p['points']:
  a=p['points'];room+=a;why.append(f"Seller pressure is {p['level'].lower()} ({'adds' if a>0 else 'takes off'} {abs(a):g} point{'s' if abs(a)!=1 else ''}). The signs are listed below.")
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
 return dict(ask=ask,first=first,target=target,walk=walk,room=100*(1-target/ask),why=why,basis=basis,conf='Medium' if sure and not least and target>=.93*ask else 'Low',far=walk<.88*ask,hold=flagged(r),days=n,pressure=p)
def of(A,r):
 t=dt.date.fromisoformat(D['as_of']);n,least=days_listed(r,t);held=any(x['level']=='hold' for x in EV.rows(A,'contract_findings',r['_key']))
 return plan(dict(r,warn=(r.get('warn') or '')+' property-specific hold') if held else r,FV.of(A,r),t,SP.of(A,r,n,least,EV.latest(A,r['_key'])))
def line(A,r):
 p=of(A,r)
 if not p:return ''
 tag='' if p['pressure']['level']=='Low' else f' <span class="press {"high" if p["pressure"]["level"]=="High" else "some"}">{p["pressure"]["level"]} seller pressure</span>'
 if p['far']:return f'<p class="offer">Asking looks too high. Walk away above <b>{M(p["walk"])}</b>{tag}</p>'
 return f'<p class="offer">Offer <b>{M(p["first"])}</b>, aim for <b>{M(p["target"])}</b>{" once the warning is cleared" if p["hold"] else ""}{tag}</p>'
def panel(A,r,token=''):
 p=of(A,r);b='<section class="panel" id="negotiate"><h2>How much can we negotiate?</h2>'
 if not p:return b+'<p>No asking price is shown, so there is nothing to negotiate from yet. Ask the agent for a price guide.</p></section>'
 off=p['ask']-p['target']
 if p['far']:b+=f'<p class="lead">The asking price is well above what the sales support. Wait for a price cut, or offer no more than <strong>{M(p["walk"])}</strong>.</p>'
 else:b+=f'<p class="lead">Aim to pay about <strong>{M(p["target"])}</strong>, which is <strong>{M(off)} ({p["room"]:.0f}%) below</strong> the asking price of {M(p["ask"])}.</p>'
 b+='<div class="offers">'+''.join(f'<div class="{c}"><span>{n}</span><strong>{M(v)}</strong><small>{100*(1-v/p["ask"]):.0f}% below asking</small></div>' for n,v,c in(('First offer',p['first'],''),('Aim for',p['target'],'aim'),('Walk away above',p['walk'],'')))+'</div>'
 if p['hold']:b+='<p class="note"><strong>Do not offer yet.</strong> This home has an unresolved '+('flood or drainage warning' if any(w in (r.get('warn') or '').lower() for w in('flood','drainage')) else 'warning')+'. Details are under <a href="#contract">What the contract says</a> or at the top of this page. Clear it with your solicitor and an insurer first, then use it to ask for more off.</p>'
 b+=f'<p><strong>Confidence: {p["conf"]}.</strong> The walk-away price is based on {p["basis"]}.</p><h3>Why these numbers</h3><ul>'+''.join(f'<li>{E(w)}</li>' for w in p['why'])
 if 387000<=p['target']<p['ask']<=1290000:
  s=duty(int(p['ask']))['conditional_first_home_aud']-duty(int(p['target']))['conditional_first_home_aud']
  if s>=1000:b+=f'<li>Paying {M(p["target"])} would also cut your stamp duty by about {M(round(s,-2))}, if you qualify for the first-home discount.</li>'
 q=D['pairs'];m=D['market'];b+='</ul>'+SP.panel(p['pressure'])+(EV.auction_form(r,token) if token else '')
 return b+f'<p class="muted">We only have {q["n"]} past sales where we know both the asking price and the sold price ({q["period"]}). They sold a middle {-q["median_pct"]}% below the top of the guide. {q["at_or_below_4"]} sold at least 4% below, {q["at_or_below_7"]} sold at least 7% below, and {q["above_guide"]} sold above it. Sellers can refuse, and other buyers can push the price up. Market figures: <a href="{E(m["url"])}" rel="noreferrer" target="_blank">{E(m["source"])}</a> and <a href="{E(D["auctions"]["url"])}" rel="noreferrer" target="_blank">auction results</a>. This is an estimate, not advice.</p></section>'
