#!/usr/bin/env python3
"""Write the twice-weekly report: index.html (summary table + one dossier per home), homes.csv, excluded.csv,
and a short summary.md. Output: reports/twice_weekly_search/YYYYMMDD_HHMM/ and reports/twice_weekly_search/latest/."""
import csv, html, shutil, sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent.parent))
from twice_weekly.common import DATA, REPORTS, load, now

E = lambda x: html.escape(str(x if x is not None else ''))
def m(v):
    return f"${v:,.0f}" if isinstance(v, (int, float)) and v else '—'

CSS = """body{font:14px/1.45 -apple-system,Segoe UI,sans-serif;margin:24px;color:#222;max-width:1200px}
h1{font-size:22px}h2{font-size:17px;margin:0 0 6px}table{border-collapse:collapse;width:100%}
td,th{border-bottom:1px solid #ddd;padding:4px 6px;text-align:left;vertical-align:top;font-size:13px}
th{background:#f4f4f4;position:sticky;top:0}.home{border:1px solid #ccc;border-radius:8px;padding:14px;margin:18px 0}
.flag{display:inline-block;background:#fff3cd;border:1px solid #e0c060;border-radius:10px;padding:0 7px;margin:0 4px 2px 0;font-size:12px}
.muted{color:#777}.grid{display:grid;grid-template-columns:1fr 1fr;gap:10px 24px}.neg{background:#eef6ee;padding:8px;border-radius:6px}
details{margin-top:4px}"""

def hz(h, k):
    v = (h.get('hazards') or {}).get(k)
    if not v:
        return 'not checked (no exact address point yet)'
    st = v['status']
    return ('mapped: ' + ', '.join(v['features'][:2])) if st.startswith('MAPPED') else 'not mapped at the address point' if st.startswith('NO ') else st

def dossier(i, h):
    n, cr, ss, tr, sc, det, hist = h['negotiation'], h['crime'] or {}, h['suburb_sales'] or {}, h['suburb_trend'] or {}, h.get('schools') or {}, h['detail'], h['history']
    out = [f"<div class='home' id='h{i}'><h2>{i}. <a href='{E(h['url'])}'>{E(h['address'])}</a></h2>",
           f"<div>{E(h['kind'].title())} ({E(h.get('property_type'))}) · {E(h['beds'])} bed · {E(h['baths'])} bath · {E(h['cars'])} car · "
           f"{E(h['commute_min'])} min to Parramatta by public transport</div>",
           '<div>' + ''.join(f"<span class='flag'>{E(f)}</span>" for f in h['flags']) + '</div><div class="grid">']
    out.append(f"<div><b>Guide now:</b> {E(h['price_text'] or 'not shown')}<br><b>Price history (our records):</b> " +
               ('; '.join(f"{E(c['seen_at'])} {E(c['price_text'])}" for c in hist['changes']) or 'first seen today') +
               (f"<br><b>Drop since first seen:</b> {hist['drop_pct']}%" if hist['drop_pct'] else '') +
               f"<br><b>Days on market:</b> {hist['days_seen']}" + (f" (listed {E(hist.get('date_listed'))})" if hist.get('date_listed') else ' (from our records)') +
               f"<br><b>Past registered sales of this home:</b> " +
               ('; '.join(f"{E(s['contract'][:7])} {m(s['price'])}" for s in h['own_sales']) or 'none found in 6 years of NSW sales') + '</div>')
    out.append(f"<div><b>Suburb recent {E(h['kind'])} sales</b> ({E(ss.get('months'))} months, {E(ss.get('count'))} sales): median {m(ss.get('median'))}, "
               f"middle half {m(ss.get('p25'))}–{m(ss.get('p75'))}<br><span class='muted'>{E(ss.get('note'))}</span><br>"
               f"<b>12-month trend:</b> {E(tr.get('change_pct'))}% (median {m(tr.get('median_last_12m'))} vs {m(tr.get('median_prior_12m'))})"
               "<details><summary>Latest comparable sales</summary>" +
               '<br>'.join(f"{E(s['contract'])} {E(s['address'])} {m(s['price'])}" for s in ss.get('latest', [])) + '</details></div>')
    out.append(f"<div><b>Suburb crime:</b> {cr.get('rate_per_100k', '—'):,} per 100k ({'+' if (cr.get('vs_nsw_pct') or 0) > 0 else ''}{E(cr.get('vs_nsw_pct'))}% vs NSW)"
               f"{' <span class=muted>(small population, rate is noisy)</span>' if cr.get('small_population_warning') else ''}</div>"
               if cr else "<div><b>Suburb crime:</b> not matched in BOCSAR data, check manually</div>")
    sp, sh = sc.get('primary'), sc.get('secondary')
    out.append('<div><b>Nearest public schools</b> (straight line, not catchment): ' +
               (f"{E(sp['school'])} {sp['km']} km, ICSEA {E(sp['ICSEA'])}" if sp else '—') + '; ' +
               (f"{E(sh['school'])} {sh['km']} km, ICSEA {E(sh['ICSEA'])}" if sh else '—') +
               f"<br><b>Flood / bushfire maps:</b> {E(hz(h, 'flood'))} / {E(hz(h, 'bushfire'))}"
               f"<br><span class='muted'>Located by {E((h.get('location') or {}).get('how'))}</span></div>")
    if det:
        cw = det['condition_words']; uw = det['urgency_words']
        out.append('<div><b>Condition (from listing wording only):</b> ' +
                   ('; '.join(f"{E(w.get('category') or w['word'])}: “{E(w['context'])}”" for w in cw) if cw else 'no structural, mould, damp, termite or renovation words') +
                   f"<br><b>Seller pressure wording:</b> " + ('; '.join(f"“{E(w['context'])}”" for w in uw) if uw else 'none') + '</div>')
        out.append(f"<div><b>Strata:</b> {E(det.get('strata') or '—')} · <b>Council:</b> {E(det.get('council_rates') or '—')} · "
                   f"<b>Land:</b> {E(det.get('land_size_text') or '—')}<br><b>Auction:</b> {E(det.get('auction_text') or h.get('auction') or '—')}"
                   f"<details><summary>Listing description</summary>{E(det['description_excerpt'])}</details></div>")
    else:
        out.append("<div class='muted'>Listing description not read yet; it is read on the next run (a set number per run).</div><div></div>")
    out.append('</div>')
    if n.get('available'):
        out.append(f"<div class='neg'><b>Negotiation estimate:</b> about {n['room_pct']}% off {m(n['reference_price'])} → target {m(n['target_price'])}, "
                   f"opening offer {m(n['opening_offer'])}. " + (E(n.get('cap_note', ''))) +
                   '<ul>' + ''.join(f'<li>{E(r)}</li>' for r in n['reasons']) + f"</ul><span class='muted'>{E(n['note'])}</span></div>")
    else:
        out.append(f"<div class='neg'>Negotiation estimate unavailable: {E(n.get('why'))}</div>")
    out.append('</div>')
    return '\n'.join(out)

FIELDS = ['address', 'suburb', 'kind', 'property_type', 'beds', 'baths', 'cars', 'price_text', 'price_low', 'price_high',
          'commute_min', 'crime_per_100k', 'crime_vs_nsw_pct', 'first_seen', 'days_seen', 'drop_pct', 'last_sold', 'last_sold_date',
          'suburb_median', 'suburb_sales_n', 'trend_pct', 'primary_school', 'primary_icsea', 'secondary_school', 'secondary_icsea',
          'flood', 'bushfire', 'condition_words', 'urgency_words', 'strata', 'council_rates', 'negotiation_pct', 'target_price', 'opening_offer',
          'cap', 'over_cap', 'flags', 'excluded_reason', 'url', 'listing_id']

def row(h):
    cr, ss, n, sc, det = h['crime'] or {}, h['suburb_sales'] or {}, h.get('negotiation') or {}, h.get('schools') or {}, h['detail'] or {}
    own = h['own_sales'][-1] if h['own_sales'] else {}
    sp, sh = sc.get('primary') or {}, sc.get('secondary') or {}
    return {'address': h['address'], 'suburb': h['suburb'], 'kind': h['kind'], 'property_type': h.get('property_type'),
            'beds': h['beds'], 'baths': h['baths'], 'cars': h['cars'], 'price_text': h['price_text'], 'price_low': h['price_low'],
            'price_high': h['price_high'], 'commute_min': h['commute_min'], 'crime_per_100k': cr.get('rate_per_100k'),
            'crime_vs_nsw_pct': cr.get('vs_nsw_pct'), 'first_seen': h['history']['first_seen'], 'days_seen': h['history']['days_seen'],
            'drop_pct': h['history']['drop_pct'], 'last_sold': own.get('price'), 'last_sold_date': own.get('contract'),
            'suburb_median': ss.get('median'), 'suburb_sales_n': ss.get('count'), 'trend_pct': (h['suburb_trend'] or {}).get('change_pct'),
            'primary_school': sp.get('school'), 'primary_icsea': sp.get('ICSEA'), 'secondary_school': sh.get('school'),
            'secondary_icsea': sh.get('ICSEA'), 'flood': hz(h, 'flood') if 'location' in h else None,
            'bushfire': hz(h, 'bushfire') if 'location' in h else None, 'condition_words': '; '.join(w['word'] for w in det.get('condition_words', [])),
            'urgency_words': '; '.join(w['word'] for w in det.get('urgency_words', [])), 'strata': det.get('strata'),
            'council_rates': det.get('council_rates'), 'negotiation_pct': n.get('room_pct'), 'target_price': n.get('target_price'),
            'opening_offer': n.get('opening_offer'), 'cap': h.get('cap'), 'over_cap': h.get('over_cap'),
            'flags': '; '.join(h.get('flags', [])), 'excluded_reason': h.get('excluded_reason'), 'url': h['url'], 'listing_id': h['listing_id']}

def write():
    d = load(DATA / 'dossiers_latest.json')
    folder = REPORTS / now().strftime('%Y%m%d_%H%M')
    folder.mkdir(parents=True, exist_ok=True)
    for name, items in (('homes.csv', d['homes']), ('excluded.csv', d['excluded'])):
        with (folder / name).open('w', newline='') as f:
            w = csv.DictWriter(f, FIELDS)
            w.writeheader()
            for h in items:
                w.writerow(row(h))
    a, c, sm = d['area'], d['counts'], d['sales_meta']
    nf = DATA / 'run_notice.txt'
    notice = nf.read_text().strip() if nf.exists() else ''
    head = [f"<!doctype html><meta charset='utf-8'><title>House and townhouse search {E(d['built_at'][:10])}</title><style>{CSS}</style>",
            f"<h1>House and townhouse search, {E(d['built_at'][:16].replace('T', ' '))}</h1>",
            (f"<p style='background:#fde2e1;padding:8px;border-radius:6px'><b>This run did not finish cleanly:</b> {E(notice)}. "
             f"Listings below are from the last search that ran ({E(d['search_run_at'][:16].replace('T', ' '))}).</p>" if notice else ''),
            f"<p>Search: houses and townhouses, 3+ bed, 1+ bath, 1+ car, up to $1,000,000, in the {a['within_90']} suburbs whose centre is within 90 min of "
            f"{E(a['anchor'])} by public transport (arriving by 8:30 am on {E(a['journey_date'])}). Search status: <b>{E(d['search_status'])}</b> {E(d['search_note'])}</p>",
            f"<p><b>{c['found']}</b> homes found · <b>{c['kept']}</b> kept · <b>{c['excluded_crime']}</b> excluded because suburb crime is above {d.get('crime_limit_multiple', 1):g}x the NSW average "
            f"(limit {d.get('crime_limit_rate') or d['nsw_crime_rate']:,} per 100k; NSW average {d['nsw_crime_rate']:,}; {E(d['crime_period'])}). Listing descriptions read this run: {d['detail_reads_this_run']} ({E(d['detail_status'])}); "
            f"still to read: {d['details_pending']}. Files: <a href='homes.csv'>homes.csv</a>, <a href='excluded.csv'>excluded.csv</a>.</p>",
            f"<p class='muted'>Sources: realestate.com.au search and listing pages read in your signed-in Brave; NSW Valuer General registered sales "
            f"(mirror, latest contract {E(sm.get('latest_contract'))}; registrations lag weeks to months; townhouse comparisons use strata lots of 120-600 m2 because the data has no dwelling type); "
            f"BOCSAR recorded crime per 100k using 2021 Census population; NSW Planning Portal flood and bushfire maps at the address point (framework hazard check); NSW Department of Education school data (ICSEA describes student background, "
            f"not school quality; check catchments in School Finder); TfNSW Trip Planner. Condition notes come only from listing wording, not inspections; "
            f"get a building and pest report before any offer. Negotiation figures are estimates, not valuations.</p>",
            "<table><tr><th>#</th><th>Home</th><th>Guide</th><th>Commute</th><th>Crime vs NSW</th><th>Suburb median</th><th>Target</th><th>Flags</th></tr>"]
    for i, h in enumerate(d['homes'], 1):
        n = h['negotiation']
        head.append(f"<tr><td>{i}</td><td><a href='#h{i}'>{E(h['address'])}</a><br><span class='muted'>{E(h['kind'])} {E(h['beds'])}/{E(h['baths'])}/{E(h['cars'])}</span></td>"
                    f"<td>{E(h['price_text'])}</td><td>{E(h['commute_min'])} min</td><td>{E((h['crime'] or {}).get('vs_nsw_pct'))}%</td>"
                    f"<td>{m((h['suburb_sales'] or {}).get('median'))}</td><td>{m(n.get('target_price'))}</td><td>{E('; '.join(h['flags']))}</td></tr>")
    head.append('</table>')
    body = [dossier(i, h) for i, h in enumerate(d['homes'], 1)]
    ex = ['<h2>Excluded for crime</h2><table><tr><th>Home</th><th>Guide</th><th>Reason</th></tr>'] + \
         [f"<tr><td><a href='{E(h['url'])}'>{E(h['address'])}</a></td><td>{E(h['price_text'])}</td><td>{E(h['excluded_reason'])}</td></tr>" for h in d['excluded']] + ['</table>']
    (folder / 'index.html').write_text('\n'.join(head + body + ex), encoding='utf-8')
    top = d['homes'][:10]
    md = [f"# House and townhouse search {d['built_at'][:16]}", '',
          f"Search {d['search_status']}: {c['found']} found, {c['kept']} kept, {c['excluded_crime']} excluded for crime. Descriptions pending: {d['details_pending']}.", '',
          'Lowest negotiation targets:'] + [f"- {h['address']}: {h['price_text']} → target {m(h['negotiation'].get('target_price'))}; {'; '.join(h['flags']) or 'no flags'}" for h in top]
    (folder / 'summary.md').write_text('\n'.join(md) + '\n', encoding='utf-8')
    latest = REPORTS / 'latest'
    if latest.exists():
        shutil.rmtree(latest)
    shutil.copytree(folder, latest)
    print('REPORT', folder, 'homes', len(d['homes']), 'excluded', len(d['excluded']))
    return folder

if __name__ == '__main__':
    write()
