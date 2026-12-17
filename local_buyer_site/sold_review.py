"""What was actually recorded before a REA sale. Separate from retrospective modelling."""
from datetime import date, datetime
from html import escape
from statistics import median
from zoneinfo import ZoneInfo

SYDNEY=ZoneInfo('Australia/Sydney')
E=lambda v:escape(str(v if v is not None else ''),quote=True)

def amount(x):
    return x if type(x) is int and x>0 else None

def money(x):
    return f'${x:,}' if amount(x) else 'Not recorded'

def when(value, *, clock=False):
    try:
        if clock and isinstance(value,str) and 'T' in value:
            d=datetime.fromisoformat(value)
            if d.tzinfo:
                t=d.astimezone(SYDNEY)
                return t.strftime('%d %b %Y, %I:%M %p').lstrip('0').replace(' 0',' ').replace('AM','am').replace('PM','pm')
        return date.fromisoformat(value).strftime('%d %b %Y').lstrip('0')
    except (TypeError,ValueError):
        return 'date not recorded'

def delta(sold,old):
    if not (amount(sold) and amount(old)):return ''
    if sold==old:return 'At this figure'
    return f'{money(abs(sold-old))} '+('above' if sold>old else 'below')

def guide_band(guide):
    if not guide:return None
    lo,hi=amount(guide.get('lo')),amount(guide.get('hi'))
    if lo and hi and lo<=hi:return lo,hi
    return None

def guide_words(guide):
    band=guide_band(guide)
    if band:
        lo,hi=band
        return money(lo) if lo==hi else money(lo)+'–'+money(hi)
    if guide and amount(guide.get('lo')):
        return money(guide['lo'])+' lower end · upper not recorded'
    return 'Not captured before the sale'

def guide_result(sold,guide):
    if not amount(sold):return None,'Price undisclosed · no gap'
    band=guide_band(guide)
    if not band:return None,'No complete earlier guide to compare'
    lo,hi=band
    if sold<lo:return 'below',money(lo-sold)+(' below guide' if lo==hi else ' below guide floor')
    if sold>hi:return 'above',money(sold-hi)+(' above guide' if lo==hi else ' above guide ceiling')
    if lo==hi:return 'inside','At the guide'
    if sold==lo:return 'inside','At the bottom of guide'
    if sold==hi:return 'inside','At the top of guide'
    return 'inside','Inside guide · '+money(sold-lo)+' above its floor'

def sale_row(raw):
    s=raw.get('_sold',raw)
    return {**s,'listing_id':str(s.get('listing_id') or s.get('id') or ''),
            'sold_price':amount(s.get('sold_price',s.get('price'))) if s.get('status')=='SOLD' else None,
            'source_url':s.get('source_url',s.get('url')),
            'recorded_at':s.get('recorded_at') or s.get('check_done')}

def key(s):
    return s.get('dwelling_key',''),str(s.get('listing_id') or ''),s.get('sold_date','')

def models(A,rows):
    import sold_program_history as PH,sold_ai_history as AIH
    sales=[sale_row(r) for r in rows]
    if not sales:return []
    program=PH.build(A,sales);ai=AIH.build(A,sales)
    return [{'sale':s,**program.get(key(s),{}),'ai':ai.get(key(s))} for s in sales]

def detail_label(assessment):
    if not assessment:return 'Program rating not recorded before sale'
    rank=assessment.get('rank')
    group=assessment.get('group')
    points=assessment.get('points')
    reasons={'Under offer':'Under offer','Range over $1m':'Guide above the ceiling','Auction or open guide':'Auction / open guide',
             'Status or occupancy':'Availability or occupancy','Commute over limit':'Commute too long','Verify first':'Verify first',
             'Hold':'On hold','Title or attached':'Title / attached dwelling','Works or land':'Major works / land'}
    text=f'{rank} rank' if rank else 'Not ranked'+(' · '+reasons.get(group,str(group)) if group and group not in ('House','Townhouse') else '')
    if type(points) in (int,float):text+=f' · {points:g} points'
    return text

def ai_rating(ai):
    if not ai:return '<span class="rating ai-rating"><b>AI rating</b> Not recorded before sale</span>'
    rank=ai.get('rank')
    dates=when(ai.get('at') or ai.get('date'),clock=False)
    prefix=f' · AI rank {rank}' if type(rank) is int and rank>0 else ''
    if dates=='date not recorded':dates=when(ai.get('date'))
    return '<span class="rating ai-rating"><b>AI rating</b> '+E(ai.get('fit'))+E(prefix)+' · '+E(dates)+'</span>'

def rating_rows(model):
    a=model.get('assessment')
    ai=model.get('ai')
    d=when(a.get('at'),clock=True) if a else None
    return ('<div class="ratings sold-ratings">'+ai_rating(ai)
            +'<span class="rating program-rating"><b>Program rating</b> '+E(detail_label(a))
            +(f'<small>{E(d)}</small>' if d else '')+'</span></div>')

def number_block(label,value,sold):
    cmp=delta(sold,value)
    return (f'<div><dt>{E(label)}</dt><dd><strong>{E(money(value))}</strong>'
            +(f'<small>Sale {E(cmp.lower())}</small>' if cmp else '')+'</dd></div>')

def value_block(p,sold):
    est=amount(p.get('fair'))
    lo,hi=amount(p.get('fair_low')),amount(p.get('fair_high'))
    if not est and not (lo and hi and lo<=hi):
        return '<p class="sold-value"><b>Program fair value:</b> Not recorded in this snapshot.</p>'
    confidence=p.get('fair_conf')
    conf=f' · {confidence.lower()} confidence' if isinstance(confidence,str) and confidence in ('Low','Medium','High') else ''
    point='Value point '+money(est)+conf if est else 'Value point not recorded'
    d=delta(sold,est)
    line=f'{point}'+(f' · sale {d.lower()}' if d else '')
    if lo and hi and lo<=hi:
        line+=f'. Range {money(lo)}–{money(hi)}'
        if amount(sold):line+=' · sale '+('inside range' if lo<=sold<=hi else 'below range' if sold<lo else 'above range')
    return '<p class="sold-value"><b>Program fair value:</b> '+E(line)+'.</p>'

def offer_block(model):
    p=model.get('snapshot')
    sold=model['sale'].get('sold_price')
    ai=model.get('ai')
    if p:
        recorded=when(p.get('recorded_at'),clock=True) if p.get('recorded_at') else when(p.get('saved_on'))
        mode=p.get('tier')
        name={'open':'Program numbers saved while ranked', 'under_offer':'Program scenario recorded while under offer',
              'scenario':'Program scenario, not an actionable recommendation'}.get(mode,'Program numbers')
        caveat={'open':'Dated figures, not an offer that was made.',
                'under_offer':'Already under offer. These were reference figures, not buy advice.',
                'scenario':'Outside active ranking criteria. These figures were not buy advice.'}.get(mode,'')
        group=p.get('assessment',{}).get('group')
        if group=='Range over $1m':caveat='Guide exceeded the $1m ceiling at this capture. Not buy advice.'
        cells=[]
        for label,k in (('Opening','offer_first'),('Aim','offer_aim'),('Walk-away','walk_away')):
            cells.append(number_block(label,p.get(k),sold))
        program=('<div class="sold-numbers"><p class="sold-scenario-title"><strong>'+E(name)+'</strong> · '+E(recorded)+'.</p>'
                 +'<p class="sold-scenario-note">'+E(caveat)+'</p><dl class="sold-number-grid">'+''.join(cells)+'</dl>'
                 +value_block(p,sold)+'</div>')
    else:
        program='<p class="sold-scenario-note"><b>Program opening, aim, walk-away and value:</b> No matching snapshot saved before the sale.</p>'
    target=amount(ai.get('target')) if ai else None
    if target:
        d=delta(sold,target)
        ai_note='<p class="sold-ai-target"><b>AI target:</b> '+E(money(target))+(f' · sale {E(d.lower())}' if d else '')+'</p>'
    else:
        ai_note='<p class="sold-ai-target"><b>AI target:</b> No independent amount recorded before sale.</p>'
    return program+ai_note

def panel(model):
    """Compact same-run comparison; every core available number is visible, not behind Details."""
    guide=model.get('guide');s=model['sale'];sold=s.get('sold_price')
    bucket,comp=guide_result(sold,guide)
    when_guide=when(guide.get('seen_at'),clock=True) if guide else ''
    ad=guide.get('state') if guide else ''
    guide_doc=(f'<p class="sold-source">REA capture: {E(when_guide)} Sydney · {E(ad)}.</p>' if guide else '')
    return ('<section class="sold-decision" aria-label="What was known before the sale">'
            +'<div class="sold-guide-row"><div><b>Last verified earlier guide</b><strong>'+E(guide_words(guide))+'</strong></div>'
            +'<p class="sold-guide-gap" data-bucket="'+E(bucket or 'unknown')+'">'+E(comp)+'</p></div>'
            +guide_doc+rating_rows(model)+offer_block(model)+'</section>')

def summary(ms, *, scope='this search run'):
    """Cohort summary. Guide alignment is not model accuracy, and scenario gaps do not calibrate performance."""
    if not ms:return ''
    sales=[m['sale'] for m in ms]
    priced=sum(amount(s.get('sold_price')) is not None for s in sales)
    guides=sum(bool(m.get('guide')) for m in ms)
    buckets=[guide_result(m['sale'].get('sold_price'),m.get('guide'))[0] for m in ms]
    comparable=sum(x is not None for x in buckets)
    n=open_count=0
    fair_errors=[];aim_hits=[]
    for m in ms:
        p=m.get('snapshot') or {}
        if p.get('tier') in ('under_offer','scenario'):n+=1
        sold=m['sale'].get('sold_price')
        if p.get('tier')!='open' or not amount(sold):continue
        if amount(p.get('fair')):fair_errors.append(100*abs(p['fair']-sold)/sold)
        if amount(p.get('offer_aim')):aim_hits.append(sold<=p['offer_aim'])
        if amount(p.get('fair')) or amount(p.get('offer_aim')):open_count+=1
    ai_count=sum(bool(m.get('ai')) for m in ms)
    text=f'{len(ms)} REA sales found · {priced} prices reported'
    if priced<len(ms):text+=f' · {len(ms)-priced} undisclosed'
    guide=f'{guides} of {len(ms)} have an earlier exact-listing guide.'
    if comparable:
        guide+=f' Of {comparable} with both numbers, {buckets.count("inside")} sold at or within guide'
        for kind in ('below','above'):
            count=buckets.count(kind)
            if count:guide+=f', {count} {kind}'
        guide+='.'
    else:guide+=' No complete guide and sale-price pairs to compare.'
    prog=(f'{open_count} open-listing Program comparison'+('s' if open_count!=1 else '')+' with a reported price.'
          if open_count else 'No open-listing Program figures qualify for an accuracy check.')
    if n:prog+=f' {n} clearly separate reference scenario'+('s' if n!=1 else '')+' shown.'
    ai=f'{ai_count} verifiable pre-sale AI review'+('s' if ai_count!=1 else '')+'.' if ai_count else 'No AI reviews verified before these sale dates.'
    # Use separate denominators: forecast accuracy and offer outcomes answer different questions.
    out='<section class="sold-review-summary" aria-label="Decision review summary"><h3>How did our numbers compare?</h3><p class="sold-cohort">'+E(text)+'</p>'
    out+='<p><b>Guides:</b> '+E(guide)+' This measures asking guides, not model accuracy.</p><p><b>Advice evidence:</b> '+E(prog+' '+ai)+'</p>'
    if fair_errors:out+='<p>Saved Program value point · '+E(f'{len(fair_errors)} case' + ('s' if len(fair_errors)!=1 else '') + f', {median(fair_errors):.1f}% median absolute gap. Descriptive only.')+'</p>'
    if aim_hits:out+='<p>Saved Program aim · '+E(f'{sum(aim_hits)} of {len(aim_hits)} sold at or below the aim.')+'</p>'
    return out+'<p class="sold-source">Only campaign-matched evidence saved before the REA sale date for '+E(scope)+'. Same-day, later and retrospective estimates do not count.</p></section>'

