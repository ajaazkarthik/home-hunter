"""Render sourced new-build research as separate leads, never as verified detached homes."""
import csv,datetime,hashlib
def age_display(record,year):
    built=record.get('year')
    if isinstance(built,int) and not isinstance(built,bool) and 1800<=built<=year:
        return f'{built} · ~{year-built} years'
    return 'Unknown'
def render(doc,reports,page,E,link,detail_table):
    items=doc.get('new_homes',[])
    cols=['Property / lot','Region','Stage / type','Advertised price','Bed/bath/car','Land','Builder / source','Evidence / cautions']
    rows=[];csv_rows=[]
    for x in items:
        name=x['address'];id=hashlib.sha256(('new:'+name).encode()).hexdigest()[:16]+'.html'
        low,high=x['low'],x['high']
        price=f'${low:,}'+(f'–${high:,}' if low!=high else '')
        layout='/'.join(str(x[k]) for k in ('beds','baths','cars'))
        land=f"{x['land']:g} m²" if x.get('land') else 'Unknown'
        details=[x['region'],x['category'],price,layout,land,x['builder'],x['notes']]
        rows.append('<tr><td><a href="property_details/'+id+'">'+E(name)+'</a></td>'+''.join('<td>'+E(v)+'</td>' for v in details)+'</tr>')
        body='<p><a href="../buyer_dashboard.html#new-homes">← New-home comparison</a></p><h1>'+E(name)+'</h1><section>'+detail_table(['Field','Evidence'],list(zip(cols[1:],details))+[['Year built / age','Not independently confirmed; planned homes have no completed age'],['Observed date',x['checked_on']],['Flood/bushfire','Unknown — exact parcel and mapping needed'],['Nearest train / commute','Unknown — exact coordinates and TfNSW itinerary required'],['Availability','Not directly confirmed'],['Total turnkey cost','Unknown until written itemised contract']])+'<p>'+link(x['url'],'Original listing or builder offer')+'</p></section><section><h2>New-home checks</h2><p>Confirm land registration and exact lot, detached vs strata/community title, occupation certificate for completed homes, completion date for unfinished builds, fixed-price scope, site/soil costs, retaining walls, driveway, landscaping, fencing, service connections, incentives and variations, builder licence/insurance, school, hazard and commute checks. For a new dwelling, distinguish land-only historical sales from completed-home comparisons.</p></section>'
        (reports/'property_details'/id).write_text(page(name,body),encoding='utf8')
        csv_rows.append({**x,'detail_page':'property_details/'+id})
    if csv_rows:
        with (reports/'new_home_summary.csv').open('w',newline='',encoding='utf8') as f:
            w=csv.DictWriter(f,fieldnames=list(csv_rows[0]));w.writeheader();w.writerows(csv_rows)
    return '<section id="new-homes"><h2>New homes and house-and-land packages — '+str(len(items))+' researched leads</h2><p>Separate from established-house shortlist. Prices subject to written confirmation; some locations are distant, and no new-home lead has passed the 90-minute commute or legal-title gate. Not a complete or live feed. <a href="new_home_summary.csv">Download new-home CSV</a></p><div class="scroll"><table><thead><tr>'+''.join('<th>'+E(c)+'</th>' for c in cols)+'</tr></thead><tbody>'+''.join(rows)+'</tbody></table></div></section>'
