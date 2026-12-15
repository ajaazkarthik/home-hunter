"""Suggested first offer, target and walk-away price. Display only: no ranking points.
Time and price-cut points follow twice_weekly/enrich.py negotiation(), with a base that reflects the current market."""
import datetime as dt,json
from html import escape as E
from pathlib import Path
import fair_value as FV
import seller as SP
import evidence as EV
import hazard as HZ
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
def blocked(r,auc=None,result=None,today=None,coming=None):
 """Plain reason why this home gets no offer, or None. auc is (auction day, last seen) for an auction that passed unsold."""
 top=r.get('hi') or r.get('lo');today=today or dt.date.today()
 if r.get('g')=='Under offer' or not r.get('active',True):return 'This home is already under offer.'
 if result and result['outcome'] in('sold','sold_before'):return 'A recorded result says this home has sold.'
 if top and top>D['limit']:return f"The price guide goes above your {M(D['limit'])} limit."
 over=auc or (result and result['outcome'] in('passed_in','no_bids','withdrawn'))
 if coming and coming>=today and not(result and result['auction_date']>=coming.isoformat() and over):return f'This home goes to auction on {coming:%A %-d %B}. Bidding sets the price.'
 if r.get('auction') and not over:return 'This home is for sale by auction. Bidding sets the price.'
 return None
def plan(r,z,today,p=None,held=frozenset()):
 ask=r['hi'] or r['lo']
 if not ask:return None
 room=D['base_pct'];why=[f"Sydney sellers are settling for less. The typical discount from the first asking price was {D['market']['discount']}% in the {D['market']['period']}, up from {D['market']['discount_year_ago']}% a year earlier. Only about {D['auctions']['sold_pct']:.0f} in 100 Sydney auctions sold in the {D['auctions']['period']}, against {D['auctions']['year_ago_pct']:.0f} a year earlier. We start at {room:.0f}%."]
 n,least=days_listed(r,today);p=p or SP.rate(r,n,least)
 if p['points']:
  a=p['points'];room+=a;why.append(f"Seller pressure is {p['level'].lower()} ({'adds' if a>0 else 'takes off'} {abs(a):g} point{'s' if abs(a)!=1 else ''}). The signs are listed below.")
 gap=100*(ask/z['est']-1) if z else None;usable=bool(z) and z['conf']!='Low' and abs(gap)<=30;sure=usable and not held
 if usable:
  if gap>5:a=min(5,gap/2);room+=a;why.append(f'The asking price is {gap:.0f}% above our value estimate (adds {a:.0f} points).')
  elif gap<-5:a=min(2,-gap/5);room-=a;why.append(f'The asking price is already {-gap:.0f}% below our value estimate, so the seller may give less (takes off {a:.0f} point{"s" if round(a)!=1 else ""}).')
 room=max(2,min(12,room))
 top=ask;basis='the asking price, which is below our value estimate' if usable else None
 if usable:
  v=z['est']*(1-D['fall_ahead']) if sure else z['low']
  if v<top:top=v;basis='our value estimate, less the 4% fall we expect by December 2027' if sure else 'the low end of our value range, because the warning on this home is not cleared'
 cap=min(near(top),int(ask),D['limit']);walk=cap if usable else None;target=min(near(ask*(1-room/100)),cap);first=min(near(ask*(1-min(room+3,15)/100)),near(target*.97))
 return dict(ask=ask,first=first,target=target,walk=walk,room=100*(1-target/ask),why=why,basis=basis,conf='Medium' if sure and not least and target>=.93*ask else 'Low',far=cap<.88*ask,hold=sorted(held),days=n,pressure=p,
  wide=bool(z) and z['conf']!='Low' and not usable)
def of(A,r):
 t=dt.date.fromisoformat(D['as_of']);n,least=days_listed(r,t);result=EV.latest(A,r['_key']);p=SP.of(A,r,n,least,result)
 obs=SP.load(A)['obs'].get(str(r.get('id')),[]);stop=blocked(r,SP.passed(obs),result,None,SP.named_day(obs))
 if stop:return dict(stop=stop,pressure=p)
 return plan(r,FV.of(A,r),t,p,HZ.holds(r,any(x['level']=='hold' for x in EV.rows(A,'contract_findings',r['_key']))))
def sure_of(p):return f'<small>{p["conf"]} confidence'+('' if p['walk'] else ' · no walk-away price')+'</small>'
def line(A,r):
 p=of(A,r)
 if not p:return ''
 tag='' if p['pressure']['level']=='Low' else f' <span class="press {"high" if p["pressure"]["level"]=="High" else "some"}">{p["pressure"]["level"]} seller pressure</span>'
 if p.get('stop'):return f'<p class="offer none"><b>No offer suggested.</b> {E(p["stop"])}</p>'
 if p['far']:return f'<p class="offer">Asking looks too high. Walk away above <b>{M(p["walk"])}</b>{tag}{sure_of(p)}</p>'
 return f'<p class="offer">Offer <b>{M(p["first"])}</b>, aim for <b>{M(p["target"])}</b>{" once the warning is cleared" if p["hold"] else ""}{tag}{sure_of(p)}</p>'
def panel(A,r,token=''):
 p=of(A,r);b='<section class="panel" id="negotiate"><h2>How much can we negotiate?</h2>'
 if not p:return b+'<p>No asking price is shown, so there is nothing to negotiate from yet. Ask the agent for a price guide.</p></section>'
 if p.get('stop'):return b+f'<p class="lead"><strong>No offer suggested.</strong> {E(p["stop"])}</p>'+SP.panel(p['pressure'])+(EV.auction_form(r,token) if token else '')+'</section>'
 off=p['ask']-p['target']
 if p['far']:b+=f'<p class="lead">The asking price is well above what the sales support. Wait for a price cut, or offer no more than <strong>{M(p["walk"])}</strong>.</p>'
 else:b+=f'<p class="lead">Aim to pay about <strong>{M(p["target"])}</strong>, which is <strong>{M(off)} ({p["room"]:.0f}%) below</strong> the asking price of {M(p["ask"])}.</p>'
 b+='<div class="offers">'+''.join(f'<div class="{c}"><span>{n}</span><strong>{M(v)}</strong><small>{100*(1-v/p["ask"]):.0f}% below asking</small></div>' for n,v,c in(('First offer',p['first'],''),('Aim for',p['target'],'aim'),('Walk away above',p['walk'],'')) if v)+('' if p['walk'] else '<div><span>Walk away above</span><strong>Not known</strong><small>'+('Sales do not match' if p['wide'] else 'Too few close sales')+'</small></div>')+'</div>'
 if p['hold']:b+='<p class="note"><strong>Do not offer yet.</strong> This home has an unresolved '+E(HZ.say(p['hold']))+'. Details are under <a href="#contract">What the contract says</a> or at the top of this page. Clear it with your solicitor and an insurer first, then use it to ask for more off.</p>'
 b+=f'<p><strong>Confidence: {p["conf"]}.</strong> {"The walk-away price is based on "+p["basis"] if p["walk"] else "We have no walk-away price, because "+("the asking price is too far from what similar homes sold for" if p["wide"] else "there are not enough close sales to judge the value")+". The offer is only the usual discount from the asking price. Get sale prices for similar homes before you offer"}.</p><h3>Why these numbers</h3><ul>'+''.join(f'<li>{E(w)}</li>' for w in p['why'])
 if 387000<=p['target']<p['ask']<=1290000:
  s=duty(int(p['ask']))['conditional_first_home_aud']-duty(int(p['target']))['conditional_first_home_aud']
  if s>=1000:b+=f'<li>Paying {M(p["target"])} would also cut your stamp duty by about {M(round(s,-2))}, if you qualify for the first-home discount.</li>'
 q=D['pairs'];m=D['market'];b+='</ul>'+SP.panel(p['pressure'])+(EV.auction_form(r,token) if token else '')
 return b+f'<p class="muted">We only have {q["n"]} past sales where we know both the asking price and the sold price ({q["period"]}). They sold a middle {-q["median_pct"]}% below the top of the guide. {q["at_or_below_4"]} sold at least 4% below, {q["at_or_below_7"]} sold at least 7% below, and {q["above_guide"]} sold above it. Sellers can refuse, and other buyers can push the price up. Market figures: <a href="{E(m["url"])}" rel="noreferrer" target="_blank">{E(m["source"])}</a> and <a href="{E(D["auctions"]["url"])}" rel="noreferrer" target="_blank">auction results</a>. This is an estimate, not advice.</p></section>'
