#!/usr/bin/env python3
"""One public, no-signup Proplo lookup in an explicitly selected native Brave Personal window.
Run under the shared GUI lock; no crawling, background schedule, referral or account changes.
"""
import argparse, datetime, fcntl, json, os, pathlib, re, subprocess, time
from zoneinfo import ZoneInfo

ROOT=pathlib.Path(__file__).resolve().parent
LOCK=pathlib.Path.home()/'Library/Application Support/AgentOps/gui-automation.lock'
BASE='https://proplo.com.au/value/'

def osa(script,*args):
    p=subprocess.run(['/usr/bin/osascript','-',*map(str,args)],input=script,capture_output=True,text=True,timeout=20)
    if p.returncode: raise RuntimeError('NATIVE_BROWSER_ACTION_FAILED')
    return p.stdout.strip()

OPEN=r'''
on run argv
with timeout of 12 seconds
 tell application id "com.brave.Browser"
  set w to window id ((item 1 of argv) as integer)
  set index of w to 1
  activate
 end tell
 delay 2
 tell application id "com.brave.Browser" to set beforeId to (id of front window as text)
 tell application "System Events" to tell process "Brave Browser"
  set marked to ""
  repeat with m in menu items of menu 1 of menu bar item "Profiles" of menu bar 1
   try
    if (value of attribute "AXMenuItemMarkChar" of m as text) is "✓" then set marked to marked & (name of m)
   end try
  end repeat
 end tell
 tell application id "com.brave.Browser"
  set afterId to (id of front window as text)
  if beforeId is not item 1 of argv or afterId is not item 1 of argv or marked is not "Personal" then error "Profile/window changed"
  set w to window id ((item 1 of argv) as integer)
  set t to make new tab at end of tabs of w with properties {URL:"https://proplo.com.au/value/"}
  set active tab index of w to count of tabs of w
  return id of t as text
 end tell
end timeout
end run
'''
JS=r'''
on run argv
with timeout of 10 seconds
 tell application id "com.brave.Browser"
  set t to tab id ((item 2 of argv) as integer) of window id ((item 1 of argv) as integer)
  if URL of t does not start with "https://proplo.com.au/value/" then error "Origin changed"
  return execute t javascript (item 3 of argv)
 end tell
end timeout
end run
'''
CLOSE=r'''
on run argv
tell application id "com.brave.Browser"
 try
  set t to tab id ((item 2 of argv) as integer) of window id ((item 1 of argv) as integer)
  if URL of t starts with "https://proplo.com.au/value/" then close t
 end try
end tell
end run
'''
def page(w,t,js): return osa(JS,w,t,js)

def wait(w,t,js,expected,seconds=10):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        try:
            r=page(w,t,js)
            if r==expected:return
        except RuntimeError:
            raise
        time.sleep(.8)
    raise RuntimeError('EXPECTED_VISIBLE_CONTROL_NOT_FOUND')

def lookup(window,street,suburb,postcode):
    with LOCK.open('a+') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('GUI_LOCK_BUSY')
        tab=None
        try:
            tab=osa(OPEN,window)
            if not tab.isdigit():raise RuntimeError('TAB_NOT_VERIFIED')
            time.sleep(3)
            fill="(()=>{const es=[...document.querySelectorAll('input')].filter(e=>e.getClientRects().length&&e.placeholder==='Your suburb or postcode');if(es.length!==1)return 'WAIT';Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(es[0],"+json.dumps(suburb)+");es[0].dispatchEvent(new Event('input',{bubbles:true}));es[0].dispatchEvent(new Event('change',{bubbles:true}));return 'ENTERED'})()"
            wait(window,tab,fill,'ENTERED')
            choose="(()=>{const wanted="+json.dumps(suburb+' '+postcode)+";const es=[...document.querySelectorAll('body *')].filter(e=>e.getClientRects().length&&((e.innerText||'').trim()===wanted||(e.innerText||'').trim().startsWith(wanted+' · ')));const ts=es.filter(e=>!es.some(x=>x!==e&&e.contains(x)));if(ts.length!==1)return 'WAIT';ts[0].click();return 'SELECTED'})()"
            wait(window,tab,choose,'SELECTED')
            submit="(()=>{if(!document.body.innerText.includes("+json.dumps('Your home in '+suburb)+"))return 'WAIT';const es=[...document.querySelectorAll('input')].filter(e=>e.getClientRects().length&&e.placeholder==='e.g. 12 Smith St');const bs=[...document.querySelectorAll('button')].filter(e=>e.getClientRects().length&&e.innerText.trim()==='Reveal the value →');if(es.length!==1||bs.length!==1)return 'WAIT';Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(es[0],"+json.dumps(street)+");es[0].dispatchEvent(new Event('input',{bubbles:true}));es[0].dispatchEvent(new Event('change',{bubbles:true}));if(bs[0].disabled)return 'WAIT';bs[0].click();return 'SUBMITTED'})()"
            wait(window,tab,submit,'SUBMITTED')
            end=time.monotonic()+15
            while time.monotonic()<end:
                txt=page(window,tab,"document.body.innerText")
                lines=[s.strip() for s in txt.splitlines() if s.strip()]
                for i,s in enumerate(lines):
                    if s.startswith('Estimated value · ') and i+3<len(lines) and lines[i+1].casefold()==(street+', '+suburb).casefold():
                        mid=re.fullmatch(r'\$([\d,]+)',lines[i+2])
                        if not mid or 'RANGE' not in lines[i+3:]:continue
                        ri=lines.index('RANGE',i+3)
                        if ri+1>=len(lines):continue
                        rng=re.fullmatch(r'\$([\d,]+)[–—-]\$([\d,]+)',lines[ri+1])
                        if not rng:continue
                        toint=lambda s:int(s.replace(',',''))
                        lo,me,hi=toint(rng[1]),toint(mid[1]),toint(rng[2])
                        if not 0<lo<=me<=hi:raise RuntimeError('INVALID_RANGE')
                        return dict(address=f'{street}, {suburb} NSW {postcode}',provider='Proplo',source=BASE,
                            as_of=datetime.datetime.now(ZoneInfo('Australia/Sydney')).isoformat(),status='RETRIEVED_INDICATIVE',
                            low=lo,mid=me,high=hi,confidence=lines[i+3],displayed_dwelling_type=s.split(' · ',1)[1],
                            notes='Exact visible subject address, native Brave no-signup. Provider model estimate, not a settled sale or formal valuation; comparable suitability and exact title unverified.')
                time.sleep(1)
            raise RuntimeError('EXACT_ADDRESS_ESTIMATE_NOT_RETURNED')
        finally:
            if tab:
                try:osa(CLOSE,window,tab)
                except RuntimeError:pass
            fcntl.flock(lock,fcntl.LOCK_UN)

def save(item):
    path=ROOT/'data/free_valuation_observations.json'
    data=json.loads(path.read_text())
    data.setdefault('records',[]).append(item)
    data.setdefault('attempts',[]).append({k:item[k] for k in ('address','as_of','status')})
    data['generated']=item['as_of']
    tmp=path.with_suffix('.native.tmp')
    tmp.write_text(json.dumps(data,indent=2)+'\n');os.replace(tmp,path)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--window',required=True,type=int)
    p.add_argument('street');p.add_argument('suburb');p.add_argument('postcode')
    p.add_argument('--save',action='store_true')
    a=p.parse_args()
    if not re.fullmatch(r'2\d{3}',a.postcode) or not a.street.strip() or not a.suburb.strip():p.error('Supply exact NSW address')
    try:
        r=lookup(a.window,a.street,a.suburb,a.postcode)
        if a.save:save(r)
        print(json.dumps(r,ensure_ascii=False));return 0
    except (RuntimeError,subprocess.TimeoutExpired) as e:
        print(json.dumps({'status':'FAILED_NO_NEW_EVIDENCE','reason':str(e)}));return 2
if __name__=='__main__':raise SystemExit(main())
