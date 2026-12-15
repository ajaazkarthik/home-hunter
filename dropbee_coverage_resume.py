"""One-time owner-directed active inventory comparison, using saved queues and one Brave work tab."""
import argparse, collections, datetime as dt, fcntl, json, os, re, signal, sqlite3, time
from contextlib import closing
from urllib.parse import urlsplit
from dropbee_personal_resume import ROOT, DB, LOCK, QUEUE, save, recalc, put, coverage, amount, now, log
from dropbee_detail_resume import QUEUE as DETAIL, reconcile, import_guided
from dropbee_guided_timeline import change_amount
from dropbee_detail_runner import SingleBraveTab, BLOCK, valid_link
from listing_facts import address_key
from price_movement import persist_current

STATUS=ROOT/'reports/dropbee_coverage_resume_status_20261214.json'
SUB_GAP=60
PROPERTY_GAP=10
REVIEW_ERRORS={'inconsistent movement','displayed change mismatch','rental timeline, not sale asking prices','timeline boundary not found','no dated events','missing price','invalid price','missing movement amount','unknown event','incomplete first event','missing or ambiguous price history'}
def key(s):
    return ' '.join(re.sub(r'[/\-]',' ',address_key(s)).split())
def link_matches(html,targets,postcode):
    bykey=collections.defaultdict(set)
    for url in set(re.findall(r'href="([^"]+)"',html)):
        if not valid_link(url):continue
        m=re.fullmatch(r'/p/(.+?)-nsw-'+re.escape(postcode)+r'-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}',urlsplit(url).path,re.I)
        if m:bykey[key(m[1].replace('-',' '))].add(url)
    return {a['dwelling_key']:next(iter(bykey[key(a['address'])])) for a in targets if len(bykey[key(a['address'])])==1}
def parse_card(lines):
    lines=[x.strip() for x in lines]
    for i,x in enumerate(lines):
        if not re.fullmatch(r'[+-]\$[\d,.]+[KM]?',x,re.I) or i<2 or i+3>=len(lines):continue
        if lines[i-2].casefold()!='source' or not re.fullmatch(r'(?:\d+\s*(?:d|w|mo|h|m|y)|today|yesterday)\s*(?:ago)?',lines[i-1],re.I):continue
        old,new=amount(lines[i+1]),amount(lines[i+2]);pct=re.fullmatch(r'([\d.]+)%',lines[i+3]);delta=change_amount(x[1:])
        if not old or not new or not pct or old==new or delta is None:continue
        if x[0]!=('+' if new>old else '-') or abs(delta-abs(new-old))>max(1000,delta*.01):continue
        if abs(abs((new-old)/old*100)-float(pct[1]))>.2:continue
        return dict(earlier_observed_price=old,provider_current_price=new,reduction_aud=old-new,reduction_pct=100*(old-new)/old,relative_event_age=lines[i-1])
    return None
def cards(text,targets):
    wanted={a['dwelling_key'] for a in targets}
    lines=text.splitlines();out=collections.defaultdict(list)
    for i,line in enumerate(lines):
        k=address_key(line)
        if k not in wanted:continue
        # Limit to the visible card starting with a property type, not prose/other cards.
        if i+1>=len(lines) or lines[i+1].strip().upper() not in {'HOUSE','TOWNHOUSE','UNIT','APARTMENT','VILLA','DUPLEX','SEMI-DETACHED','TERRACE','OTHER','RESIDENTIAL LAND'}:continue
        block=[]
        for x in lines[i+1:i+16]:
            if not x.strip() or re.fullmatch(r'\d+ DOM',x.strip()):break
            block.append(x)
        f=parse_card(block)
        if f:out[k].append(f)
    return {k:v[0] for k,v in out.items() if all(x==v[0] for x in v)}
def unchecked_targets(group):
    return [a for a in group['addresses'] if a['status']=='NO_RECORDED_SUBURB_CHECK']

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--limit',type=int,default=0);args=ap.parse_args()
    def stop(*_):raise KeyboardInterrupt('owner stop')
    signal.signal(signal.SIGTERM,stop)
    with LOCK.open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        q=json.loads(QUEUE.read_text());d=json.loads(DETAIL.read_text())
        with closing(sqlite3.connect(DB.as_uri()+'?mode=rw',uri=True,timeout=30)) as c:
            reconcile(c,d)
            if q['inventory_run']!=d['inventory_run']:raise RuntimeError('queue inventory mismatch')
            pc=collections.defaultdict(set)
            for r in json.loads((ROOT/'data/suburb_discovery_universe.json').read_text())['rows']:
                if r.get('postcode'):pc[r['suburb'].casefold()].add(str(r['postcode']))
            missing={p['dwelling_key'] for p in d['properties'] if not p.get('property_url')}
            prior=json.loads(STATUS.read_text()) if STATUS.exists() else {}
            prior_attempts=set(prior.get('link_search_completed_suburbs',[]))
            pending_linked={p['dwelling_key'] for p in d['properties'] if p.get('property_url') and p['status']=='DETAIL_REQUIRED'}
            groups=[g for g in q['groups'] if unchecked_targets(g)]
            groups.sort(key=lambda g:(-g['pending_unchecked'],g['suburb']))
            st=dict(pid=os.getpid(),state='RUNNING',started_at=now(),initial_suburbs=len(groups),initial_unchecked=q['counts']['pending_unchecked'],mode='UNCHECKED_ONLY',suburbs_completed=0,new_cards=0,new_timelines=0,link_search_completed_suburbs=sorted(prior_attempts))
            def update(**kw):
                st.update(kw,updated_at=now(),suburb_counts=q['counts'],detail_total=len(d['properties']),detail_completed=sum(p['status']=='DATED_HISTORY_SAVED' for p in d['properties']),missing_links=sum(not p.get('property_url') for p in d['properties']));save(STATUS,st)
            last_sub=0;last_req=0
            for field in ('last_suburb_finished_at','last_request_finished_at'):
                if prior.get(field):
                    ts=dt.datetime.fromisoformat(prior[field]).timestamp()
                    if field=='last_suburb_finished_at':last_sub=ts
                    last_req=max(last_req,ts)
            tab=SingleBraveTab()
            def read(url,kind):
                nonlocal last_req,last_sub
                delay=max(0,PROPERTY_GAP-(time.time()-last_req),SUB_GAP-(time.time()-last_sub) if kind=='suburb' else 0)
                if delay:update(state='COOLDOWN');log('COOLDOWN',round(delay),kind);time.sleep(delay)
                reconcile(c,d)
                update(state='FETCHING',current_url=url);log('FETCH',kind,url)
                try:txt,html=tab.read(url)
                finally:
                    last_req=time.time()
                    if kind=='suburb':last_sub=last_req;st['last_suburb_finished_at']=now()
                    update(last_request_finished_at=now(),tab_id=tab.tab_id,window_id=tab.window_id)
                if BLOCK.search(txt):raise RuntimeError('Provider access warning; no retry')
                return txt,html
            update();log('START',st)
            try:
                for g in groups[:args.limit or None]:
                    sub=g['suburb'];update(current_suburb=sub)
                    if len(pc[sub.casefold()])!=1:raise RuntimeError('postcode not unique: '+sub)
                    postcode=next(iter(pc[sub.casefold()]));slug=re.sub(r'[^a-z0-9]+','-',sub.casefold()).strip('-')
                    url='https://www.dropbee.au/nsw/'+slug+'-'+postcode
                    # Strict owner-directed first-pass coverage: never recheck any previously reviewed address.
                    targets=unchecked_targets(g)
                    if not targets:continue
                    txt,html=read(url,'suburb')
                    if not re.search(re.escape(sub)+r'\s+(?:NSW\s+)?'+postcode,txt,re.I) or not re.search(r'homes got cheaper|price drops|asking price reductions|price changes|no homes got cheaper',txt,re.I):raise RuntimeError('unqualified suburb page: '+sub)
                    found=link_matches(html,targets,postcode);facts=cards(txt,targets)
                    added=0
                    with c:
                        for a in targets:
                            k=a['dwelling_key'];f=facts.get(k);link=found.get(k)
                            if f and a['status']=='NO_RECORDED_SUBURB_CHECK':
                                if link:f['candidate_property_url']=link
                                added+=put(c,q,g,a,f,url)
                            if link or f:
                                p=next((p for p in d['properties'] if p['dwelling_key']==k),None)
                                if not p:
                                    p=dict(address=a['address'],dwelling_key=k,suburb=sub,property_url=None,status='PROPERTY_LINK_REQUIRED',reported_reduction_pct=f.get('reduction_pct') if f else None,reported_movement_badge=None);d['properties'].append(p)
                                if link and not p.get('property_url'):p.update(property_url=link,status='DETAIL_REQUIRED')
                                if not link and not p.get('property_url'):missing.add(k)
                                if a['status']=='NO_RECORDED_SUBURB_CHECK':a['status']='MATCH_REQUIRES_PRICE_VERIFICATION'
                            elif a['status']=='NO_RECORDED_SUBURB_CHECK':
                                a['status']='CHECKED_VISIBLE_PAGE_UNMATCHED' if not f else a['status']
                        g['latest_guided_check']={'source':url,'checked_at':now(),'status':'VISIBLE_SUBURB_PAGE_CHECKED','new_exact_matches':added,'note':'Exact visible cards/links only; unmatched is not evidence of no change.'}
                        coverage(c,q,g)
                        if added:persist_current(c)
                    recalc(q);reconcile(c,d);save(QUEUE,q);save(DETAIL,d)
                    st['new_cards']+=added
                    log('SUBURB',sub,'cards',added,'links',len(found),'unchecked',q['counts']['pending_unchecked'])
                    for a in targets:
                        p=next((p for p in d['properties'] if p['dwelling_key']==a['dwelling_key']),None)
                        if not p or p['status']!='DETAIL_REQUIRED' or not p.get('property_url'):continue
                        txt,_=read(p['property_url'],'property')
                        try:
                            result=import_guided(c,d,p['address'],p['property_url'],txt,now())
                        except ValueError as e:
                            if str(e) not in REVIEW_ERRORS:raise
                            p.update(status='DETAIL_REVIEW_REQUIRED',detail_validation_error=str(e),detail_review_observed_at=now());log('REVIEW_REQUIRED',p['address'],str(e))
                        else:
                            if result=='SAVED':
                                a['status']='MATCHED_NEW_DATED_HISTORY';st['new_timelines']+=1;log('SAVED',p['address'],'cuts',p.get('cut_count'),'rises',p.get('rise_count'))
                        missing.discard(a['dwelling_key'])
                        with c:coverage(c,q,g)
                        recalc(q);reconcile(c,d);save(QUEUE,q);save(DETAIL,d);update()
                    st['suburbs_completed']+=1
                    prior_attempts.add(sub);st['link_search_completed_suburbs']=sorted(prior_attempts)
                    update(state='RUNNING')
                update(state='UNCHECKED_COVERAGE_COMPLETE' if q['counts']['pending_unchecked']==0 else 'PARTIAL',current_suburb=None)
            except BaseException as e:
                update(state='STOPPED',error=repr(e));log('STOPPED',repr(e));raise
            finally:
                try:tab.close()
                except Exception as e:log('TAB_CLOSE_WARNING',repr(e))
                log('FINAL',st)
if __name__=='__main__':main()
