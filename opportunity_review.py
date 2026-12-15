"""Current opportunity ranking: evidence gaps never silently reject good homes."""
import re,datetime,json
import buyer_rules as rules
from listing_facts import address_key
def load_external(root):
 p=root/"data/opportunity_external_guides.json"
 if not p.exists():return {}
 return {address_key(x["address"]):x["evidence"] for x in json.loads(p.read_text())["rows"]}
from price_history import observed_reduction_percent
def assess(d):
 m=d.get('market') or {};f=d.get('fields') or {};g=d.get('guide') or {};age=d.get('building_age') or {}
 get=lambda k:f.get(k,{}).get('value')
 a=age.get('status','UNKNOWN');year=None if a=='CONFLICT' else age.get('year') or get('year')
 size=m.get('property_size') or {};land=(size.get('land') or {}).get('m2')
 val=(m.get('independent_market') or {}).get('valuation') or {}
 hi=g.get('upper_aud');lo=g.get('lower_aud');median=val.get('median_aud')
 red=observed_reduction_percent(d);status=red['status'];gaps=[];advantages=[];cautions=[]
 cuts=red.get('campaigns',[])
 reduction=max((max(0,x.get('lower_reduction_pct',0),x.get('upper_reduction_pct',0)) for x in cuts if x.get('status')=='REDUCED'),default=0)
 external=[x for x in d.get('free_provider_evidence',[]) if x.get('status')=='DATED_GUIDED_PRICE_HISTORY_NOT_CURRENT_GUIDE']
 external+=d.get('external_guide_evidence',[])
 verification_status='LOCAL_REDUCTION_OBSERVED' if status=='REDUCED' else 'EXTERNAL_GUIDE_RECONCILIATION_REQUIRED' if external else 'EARLIER_GUIDE_VERIFICATION_REQUIRED'
 if status!='REDUCED':
  gaps.append('Verify earlier advertised guides via cached records and permitted targeted public sources; no observed reduction is not proof of no reduction.')
 if external:advantages.append('External guide evidence available; reconcile campaign/date and both price endpoints.')
 for e in external:
  if isinstance(e,dict) and e.get('earlier_guide'):advantages.append('External earlier advertised guide: '+e['earlier_guide']+' (original date unverified; '+e['source']+')')
  if isinstance(e,dict) and e.get('reported_reduction_pct') is not None:advantages.append('Indexed provider reports '+str(e['reported_reduction_pct'])+'% reduction; not verified, no dated price endpoints; '+e['source'])
 if reduction:advantages.append(f'Observed asking reduction up to {reduction:.1f}% (one endpoint; same campaign).')
 if not year or a=='CONFLICT':gaps.append('Construction year unknown/conflicting; retain candidate, verify before purchase.')
 elif d.get('category')=='house' and int(year)<1996:cautions.append('Reported pre-1996 house; age preference exception, inspect condition.')
 elif year:advantages.append(f'Construction year {year} ({a.lower()}, not certified unless confirmed).')
 if a=='REPORTED':gaps.append('Reported building year requires confirmation.')
 layout=get('layout') or []
 if len(layout)>1 and isinstance(layout[1],int) and layout[1]>=2:advantages.append('Two or more bathrooms (preference, not minimum).')
 if land:advantages.append(f'{land:g} m² mapped or evidenced lot area; verify title.')
 if not land:gaps.append('Verify individual lot/floor area; do not substitute scheme area.')
 if median and hi and median>hi:advantages.append(f'Guide below area-matched sales median; dwelling differences require review.')
 hot=[n for n in d.get('notes',[]) if n.get('check')=='crime_hotspots' and isinstance(n.get('summary'),dict)]
 hot=sorted(hot,key=lambda n:n.get('date',''),reverse=True)
 official=next((n for n in hot if 'bocsar' in n.get('source','').lower() and len(n['summary'])==11),None)
 high=[];medium=[]
 if official:
  for k,v in official['summary'].items():
   if not isinstance(v,dict):continue
   ds=v.get('mapped_density',[])
   if 'High Density' in ds:high.append(k.split('_202')[0])
   elif 'Medium Density' in ds:medium.append(k.split('_202')[0])
  street='HIGH_AT_POINT' if high else 'NO_HIGH_AT_POINT'
  if high:cautions.append('Mapped high-density contour at address point: '+', '.join(high))
  else:advantages.append('No high-density contour at checked address point; not zero crime.')
 else:
  street='UNKNOWN';gaps.append('Exact address-level hotspot evidence missing.')
 near=d.get('nearby_crime_hotspots') or {}
 if near.get('status')=='CHECKED':
  if near.get('location_scope')=='MATCHED_LOCATION_NOT_UNIT_OR_TITLE_VERIFIED':gaps.append('Hotspot distance is at mapped building location, not verified individual dwelling point.')
  if near.get('categories'):cautions.append('High-density contour within 200m: '+', '.join(near['categories']))
  else:advantages.append('No high-density contour within 200m of mapped location in cached BOCSAR layers; not safety clearance.')
 else:gaps.append('Check distance to nearby high-density contours; point result alone is insufficient.')
 crime=(m.get('crime') or {}).get('vs_nsw_pct')
 if crime is not None and crime>0:
  msg=f'Suburb recorded crime {crime:.1f}% above NSW; assess street evidence, not automatic rejection.'
  if near.get('status')=='CHECKED' and not near.get('categories') and not high:advantages.append(msg+' No nearby high contour found.')
  else:cautions.append(msg)
 if any(not isinstance(x,dict) or x.get('category')!='Construction, land or major work' for x in m.get('condition_words') or []):cautions.append('Condition wording requires inspection; not automatically a renovation bargain.')
 works=list(m.get('works') or [])
 sources=[g.get('raw'),m.get('description'),d.get('description'),get('description'),get('full_card_text')]
 if isinstance(m.get('listing_text'),str):sources.append(m['listing_text'])
 for item in m.get('condition_words') or []:
  sources.append((item.get('context') or item.get('word')) if isinstance(item,dict) else item)
 works=list(dict.fromkeys(works+rules.signals(*sources)))
 severe=bool(works)
 auction=rules.auction_text(d)
 captures=(m.get('outgoing_evidence') or {}).get('description_captures',[])
 partial=bool(captures and not all(x.get('coverage')=='VISIBLE_MAIN_LISTING' for x in captures))
 if partial:gaps.append('Partial description only. Verify full listing and inclusions.')
 unknown_text=not (m.get('listing_text') or m.get('description') or d.get('description'))
 if unknown_text:gaps.append('Listing description unavailable. Confirm existing liveable dwelling, vacancy and repair costs.')
 if auction:cautions.append('Priced auction retained · '+auction+' · verify reserve and outcome.')
 if severe:cautions.append('Construction or major work language · '+', '.join(works))
 if severe:cautions.append('Potential knockdown, unbuilt or major-condition case: separate from move-in-ready opportunities.')
 if not g.get('upper_limit_known_from_ad'):cautions.append('Unbounded/auction guide; executable price not established.')
 if d.get('guide_stale'):gaps.append('Recheck current guide and availability.')
 if not (m.get('outgoing_evidence') or {}).get('annual_total_aud'):gaps.append('Verify annual ownership charges.')
 if not median:gaps.append('Verify comparable completed sales; do not infer a discount.')
 failed=(d.get('strict') or {}).get('failed',[])
 inactive=bool(re.search(r'\bsold\b|under[_ ](?:offer|contract)|withdrawn|off.market',str(d.get('availability','')),re.I))
 hard=bool(d.get('blockers')) or inactive
 # Unknown facts retain a research lane; explicit hard failures do not become purchases.
 if hard:lane='HOLD'
 elif severe:lane='WATCH'
 elif failed:lane='OUTSIDE' if (d.get('negotiation') or {}).get('result')!='RANGE OVER CEILING — WATCH' else 'CONDITIONAL'
 elif auction and lo and lo<=rules.LIMIT:lane='CONDITIONAL'
 elif not g.get('upper_limit_known_from_ad'):lane='WATCH'
 elif (d.get('strict') or {}).get('missing') or cautions or any('Construction year unknown; retain' not in x for x in d.get('review_flags',[])) or street=='UNKNOWN' or near.get('status')!='CHECKED':lane='CONDITIONAL'
 elif unknown_text or partial:lane='VERIFY'
 else:lane='PRIORITY'
 points=rules.evidence_points(d,m)
 score=sum(points.values())
 if points:advantages.append('Score adjustments · '+', '.join(k+' '+format(v,'+.2f') for k,v in points.items()))
 if median and hi and g.get('upper_limit_known_from_ad'):score+=max(-12,min(14,(median-hi)/median*100))
 score+=min(12,reduction)*1.3
 if hi and hi<=rules.PREFERRED and g.get('upper_limit_known_from_ad'):score+=6
 elif lo and lo<=rules.PREFERRED:score+=3
 if land and d.get('category')=='house' and not severe and not unknown_text:score+=min(2,land/300)
 if len(layout)>1 and isinstance(layout[1],int) and layout[1]>=2:score+=3
 if d.get('category')=='house':score+=3
 if year and a!='CONFLICT' and int(year)>=1996:score+=3
 if street=='NO_HIGH_AT_POINT':score+=3
 score-=min(9,len(high)*3)
 score-=min(6,len(near.get('categories',[]))*1.5)
 if m.get('urgency_words'):score+=3
 if severe:score-=25
 if not g.get('upper_limit_known_from_ad') and not auction:score-=12
 if any('Known property-specific' in x or 'legal uncertainty' in x for x in d.get('review_flags',[])):score-=8
 if a=='CONFLICT':cautions.append('Conflicting reported construction years; no single year assumed.')
 return dict(lane=lane,adjustments=points,partial_text=partial,works=works,auction=auction,description_missing=unknown_text,score=round(score,2),advantages=advantages,cautions=cautions,verification=gaps,price_history_status=status,price_verification_status=verification_status,external_guide_evidence=external,street_crime=street,high_at_point=high,medium_at_point=medium,nearby=near,suburb_crime_pct=crime,age_status=a,year=year,land_m2=land)
def render(report,E):
 ds=list(report['dossiers'].values())
 ds=[d for d in ds if d.get('opportunity') and d['opportunity']['lane'] in rules.ORDER]
 ds.sort(key=rules.sortkey)
 out=['<h2>Evidence-ranked opportunities — 3/1/1 minimum</h2><p>Research order only. VERIFY means the description is missing or incomplete on an otherwise high-ranking home. Check condition and possession before relying on any price. Missing price history or age never excludes a dwelling; known older houses and crime cautions are conditional. Two bathrooms preferred. No purchase clearance.</p>']
 out.append('<p>Scores reward evidence of value and the preferred budget. Smaller adjustments reflect trip time, the walking route, morning bus departures, available catchment scores and reported costs. Missing costs and school scores remain unknown.</p>')
 for lane in rules.ORDER:
  seq=[d for d in ds if d['opportunity']['lane']==lane]
  out.append(f'<details open><summary>{E(lane)} — {len(seq)} homes</summary><div class="scroll"><table><tr><th>Property / guide</th><th>Value evidence</th><th>Risks and verification</th></tr>')
  for d in seq:
   q=d['opportunity'];url=d.get('fields',{}).get('url',{}).get('value','');link='<a href="'+E(url)+'">'+E(d['address'])+'</a>' if url.startswith('https://') else E(d['address'])
   out.append('<tr><td>'+link+'<br>'+E(d['guide'].get('raw'))+'<br>Research score '+str(q['score'])+'</td><td>'+E(' · '.join(q['advantages']) or 'Evidence pending')+'</td><td>'+E(' · '.join(q['cautions']+q['verification']))+'</td></tr>')
  out.append('</table></div></details>')
 return ''.join(out)
