"""Daily changes: one row per search run, newest first (Karthik's ask, 16 Dec 2026: "how many new houses were added and
how many houses were sold per day ... Add the panel").

Everything is read from the framework's database (data/search_twice_weekly/listing_history.sqlite), which is only read:
- Homes with a price: cards in that run's REA search with a price (monitor_search_cards). From 16 Dec REA itself hides
  homes with no price (misc=ex-no-display-price), so the total card count fell; the priced count is comparable.
- New to the search: listing IDs first seen in that run (listings.first_seen). New to our search, not new on REA.
  Split by the intake gate (monitor_intake_gate): checked, dropped for no street address, dropped by the crime limit.
- New inside your limits: the site's own hard-limit test (ai_review.every, the same as "Every home inside your limits"),
  applied to that run's new homes. Saved once per run in the site's database (table daily_changes), because the
  framework keeps the full review only for the newest runs. Older runs use their dated Family-Home-Review report if
  it is kept; otherwise "Not available".
- Price cuts and rises: the framework's monitor_campaign_events (lower end of the guide fell or rose since the home's
  previous sighting), counted once per listing in that run.
- Left the search: priced in the previous run, missing now.
- Sold / still advertised / off the market: the search's sold step (twice_weekly/rea_sold.py, monitor_rea_sold_runs),
  which opens each home that left the search on its own REA page. Counted by the run it belongs to. Runs before
  16 Dec had no sold step: "Not checked".
- Sold per day: monitor_tracked_home_sold by the sale date REA shows. A sale is found only when the home leaves our
  search, so recent days can still grow.
Display only: nothing here changes the framework or his limits."""
import datetime as dt, html, json, re, sqlite3, sys
from contextlib import closing
E=lambda x:html.escape(str(x),quote=True)
MIN_PAGES=5  # a run with fewer result pages was a trial run (12 Dec 11:42 PM, 2 pages)
NA='<span class="muted">Not available</span>'
def ro(A):
 c=sqlite3.connect(A.DB.resolve().as_uri()+'?mode=ro',uri=True,timeout=5);c.execute('PRAGMA query_only=ON');return c
def init(c):
 c.execute('CREATE TABLE IF NOT EXISTS daily_changes(run_at TEXT PRIMARY KEY,review_id TEXT,new_inside INTEGER,inside_keys TEXT,basis TEXT,saved_at TEXT NOT NULL)')
def runs(c):
 return [r for r,s,p in c.execute('select run_at,status,pages from runs order by run_at') if s=='OK' and (p or 0)>=MIN_PAGES]
def cards(c,run):return dict(c.execute('select listing_id,price_low from monitor_search_cards where run_at=?',(run,)))
def review_for(c,run,nxt):
 """The last framework review made after this run and before the next one (the one the site showed for it)."""
 q='select review_id from monitor_reviews where reviewed_at>=?'+(' and reviewed_at<?' if nxt else '')+' order by reviewed_at desc limit 1'
 x=c.execute(q,(run,nxt) if nxt else (run,)).fetchone();return x and x[0]
def new_keys(c,run):
 return {lid:k for lid,k in c.execute('select l.listing_id,g.dwelling_key from listings l join monitor_search_cards s on s.listing_id=l.listing_id and s.run_at=l.first_seen left join monitor_intake_gate g on g.listing_id=l.listing_id and g.run_at=l.first_seen where l.first_seen=? and s.price_low is not null',(run,))}
def sold_check(c,run):
 """{listing_id: result} from every sold-step run made for this search run; a later check of the same home wins."""
 out={}
 for (p,) in c.execute('select payload from monitor_rea_sold_runs order by run_at'):
  try:d=json.loads(p)
  except ValueError:continue
  if d.get('search_run')==run:
   for x in d.get('results') or []:out[x.get('listing_id') or x.get('address')]=x
 return out
## Price trend (Karthik 17 Dec 2026: "Are we storing the count of rises and cut and percentages? It will decide the
## trend and momentum" ... "Add the trend"). Percent = change in the lower guide since the home's previous sighting,
## the same events the cut and rise counts use. Read only.
TH_TYPES={'townhouse','duplex+semi-detached','duplex/semi-detached','terrace','villa'}
KINDS=(('All','All homes'),('House','Houses'),('Townhouse','Townhouses, duplexes and terraces'))
def kind(t):
 t=(t or '').strip().lower();return 'House' if t=='house' else 'Townhouse' if t in TH_TYPES else 'Other'
def T(s):return dt.datetime.fromisoformat(s.replace('Z','+00:00'))
def kinds(c):
 """Type of every home in our search, from its newest search card (REA's card type, else the link's type)."""
 out={}
 for lid,t,p in c.execute('select listing_id,property_type,payload from monitor_search_cards order by run_at'):
  if not t:
   try:t=json.loads(p).get('url_type')
   except ValueError:t=None
  out[lid]=kind(t)
 return out
def changes(c,kd):
 """Every cut or rise the search saw, once per home per sighting, with its percent and type."""
 seen=set();out=[]
 for lid,s,p,pl,lo,t in c.execute("select listing_id,seen_at,previous_seen,previous_low,price_low,event_type from monitor_campaign_events where source='twice_weekly_search' and event_type in ('DECREASE','INCREASE') and previous_low>0 order by seen_at"):
  if (lid,s) in seen:continue
  seen.add((lid,s));out.append(dict(id=lid,seen=s,at=T(s),prev=T(p),pct=100.0*(lo-pl)/pl,up=t=='INCREASE',kind=kd.get(lid,'Other')))
 return out
def stats(ev):
 cu=[x['pct'] for x in ev if not x['up']];ri=[x['pct'] for x in ev if x['up']]
 avg=lambda v:sum(v)/len(v) if v else None
 return dict(cuts=len({x['id'] for x in ev if not x['up']}),rises=len({x['id'] for x in ev if x['up']}),cut_avg=avg(cu),cut_max=min(cu) if cu else None,rise_avg=avg(ri),rise_max=max(ri) if ri else None)
def day(d):return d.strftime('%a ')+str(d.day)+d.strftime(' %b')
def pct(v,empty=NA):return empty if v is None else ('−' if v<0 else '+')+f'{abs(v):.1f}%'
def window(ev,obs,kd,a,b,k):
 """Homes of type k (or All) we could compare inside (a,b]: two or more priced sightings in the window, one from the
 daily search. A cut or rise counts only if both its sightings are inside, so it surely happened in the window."""
 ok=lambda lid:k=='All' or kd.get(lid)==k
 tracked=sum(1 for lid,ts in obs.items() if ok(lid) and sum(1 for t,tw in ts if a<=t<=b)>=2 and any(tw and a<t<=b for t,tw in ts))
 e=[x for x in ev if ok(x['id']) and a<=x['prev'] and a<x['at']<=b]
 s=stats(e);s['tracked']=tracked;s['share']=100.0*s['cuts']/tracked if tracked else None;return s
def trend(c,rs,ev,kd):
 """Rolling 7 and 30 days to the newest run, by type, with the previous period when the daily search covers it."""
 if not rs:return None
 obs={}
 for lid,s,src in c.execute('select listing_id,seen_at,source from observations where price_low is not null'):
  if lid in kd:obs.setdefault(lid,[]).append((T(s),src=='twice_weekly_search'))
 first=T(c.execute("select min(seen_at) from observations where source='twice_weekly_search'").fetchone()[0])
 data=min(t for ts in obs.values() for t,_ in ts);end=T(rs[-1]);out=[]
 for days in (7,30):
  L=dt.timedelta(days=days);a=end-L;pa=a-L
  for k,_ in KINDS:
   cur=window(ev,obs,kd,a,end,k);prev=window(ev,obs,kd,pa,a,k) if pa>=first else None
   since=min((t for ts in obs.values() for t,_ in ts if t>=a),default=a).astimezone(end.tzinfo)
   out.append(dict(days=days,kind=k,cur=cur,prev=prev,since=since,catchup=a<first,ready=(first+2*L).astimezone(end.tzinfo).date()+dt.timedelta(days=1)))
 return dict(rows=out,first=first,data=data,end=end)
def direction(r):
 c,p=r['cur'],r['prev']
 if p is None:return '<span class="muted">Not enough data yet. Starts about '+E(day(r['ready']))+'.</span>'
 if not p['tracked'] or c['share'] is None:return NA
 d=c['share']-p['share'];t=('More homes cutting' if d>0.5 else 'Fewer homes cutting' if d<-0.5 else 'About the same share cutting')+f": {c['share']:.1f}% against {p['share']:.1f}%"
 if c['cut_avg'] is not None and p['cut_avg'] is not None:
  g=c['cut_avg']-p['cut_avg'];t+='. Average cut '+('deeper' if g<-0.2 else 'smaller' if g>0.2 else 'about the same')+': '+pct(c['cut_avg'])+' against '+pct(p['cut_avg'])
 return E(t)
def trend_table(tr):
 if not tr:return '<p class="muted">Not available.</p>'
 head=['Period','Type','Homes we could compare','Homes that cut','Share that cut','Average cut','Biggest cut','Homes that rose','Average rise','Cuts to rises','Against the previous period']
 body=[]
 for r in tr['rows']:
  c=r['cur'];r['first']=tr['first'].astimezone(tr['end'].tzinfo).isoformat()
  cu=r['catchup'] and r['since']<tr['first']
  per=f"Last {r['days']} days"+('<small class="subline">'+E('Data from '+day(r['since'])+(', so it includes the 12 Dec catch-up' if cu else ' only'))+'</small>' if r['catchup'] else '')
  cells=[per,E(dict(KINDS)[r['kind']]),num(c['tracked']),num(c['cuts']),pct(c['share']).lstrip('+') if c['share'] is not None else NA,pct(c['cut_avg'],'<span class="muted">None</span>'),pct(c['cut_max'],'<span class="muted">None</span>'),num(c['rises']),pct(c['rise_avg'],'<span class="muted">None</span>'),E(f"{c['cuts']} to {c['rises']}"),direction(r)]
  body.append('<tr>'+''.join('<td>'+x+'</td>' for x in cells)+'</tr>')
 return '<div class="table-scroll daily"><table><thead><tr>'+''.join('<th>'+E(h)+'</th>' for h in head)+'</tr></thead><tbody>'+''.join(body)+'</tbody></table></div>'
def compute(A,with_trend=False):
 """All rows, newest first. A row's value None means the data cannot give it. with_trend adds the price trend."""
 with closing(ro(A)) as c:
  rs=runs(c);rows=[];prev=None;kd=kinds(c);chg=changes(c,kd)
  for i,run in enumerate(rs):
   cur=cards(c,run);nxt=rs[i+1] if i+1<len(rs) else None
   r={'run':run,'priced':sum(v is not None for v in cur.values()),'cards':len(cur),'base':prev is None,'review':review_for(c,run,nxt)}
   if prev is None:r['catch']=stats([x for x in chg if x['at']<=T(run)])  # first full search: changes since the 24 Nov lists
   else:r.update({k:v for k,v in stats([x for x in chg if x['seen']==run]).items() if k not in('cuts','rises')})
   if prev is not None:
    nk=new_keys(c,run);r['new']=len(nk);r['new_ids']=nk
    gate=dict(c.execute("select listing_id,reason||'|'||lane from monitor_intake_gate where run_at=?",(run,)))
    if gate:
     g=[gate.get(l,'') for l in nk]
     r['new_checked']=sum(x.startswith('ELIGIBLE') for x in g);r['new_noaddr']=sum(x.startswith('NO_USABLE_ADDRESS') for x in g);r['new_crime']=sum(x.startswith('CRIME_THRESHOLD') for x in g);r['new_seen']=sum(x.endswith('RELISTED_DWELLING') for x in g)
    ev=dict(c.execute("select event_type,count(distinct listing_id) from monitor_campaign_events where seen_at=? and source='twice_weekly_search' and event_type in ('DECREASE','INCREASE') group by 1",(run,)))
    r['cuts']=ev.get('DECREASE',0);r['rises']=ev.get('INCREASE',0)
    r['left']=sum(1 for l,v in prev.items() if v is not None and l not in cur)
    sc=sold_check(c,run)
    if sc:
     st=[x.get('status') for x in sc.values()]
     r.update(checked=len(sc),sold=sum(s in('SOLD','SOLD_PRICE_WITHHELD') for s in st),withheld=st.count('SOLD_PRICE_WITHHELD'),still=st.count('STILL_LISTED'),gone=st.count('NOT_LISTED'),unclear=st.count('UNCLEAR'),sold_list=[x for x in sc.values() if x.get('status') in('SOLD','SOLD_PRICE_WITHHELD')])
   rows.append(r);prev=cur
  by_day=[dict(zip(('day','n','priced','withheld'),x)) for x in c.execute("select sold_date,count(*),sum(status='SOLD'),sum(status='SOLD_PRICE_WITHHELD') from monitor_tracked_home_sold group by sold_date order by sold_date desc")]
  tr=trend(c,rs,chg,kd) if with_trend else None
 saved=snapshots(A)
 for r in rows:
  s=saved.get(r['run'])
  r['inside']=s['new_inside'] if s else None;r['inside_basis']=s['basis'] if s else None;r['inside_keys']=json.loads(s['inside_keys'] or '[]') if s else []
 return (rows[::-1],by_day,tr) if with_trend else (rows[::-1],by_day)
def snapshots(A):
 try:
  with closing(A.connect_feedback()) as c:
   c.row_factory=sqlite3.Row;init(c);return {x['run_at']:dict(x) for x in c.execute('select * from daily_changes')}
 except sqlite3.Error:return {}
def report_rows(A,rid):
 """Rows of the dated Family-Home-Review report for a review, if it is kept."""
 from listing_facts import address_key
 f=next(iter(sorted((A.ROOT/'reports').glob('Family-Home-Review-*-'+rid[:8]+'.html'))),None) if rid else None
 if not f:return None
 m=re.search(r'<script type="application/json" id="data">(.*?)</script>',f.read_text(),re.S)
 if not m:return None
 rr=[r for r in json.loads(m.group(1)) if not r.get('intake')]
 for r in rr:r['_key']=address_key(r['a'])
 return rr
def record(A):
 """Save 'new inside your limits' for the current run (refreshed while it is current) and for any older run whose
 dated report is still kept. Called each hour by the site's keeper thread (estimates.keeper)."""
 import ai_review as RV
 rr,st=A.data();now=dt.datetime.now().astimezone().isoformat(timespec='seconds');out=[]
 with closing(ro(A)) as c:
  rs=runs(c)
  for i,run in enumerate(rs):
   if i==0:continue
   nk=new_keys(c,run);rid=review_for(c,run,rs[i+1] if i+1<len(rs) else None)
   out.append((run,rid,set(nk.values())-{None}))
 have=snapshots(A);save=[]
 for run,rid,keys in out:
  if run==st['current_search_run'] and rid==st['inventory_review_id']:
   ins={r['_key'] for r in rr if r.get('_inside')};basis='site'
  elif run in have:continue
  else:
   rows=report_rows(A,rid)
   if rows is None:continue
   ins={r['_key'] for r in RV.every(rows)};basis='dated report '+rid[:8]
  k=sorted(keys&ins);save.append((run,rid,len(k),json.dumps(k),basis,now))
 if save:
  with closing(A.connect_feedback()) as c,c:
   init(c);c.executemany('insert or replace into daily_changes values(?,?,?,?,?,?)',save)
 return len(save)
def when(run):
 t=dt.datetime.fromisoformat(run);return t.strftime('%a ')+str(t.day)+t.strftime(' %b, ')+t.strftime('%I:%M %p').lstrip('0').lower()
def num(v,empty=NA):return empty if v is None else E(f'{v:,}')
def limits_text():
 try:
  import ai_review as RV;pol=RV.P.policy();lay=pol['layout']
  return f"house or townhouse (duplex and terrace too), a price shown with the top of the guide up to ${pol['limit']:,}, at least {lay[0]} bed, {lay[1]} bath, {lay[2]} car, and a trip to Parramatta up to {RV.trip_limit(None,pol)} minutes each way (or not yet worked out)"
 except Exception:return 'your saved limits'
def table(rows,full=False):
 head=['Search run','Homes with a price','New to the search','New inside your limits','Price cuts','Price rises','Sold','Off the market']
 if full:head=['Search run','Homes with a price','New to the search','of them seen before','dropped: no street address','dropped: crime limit','New inside your limits','Price cuts','Average cut','Biggest cut','Price rises','Average rise','Left the search','Sold','of them price withheld','Still advertised, no price now','Off the market','Unclear']
 body=[]
 for r in rows:
  if r['base']:
   k=r.get('catch') or {};cc=(' Compared with the 24 Nov lists (a catch-up over 18 days, not one day): '+f"{k['cuts']:,} price cuts, average {pct(k['cut_avg'],'none')}, and {k['rises']:,} rises, average {pct(k['rise_avg'],'none')}.") if k.get('cuts') or k.get('rises') else ''
   body.append('<tr><td>'+E(when(r['run']))+'</td><td>'+num(r['priced'])+'</td><td colspan="'+str(len(head)-2)+'" class="muted">'+E('First full search: the starting point for new homes, sold and left the search.'+cc)+'</td></tr>');continue
  ck='<span class="muted">Not checked</span>'
  s=lambda k:num(r.get(k),ck) if 'checked' in r or k not in('sold','withheld','still','gone','unclear') else ck
  g=lambda k:num(r.get(k))
  ins=num(r['inside'])
  nn='<span class="muted">None</span>'
  if full:cells=[g('priced'),g('new'),g('new_seen'),g('new_noaddr'),g('new_crime'),ins,g('cuts'),pct(r.get('cut_avg'),nn),pct(r.get('cut_max'),nn),g('rises'),pct(r.get('rise_avg'),nn),g('left'),s('sold'),s('withheld'),s('still'),s('gone'),s('unclear')]
  else:cells=[g('priced'),g('new'),ins,g('cuts')+('<small class="subline">average '+pct(r['cut_avg'])+'</small>' if r.get('cut_avg') is not None else ''),g('rises')+('<small class="subline">average '+pct(r['rise_avg'])+'</small>' if r.get('rise_avg') is not None else ''),s('sold'),s('gone')]
  body.append('<tr><td>'+E(when(r['run']))+'</td>'+''.join('<td>'+x+'</td>' for x in cells)+'</tr>')
 return '<div class="table-scroll daily"><table><thead><tr>'+''.join('<th>'+E(h)+'</th>' for h in head)+'</tr></thead><tbody>'+''.join(body)+'</tbody></table></div>'
## Quick read (Karthik 17 Dec 2026: "make it visually better so that the user can catch the details within a few seconds ...
## AI also should be able to make sense out of it and it recommend"). Big numbers, small charts and AI's read on top; the
## full tables stay below, folded. Charts are plain SVG (no scripts, no inline styles) like visuals.py. Green = cuts, red = rises.
MOOD={'Softening':'down','Firming':'up','Steady':'flat','Too early to tell':'unknown'}
def _tr(tr,days,k):return next((x for x in (tr or {}).get('rows',[]) if x['days']==days and x['kind']==k),None)
def short_day(run):t=T(run);return t.strftime('%a ')+str(t.day)+t.strftime(' %b')
def tiles(L,tr):
 r=_tr(tr,7,'All');c=r['cur'] if r and r['cur']['tracked'] else None
 def t(cls,label,val,sub):return '<div class="dc-tile '+cls+'"><span>'+E(label)+'</span><strong>'+val+'</strong><small>'+sub+'</small></div>'
 ck='checked' in L
 return '<div class="dc-tiles">'+''.join([
  t('good','New inside your limits',num(L.get('inside')),E(f"{L.get('new') or 0:,} new to the search this morning")),
  t('cut','Price cuts this morning',num(L.get('cuts')),('average '+pct(L['cut_avg'])+', ' if L.get('cut_avg') is not None else '')+E(f"{L.get('rises') or 0:,} rose")),
  t('sold','Sold, found this morning',num(L.get('sold')) if ck else '<span class="muted">Not checked</span>',E(f"{L.get('withheld') or 0} price withheld, {L.get('gone') or 0} off the market") if ck else ''),
  t('trend','Homes that cut in 7 days',(E(f"{c['share']:.1f}%") if c and c['share'] is not None else NA),(E(f"{c['cuts']:,} of {c['tracked']:,}, average ")+pct(c['cut_avg'],'none')) if c else '')])+'</div>'
def cutrise_chart(rows,n=7):
 """Each morning: cuts to the left (green), rises to the right (red), newest at the top."""
 rs=[r for r in rows if not r['base']][:n]
 if not rs:return '<p class="muted">Not available.</p>'
 mx=max(max(r.get('cuts') or 0,r.get('rises') or 0) for r in rs) or 1;W=360;h=30;top=26;H=top+h*len(rs);C=214;S=100
 o=[f'<svg class="dc-chart" viewBox="0 0 {W} {H}" role="img" aria-label="Price cuts and rises each morning"><text x="{C-8}" y="14" text-anchor="end" class="hd">Cuts</text><text x="{C+8}" y="14" class="hd">Rises</text><line x1="{C}" y1="20" x2="{C}" y2="{H}" class="zero-line"/>']
 for i,r in enumerate(rs):
  y=top+i*h;cu=r.get('cuts') or 0;ri=r.get('rises') or 0;wc=S*cu/mx;wr=S*ri/mx
  o.append(f'<g><title>{E(when(r["run"]))}: {cu} price cuts, {ri} rises</title><text x="0" y="{y+15}">{E(short_day(r["run"]))}</text>'
   f'<rect x="{C-wc:.1f}" y="{y+3}" width="{wc:.1f}" height="17" rx="3" class="fill-down"/><text x="{C-wc-5:.1f}" y="{y+16}" text-anchor="end" class="num">{cu}</text>'
   f'<rect x="{C}" y="{y+3}" width="{wr:.1f}" height="17" rx="3" class="fill-up"/><text x="{C+wr+5:.1f}" y="{y+16}" class="num">{ri}</text></g>')
 return ''.join(o)+'</svg>'
def vbar(label,value,mx,text,cls='fill-down',sub=''):
 w=100.0*(value or 0)/mx if mx else 0
 return ('<div class="dc-bar"><span>'+E(label)+('<small>'+sub+'</small>' if sub else '')+'</span><svg viewBox="0 0 100 10" preserveAspectRatio="none" aria-hidden="true">'
  '<rect class="chart-track" width="100" height="10" rx="3"/><rect class="'+cls+'" width="'+f'{w:.1f}'+'" height="10" rx="3"/></svg><strong>'+E(text)+'</strong></div>')
def type_bars(tr):
 rs=[(_tr(tr,7,k),lab) for k,lab in (('House','Houses'),('Townhouse','Townhouses'))]
 if not all(r and r['cur']['tracked'] for r,_ in rs):return '<p class="muted">Not available.</p>'
 mx=max(r['cur']['share'] or 0 for r,_ in rs) or 1
 out=''.join(vbar(lab,r['cur']['share'],mx,f"{r['cur']['share']:.1f}%",sub=E(f"{r['cur']['cuts']} of {r['cur']['tracked']:,} cut, average ")+pct(r['cur']['cut_avg'],'none')+E(f". {r['cur']['rises']} rose.")) for r,lab in rs)
 return '<div class="dc-bars">'+out+'</div><p class="muted">Share of homes in our search that cut their price in the last 7 days.</p>'
def suburb_bars(F,n=6):
 s=(F or {}).get('cuts_by_suburb_last_7_days') or []
 if not s:return '<p class="muted">No cuts in the last 7 days.</p>'
 mx=max(x['homes_cut'] for x in s[:n]) or 1
 return '<div class="dc-bars">'+''.join(vbar(x['suburb'],x['homes_cut'],mx,str(x['homes_cut']),sub='average '+pct(x['average_cut_pct'],'none')+E(f", {x['inside_your_limits']} inside your limits")) for x in s[:n])+'</div><p class="muted">Homes that cut their price, by suburb. Small counts, so read them as hints.</p>'
def ai_card(A,run,full=True):
 """AI's read, saved after each morning search by market_read.py. Shown with its date, model and the facts it used."""
 try:
  import market_read as MR;d=MR.latest()
 except Exception as e:
  print('market read:',type(e).__name__,e,flush=True);d=None
 if not d:return '<div class="dc-ai" id="ai-read"><div class="dc-head"><span class="eyebrow">AI’s read</span></div><p class="muted">Not made yet. The AI writes it after each morning search.</p></div>'
 a=d['read'];site={r['_key']:r for r in A.data()[0]}
 lk=lambda k:('<a href="'+E(A.propurl(k))+'">'+E(site[k]['a'])+'</a>') if k in site else E(k)
 h='<div class="dc-ai" id="ai-read"><div class="dc-head"><span class="eyebrow">AI’s read</span><span class="dc-badge '+MOOD.get(a['momentum'],'unknown')+'">'+E(a['momentum'])+'</span><span class="muted">'+E(when(d['made_at']))+'</span></div>'
 if d['search_run']!=run:h+='<p class="callout">'+E('This read is from the '+when(d['search_run'])+' search. The read for the newest search is not ready yet.')+'</p>'
 h+='<p class="dc-headline">'+E(a['headline'])+'</p><p>'+E(a['read'])+'</p>'
 if full:h+='<p><strong>Momentum:</strong> '+E(a['momentum_why'])+'</p><p><strong>Where the cuts are:</strong> '+E(a['where_cuts'])+'</p>'
 acts=a['actions'] if full else a['actions'][:2];homes=a['homes'] if full else a['homes'][:3]
 if acts:h+='<h3>What the AI suggests</h3><ul class="dc-do">'+''.join('<li><strong>'+E(x['do'])+'</strong> '+E(x['why'])+'</li>' for x in acts)+'</ul>'
 if homes:h+='<h3>Homes worth a look</h3><ol class="dc-homes">'+''.join('<li>'+lk(x['key'])+'<small>'+E(x['why'])+'</small></li>' for x in homes)+'</ol>'
 if d.get('unchecked'):h+='<p class="callout">'+E('A number in this read was not found in the facts: '+', '.join(d['unchecked'])+'. Check it in the tables below.')+'</p>'
 if full:
  F=d['facts'];L=F['latest'];t7=next((x for x in F['trend'] if x['period']=='last 7 days' and x['type']=='All homes'),None)
  items=[('Newest search',f"{F['latest_run']}: {L['new_to_search']} new ({L['new_inside_your_limits']} inside your limits), {L['price_cuts']} cuts, {L['price_rises']} rises, {L['sold_found']} sold found")]
  if t7 and t7['now']:items.append(('Last 7 days',f"{t7['now']['homes_cut']} of {t7['now']['homes_compared']:,} homes cut ({t7['now']['share_cut_pct']}%), {t7['now']['homes_rose']} rose"+(f". The previous 7 days can be compared from about {t7['comparison_ready_about']}." if t7['comparison_ready_about'] else '')))
  items.append(('Homes it could name',f"{len(F['homes_inside_limits_that_cut_last_7_days'])} inside your limits that cut in 7 days, {len(F['new_homes_inside_limits_latest_run'])} new inside your limits"))
  h+='<p class="muted">'+E(a['data_limits'])+'</p><details><summary>Facts the AI used</summary><dl class="facts evidence">'+''.join('<div><dt>'+E(x)+'</dt><dd>'+E(y)+'</dd></div>' for x,y in items)+'</dl><details><summary>Every fact as sent to the AI</summary><pre>'+E(json.dumps(F,indent=1,ensure_ascii=False))+'</pre></details></details>'
 h+='<p class="muted">Written by AI ('+E(d.get('model') or 'Claude')+') from your search database only. '+('Every number was checked against those facts. ' if not d.get('unchecked') else '')+'Advice, not purchase clearance.</p></div>'
 return h
def parts(A,n=5):
 """Home page, split for phones (review 2): (the four number tiles first, the AI's read and charts further down)."""
 try:rows,_,tr=compute(A,True)
 except Exception as e:
  print('daily changes:',type(e).__name__,e,flush=True);return '<section class="panel" id="daily"><h2>Daily changes</h2><p class="muted">Not available right now.</p></section>',''
 L=next((r for r in rows if not r['base']),None)
 if not L:return '<section class="panel" id="daily"><h2>Daily changes</h2><p class="muted">Not available until the second full search.</p></section>',''
 return (('<section class="panel" id="daily"><div class="row"><h2>Daily changes</h2><span class="muted">'+E('Search of '+when(L['run']))+'</span></div>'
  +tiles(L,tr)+'<p><a href="/changes">Open Daily changes</a> · <a href="#market">The AI’s read of the market</a></p></section>'),
  ('<section class="panel" id="market"><h2>The market this morning</h2>'+ai_card(A,L['run'],full=False)
  +'<h3>Cuts and rises, each morning</h3>'+cutrise_chart(rows,n)+trend_line(tr)
  +'<p><a href="/changes">Open Daily changes: AI’s full read, charts, every run and sales by day</a></p></section>'))
def panel(A,n=5):
 """Home page panel in one piece: big numbers, AI's read, cuts and rises chart."""
 a,b=parts(A,n);return a+b
def trend_line(tr):
 """One line for the home page: the last 7 days for all homes."""
 r=next((x for x in (tr or {}).get('rows',[]) if x['days']==7 and x['kind']=='All'),None)
 if not r or not r['cur']['tracked']:return ''
 c=r['cur'];h=next(x['cur'] for x in tr['rows'] if x['days']==7 and x['kind']=='House');t=next(x['cur'] for x in tr['rows'] if x['days']==7 and x['kind']=='Townhouse')
 return ('<p><strong>Last 7 days:</strong> '+E(f"{c['cuts']:,} of {c['tracked']:,} homes cut their price ({c['share']:.1f}%), average {pct(c['cut_avg'],'none')}, and {c['rises']:,} rose. Houses {h['cuts']} cut, townhouses {t['cuts']} cut.")+'</p>')
def page(A):
 rows,by_day,tr=compute(A,True);latest=next((r for r in rows if not r['base']),None)
 b='<div class="heading"><div><h1>Daily changes</h1><p class="muted">'+(E('Newest search: '+when(latest['run'])+'. ') if latest else '')+'The search runs every morning at 5:20. Green is a price cut, red is a rise.</p></div></div>'
 if latest:
  try:
   import market_read as MR;F=MR.facts(A,rows,tr)
  except Exception as e:
   print('market facts:',type(e).__name__,e,flush=True);F=None
  b+=tiles(latest,tr)+ai_card(A,latest['run'])
  b+=('<div class="dc-charts"><section class="panel"><h2>Cuts and rises, each morning</h2>'+cutrise_chart(rows)+'<div class="legend"><span><i class="swatch down"></i> Price cuts</span><span><i class="swatch up"></i> Price rises</span></div></section>'
   +'<section class="panel"><h2>Houses and townhouses, last 7 days</h2>'+type_bars(tr)+'</section>'
   +'<section class="panel"><h2>Where prices were cut, last 7 days</h2>'+suburb_bars(F)+'</section></div>')
 b+='<section class="panel"><h2>Each search run</h2><details><summary>Show every run in a table</summary>'+table(rows,True)+'</details></section>'
 b+=('<section class="panel" id="trend"><h2>Price trend</h2>'+trend_line(tr)+'<details><summary>Show the 7 and 30 day trend table</summary><p class="muted">How many homes in our search cut or raised their price, and by how much, over the last 7 and 30 days to the newest run. '
  'A cut or rise is the lower guide price compared with the home’s previous sighting in our search. It counts in a period only when both sightings fall inside it, so it surely happened then. '
  '“Homes we could compare” are homes seen with a price at least twice in the period. Townhouses include duplexes, semis, terraces and villas. '
  'Our data starts with the 24 Nov lists, and the daily search started on 12 Dec, so the 12 Dec run is one catch-up step over 18 days. One big change moves an average a lot while counts are small.</p>'
  +trend_table(tr)+'</details></section>')
 if latest:
  site={r['_key']:r for r in A.data()[0]}
  lk=lambda k:('<a href="'+E(A.propurl(k))+'">'+E(site[k]['a'])+'</a>') if k in site else E(k)
  items=''.join('<li>'+lk(k)+'</li>' for k in latest['inside_keys'])
  sold=''.join('<li>'+E(x.get('address'))+': '+E(x.get('price_text') or 'price withheld')+', sold '+E(x.get('sold_date'))+'</li>' for x in sorted(latest.get('sold_list') or [],key=lambda x:x.get('sold_date') or '',reverse=True))
  b+='<section class="panel"><h2>Latest run: '+E(when(latest['run']))+'</h2>'
  b+='<details'+(' open' if items else '')+'><summary>New homes inside your limits ('+num(latest['inside'])+')</summary>'+('<ul class="table-links">'+items+'</ul>' if items else '<p class="muted">None.</p>')+'</details>'
  b+='<details><summary>Sold, found by this run ('+num(latest.get('sold'),'not checked')+')</summary>'+('<ul class="table-links">'+sold+'</ul>' if sold else '<p class="muted">None.</p>')+'</details></section>'
 days=by_day[:21]
 b+=('<section class="panel" id="byday"><h2>Sold per day, by the sale date REA shows</h2><details><summary>Show sales by day</summary><p class="muted">Homes from our search that REA now shows as sold. A sale is found only when the home leaves our search, so the last few days can still grow. The first sold check ran on 16 Dec, so earlier days are only the homes still being tracked then.</p>'
  +'<div class="table-scroll"><table><thead><tr><th>Sale date</th><th>Sold</th><th>With price</th><th>Price withheld</th></tr></thead><tbody>'
  +''.join('<tr><td>'+E(dt.date.fromisoformat(d['day']).strftime('%a ')+str(int(d['day'][8:]))+dt.date.fromisoformat(d['day']).strftime(' %b'))+'</td><td>'+num(d['n'])+'</td><td>'+num(d['priced'])+'</td><td>'+num(d['withheld'])+'</td></tr>' for d in days)
  +'</tbody></table></div>'+('<p class="muted">'+str(len(by_day)-len(days))+' older sale dates not shown.</p>' if len(by_day)>len(days) else '')+'</details></section>')
 b+=('<section class="panel"><h2>What each number means</h2><details><summary>Show the meanings</summary><dl class="facts evidence">'
  +''.join('<div><dt>'+E(a)+'</dt><dd>'+E(z)+'</dd></div>' for a,z in [
   ('Homes with a price','Listings in that run’s REA search showing a price. Since 16 Dec REA hides homes with no price, so the total fell from about 1,640 to 1,217 but the priced count is comparable.'),
   ('New to the search','Listings with a price that our search saw for the first time in that run. New to us, not necessarily new on REA.'),
   ('Seen before','New listings at an address we had already seen under an older advert (a relisting).'),
   ('Dropped','New listings the search sets aside before review: no street address (usually a new build or house-and-land package) or a suburb over the crime limit.'),
   ('New inside your limits','New homes that pass the same test as “Every home inside your limits”: '+limits_text()+'. Saved once per run; runs whose review is no longer kept show Not available.'),
   ('Price cuts and rises','Homes whose lower guide price fell or rose since the home was last seen in our search, once per home.'),
   ('Average cut, biggest cut, average rise','The change in the lower guide price as a percent of the previous lower guide, for the homes counted as cuts or rises in that run. A rise can also be a price range changed to one figure.'),
   ('Left the search','Homes that had a price in the previous run and are missing now.'),
   ('Sold, still advertised, off the market','From the sold check, which opens each home that left the search on its own REA page: Sold (with the price or price withheld), still advertised without a price or under offer, or the page is gone (off the market, sale not confirmed). Runs before 16 Dec had no sold check.'),
   ('AI’s read','Written by the AI on this Mac after each morning search, from the figures on this page only. Momentum compares the share of homes cutting and the size of cuts with the previous period once there is one. It is advice, it never changes the ranking, the offers or your limits.'),
  ])+'</dl></details></section>')
 return A.page('Daily changes',b)
