"""Homes the buyer follows, and why a home is on hold. Display only: nothing here changes a rank."""
import re
from contextlib import closing
from html import escape
import evidence as EV,hazard as HZ
import contract_library as CL
E=lambda x:escape(str(x if x is not None else ''),quote=True)
SAY={'flood':'The official map marks this address as flood-prone.','bushfire':'The official map marks this address as bushfire-prone land.','mapping':'The official flood and bushfire map check did not finish.'}
def init(c):c.execute('CREATE TABLE IF NOT EXISTS followed(property_key TEXT PRIMARY KEY,address TEXT NOT NULL,active INTEGER NOT NULL,changed_at TEXT NOT NULL)')
def keys(A):
 """Followed by button, or the buyer saved a note, an auction result or a contract finding. 'Stop following' wins."""
 with closing(A.connect_feedback()) as c:
  if not c.execute("select 1 from sqlite_master where name='followed'").fetchone():f={}
  else:f=dict(c.execute('select property_key,active from followed'))
  own={k for t in('feedback','auction_results','contract_findings') for k,in c.execute(f'select property_key from {t}')}
 own.update(d['property_key'] for d in CL.rows())
 return {k for k in own|set(f) if k!='__general__' and f.get(k,1)}
def follow(A,r,on):
 with closing(A.connect_feedback()) as c,c:init(c);c.execute('insert or replace into followed values(?,?,?,?)',(r['_key'],r['a'],int(on),EV.now()))
def homes(A):
 k=keys(A);return [r for r in A.data()[0] if r['_key'] in k]
def why(A,r):
 """Plain reasons this home is on hold, or []."""
 if r['g']!='Hold':return []
 f=[f"{x['topic']}: {x['finding']} (contract page {x['pages']})" for x in EV.rows(A,'contract_findings',r['_key']) if x['level']=='hold']
 if f:return f
 h=HZ.holds(r);d=HZ.field(r,'Property-specific hold')
 return [x for x in(*(t for k,t in SAY.items() if k in h),re.sub(r'\s+',' ',d)[:300] if d and not d.startswith('{') else '') if x] or ['A check found a warning that must be cleared first.']
def panel(A,r):
 w=why(A,r)
 return '' if not w else '<section class="panel hold" id="hold"><h2>Why this home is on hold</h2><p><strong>It is still for sale. “On hold” is our warning to you, not the seller’s.</strong> Do not make an offer until these points are cleared:</p><ul>'+''.join('<li>'+E(x)+'</li>' for x in w)+'</ul><p>The program gives no rank to a home with a warning like this, so it is not in the ranked lists. The map shows it only when you choose all homes. Ask your solicitor and the council about each point.</p></section>'
def button(A,r,token):
 on=r['_key'] in keys(A)
 return '<form method="post" action="/follow" class="follow"><input type="hidden" name="csrf" value="'+E(token)+'"><input type="hidden" name="key" value="'+E(r['_key'])+'"><input type="hidden" name="on" value="'+('0' if on else '1')+'"><button>'+('Stop following this home' if on else 'Add to My homes')+'</button></form>'
def cards(A,rr):
 import glance as G
 return '<div class="homes">'+''.join(G.card(A,r) for r in rr)+'</div>'
def warnings(A):
 """Warnings on the homes he follows, for the home page (review 2): on hold, no longer for sale, and the card flags."""
 import glance as G
 rr=homes(A)
 if not rr:return ''
 out=[]
 for r in rr:
  w=[]
  if r['g']=='Hold':
   h=why(A,r);t=[x.split(':')[0] for x in h if ':' in x and len(x.split(':')[0])<=40]
   w.append('On hold, our own warning: '+(', '.join(dict.fromkeys(t)).lower() if t else h[0][:90])+' to clear before any offer')
  if not r.get('active'):w.append('No longer for sale')
  elif r['g']=='Under offer':w.append('Under offer')
  w+=G.alerts(r,A)
  if w:out.append('<p><a href="'+E(A.propurl(r['_key']))+'"><strong>'+E(G.where(r)[0])+'</strong></a>: '+E('; '.join(w))+'</p>')
 return ('<section class="panel" id="warn"><h2>Warnings on homes you follow'+(f' ({len(out)})' if out else '')+'</h2>'
  +(''.join(out[:5])+(f'<p><a href="/mine">See all {len(out)}</a></p>' if len(out)>5 else '') if out else f'<p class="muted">No warnings on the {len(rr)} homes you follow.</p>')+'</section>')
def rows(A):
 """His homes in short rows for the home page: Your rank box, home, price, AI rank."""
 import glance as G,ai_rank as AI
 rr=homes(A)
 if not rr:return ''
 def row(r):
  street,sub=G.where(r);b=[x if x is not None else '–' for x in r['b']]+['–']*3
  return ('<div class="airow">'+(AI.box(r['prank'],'Your rank') if r.get('prank') else '<span class="rank">'+E(A.badge(r))+'</span>')+'<p><a href="'+E(A.propurl(r['_key']))+'"><strong>'+E(street)+(', '+E(sub) if sub else '')+'</strong></a> · '+E(G.span(r))
   +'<br><small>'+E(f'{b[0]} bed {b[1]} bath {b[2]} car')+(lambda x:' · '+E(x) if x else '')(G.ranks(A,r,skip=('your',) if r.get('prank') else ()))+'</small></p></div>')
 return ('<section class="panel" id="mine"><div class="row"><h2>My homes ('+str(len(rr))+')</h2><a href="/mine">See all</a></div><p class="muted">Homes you follow or saved something about.</p>'+''.join(row(r) for r in rr[:5])+'</section>')
def lane(A):
 rr=homes(A)
 return '' if not rr else '<h3 class="lane">My homes</h3><p class="muted">Homes you follow or saved something about. <a href="/mine">See all</a></p>'+cards(A,rr[:3])
def page(A):
 rr=homes(A);here={r['_key'] for r in rr}
 b='<div class="heading"><div><h1>My homes</h1><p class="muted">Every home you follow, or saved a note, auction result or contract finding about. They stay here whatever their rank.</p></div></div>'
 b+='<p><a href="/contracts">Property document library (including archived homes)</a></p>'
 b+=cards(A,rr) if rr else '<p>No homes yet. Open a home and choose “Add to My homes”.</p>'
 gone=len(keys(A)-here)
 return A.page('My homes',b+(f'<p class="muted">{gone} of your homes are no longer in the latest search.</p>' if gone else ''))
