"""Private, locally rendered Sydney geography with clickable suburb markers."""
from pathlib import Path
import json,math,collections
from urllib.parse import urlencode
ROOT=Path(__file__).resolve().parent.parent
HERE=Path(__file__).resolve().parent
W,H=1040,790
WEST,EAST,SOUTH,NORTH=150.38,151.33,-34.19,-33.48
def project(lon,lat):
 return ((lon-WEST)/(EAST-WEST)*W,(NORTH-lat)/(NORTH-SOUTH)*H)
def locations():
 data=json.loads((ROOT/'data/suburb_discovery_universe.json').read_text())
 groups=collections.defaultdict(list)
 for r in data['rows']:
  if r.get('government_locality_confirmed') and isinstance(r.get('lat'),(int,float)) and isinstance(r.get('lon'),(int,float)):
   groups[r['suburb'].casefold()].append((r['lon'],r['lat']))
 return {k:next(iter(set(v))) for k,v in groups.items() if len(set(v))==1}
def paths(g):
 polys=[g['coordinates']] if g['type']=='Polygon' else g['coordinates']
 return ' '.join('M '+' L '.join(f'{x:.1f} {y:.1f}' for x,y in [project(*p[:2]) for p in ring])+' Z' for poly in polys for ring in poly if len(ring)>3)
def render(cc,display,base,selected=''):
 loc=locations();valid=[];missing=[]
 for name,z in display:
  pt=loc.get(name.casefold())
  if pt:valid.append((name,z,project(*pt)))
  else:missing.append(name)
 # Dynamic fit includes every matched point, with a Sydney eastern context.
 pts=[p for _,_,p in valid]+[project(151.21,-33.87)]
 if pts:
  x0=min(x for x,y in pts)-45;y0=min(y for x,y in pts)-45
  x1=max(x for x,y in pts)+45;y1=max(y for x,y in pts)+45
 else:x0,y0,x1,y1=0,0,W,H
 # Preserve aspect ratio and leave space for city reference.
 width=max(x1-x0,380);height=max(y1-y0,280)
 width=max(width,height*1.35);height=max(height,width/1.35)
 x0=(x0+x1-width)/2;y0=(y0+y1-height)/2
 full=f'{x0:.2f} {y0:.2f} {width:.2f} {height:.2f}'
 initial=full
 if selected and (pt:=loc.get(selected.casefold())):
  x,y=project(*pt);initial=f'{x-165:.2f} {y-122:.2f} 330 244'
 out=['<section class="panel suburb-map-panel"><div class="row"><div><h2>Sydney price-movement map</h2><p class="muted">Explore tracked suburbs geographically · click a marker for its properties.</p></div><span class="map-coverage">'+str(len(valid))+' / '+str(len(display))+' suburbs mapped</span></div>',
 '<div class="map-toolbar"><div class="map-controls"><button type="button" data-map-action="in" aria-label="Zoom in">+</button><button type="button" data-map-action="out" aria-label="Zoom out">−</button><button type="button" data-map-action="reset">Fit all</button><button type="button" data-map-action="west">Western Sydney</button><button type="button" data-map-action="south">South-west</button></div><span class="muted">Drag the background to pan · zoom buttons · hover for details</span></div>',
 '<div class="map-canvas"><svg id="suburb-map" class="suburb-map" viewBox="'+initial+'" data-full="'+full+'" role="group" aria-label="Sydney suburb map. Click a suburb to open its price history."><rect x="-3000" y="-3000" width="7000" height="7000" class="map-water"/>']
 geo=json.loads((HERE/'map_geometry.json').read_text())
 for f in geo['features']:
  out.append('<path class="map-boundary" fill-rule="evenodd" d="'+paths(f['geometry'])+'"><title>'+cc.E(f['name'].title())+' council area</title></path>')
 for name in ('Penrith','Parramatta','Liverpool','Campbelltown','Bankstown','Sydney','Windsor','Katoomba'):
  if (p:=loc.get(name.casefold())):
   x,y=project(*p);out.append(f'<g class="map-reference"><circle cx="{x:.1f}" cy="{y:.1f}" r="2.8"/><text x="{x+6:.1f}" y="{y-7:.1f}">{cc.E(name)}</text></g>')
 # Largest markers first so small ones remain clickable; label only selected and largest opportunities.
 labels=set(k for k,z,p in sorted(valid,key=lambda q:-q[1]['down'])[:8])
 if selected:labels.add(selected)
 used=[]
 for name,z,(x,y) in sorted(valid,key=lambda q:-q[1]['n']):
  col='down' if z['down']>z['up'] else 'up' if z['up']>z['down'] else 'flat'
  radius=5.5+math.sqrt(z['n'])*1.65
  title=f"{name}: {z['n']} tracked homes; {z['down']} decreases, {z['up']} increases, {z['flat']} no recorded change, {z['unknown']} unknown."
  href='/suburbs?'+urlencode(dict(base,suburb=name))
  out.append(f'<a class="map-marker {col}'+(' selected' if name==selected else '')+'" href="'+cc.E(href)+'" aria-label="'+cc.E(title)+'" data-summary="'+cc.E(title)+'">'+f'<title>{cc.E(title)}</title><circle cx="{x:.2f}" cy="{y:.2f}" r="{radius:.2f}" class="fill-{col}"/><text x="{x:.2f}" y="{y:.2f}" dy=".34em" text-anchor="middle">{z["down"] if col=="down" else z["up"] if col=="up" else z["n"]}</text></a>')
  if name in labels:
   for dy in (-radius-4,radius+12):
    xx,yy=x+radius+3,y+dy
    if not any(abs(xx-a)<95 and abs(yy-b)<15 for a,b in used):
     used.append((xx,yy));out.append(f'<text x="{xx:.1f}" y="{yy:.1f}" class="map-label">{cc.E(name)}</text>');break
 out.append('</svg><div id="map-tooltip" class="map-tooltip" aria-live="polite">Select or hover over a suburb marker.</div></div>')
 out.append('<div class="legend map-legend"><span><i class="swatch down"></i>More net decreases than increases</span><span><i class="swatch up"></i>More net increases than decreases</span><span><i class="swatch flat"></i>Equal / no observed movement</span><span>Marker size = tracked homes; number = prevailing direction count (grey = all homes)</span></div><p class="chart-caption">Local geographic map: cached NSW council outlines and community suburb centre coordinates, not exact property pins or street navigation. Marker colour reflects the selected listing sample, not suburb-wide sold-price performance.</p>')
 if missing:out.append('<p class="muted">Not mapped (no unique cached centre): '+cc.E(', '.join(missing))+'</p>')
 out.append('<script src="/suburb-map.js" defer></script></section>')
 return ''.join(out)
