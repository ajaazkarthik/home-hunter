"""Facts for the AI ranking, one line per home, WITHOUT the program's rank or points so they cannot influence the AI.
python3 ai_packets.py            every home that could suit the buyer
python3 ai_packets.py KEY KEY    full facts and the advert for chosen homes"""
import re,sys,hashlib,json
from pathlib import Path
import fair_value as FV,seller as SP,negotiate as N,hazard as HZ,glance as G,sold as S,evidence as EV
import datetime as dt
A=None  # the website module, set by site(); importing it here would be circular
def site():
 global A
 if A is None:
  import server
  A=server
 return A
GROUPS=('House','Townhouse','Title or attached','Verify first')
def pool(rr):return [r for r in rr if r['active'] and r['g'] in GROUPS and (r['hi'] or r['lo'] or 9e9)<=N.D['limit']]
def digest(r):
 """Changes when the price, sale status or main facts change, so an old AI opinion can be marked out of date."""
 return hashlib.sha256(json.dumps([r['lo'],r['hi'],r['g'],r['active'],r['b'],r['yr'],r['trip'],bool(r['auction'])],default=str).encode()).hexdigest()[:12]
def line(r):
 site()
 f=lambda l:HZ.field(r,l);z=FV.of(A,r);c=G.crime(r);t=dt.date.fromisoformat(N.D['as_of']);n,least=N.days_listed(r,t)
 rt=r.get('ratings') or [None,None];own=S.of(A,r) if hasattr(S,'of') else None
 b=[r['_key'],r['t'],f"{(r['lo'] or 0)//1000}-{(r['hi'] or r['lo'])//1000}k",'/'.join(map(str,r['b'])),f"{r['trip']}min",
  f"sch {rt[0] or '?'}|{rt[1] or '?'}",
  'crime '+('?' if not c else f"{c[2]:+.0f}% at:{'?' if c[0] is None else ','.join(c[0]) or '-'} near:{'?' if c[1] is None else ','.join(c[1]) or '-'}"),
  f"built {r['yr'] or '?'} {r.get('_agenote') or ''}".strip(),
  'land '+(re.search(r'recorded ([\d.]+|unknown)',f('Title & area')) or [0,'?'])[1],
  (f"est {z['est']//1000:.0f}k {z['conf']} {100*((r['lo']+(r['hi'] or r['lo']))/2/z['est']-1):+.0f}%" if z else 'est ?'),
  f"cut {(r.get('_history') or {}).get('net_pct') or 0}% days {n}{'+' if least else ''}",
  'map '+f('Map screening').split(' · official')[0].replace('no point hit','none').replace('Flood ','F:').replace('bushfire ','B:')]
 road=re.search(r'nearest major road (.*?) ([\d.]+) m',f('Road hierarchy and proximity'));st=re.search(r'(\w[\w ]*) Station.*?([\d.]+) min est',f('Transport'))
 ln=re.search(r'Nearest mapped line (\d+) m',f('Mapped electricity lines within 1 km'))
 if st:b.append(f"stn {st[2]}min")
 if road and float(road[2])<60:b.append(f"MAJOR ROAD {road[2]}m")
 if ln and int(ln[1])<100:b.append(f"powerline {ln[1]}m")
 fee=f('Annual charges');
 if re.search(r'Strata \$',fee):b.append(re.search(r'Strata \$[\d,.]+[^·]*',fee)[0].strip())
 w=[x for x in (r['warn'] or '').split(' · ') if not re.match('Construction year unv|Check title|High density|Nearby high|Resolve flood|two-way|Limited int',x)]
 if w:b.append('! '+'; '.join(w)[:120])
 if r['g'] in('Title or attached','Verify first'):b.append('['+r['g']+']')
 return ' ; '.join(b)
def advert(r):
 p=site().ROOT/'data/listing_descriptions/homes'
 for f in p.glob(re.sub(r'[^a-z0-9]+','-',r['_key']).strip('-')+'*.md'):
  s=f.read_text();i=s.find('## Latest description');j=s.find('\n## ',i+5);s=s[i:j if j>0 else None]
  return re.split(r'(?i)disclaimer|we have been furnished|all information',s.split('\n',3)[-1])[0].strip()[:1900]
 return 'no advert text'
if __name__=='__main__':
 rr,_=site().data()
 if sys.argv[1:]:
  for r in rr:
   if r['_key'] in sys.argv[1:]:print('\n#####',line(r));print('last sale',S.line(A,r) and re.sub('<[^>]+>',' ',S.line(A,r)),'| seller',[x for x,_ in (N.of(A,r).get('pressure') or {}).get('signs',[])]);print(advert(r))
 else:
  for r in sorted(pool(rr),key=lambda r:(r['t'],r['hi'] or r['lo'],r['_key'])):print(line(r))
