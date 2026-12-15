import {withWorkflowCdpTab} from '/Users/priya/.local/share/mac-mcp-gateway/src/browser-cdp-ownership.mjs';
import {evaluate} from '/Users/priya/.local/share/mac-mcp-gateway/src/browser-tab-guardian.mjs';
const url='https://www.realestate.com.au/buy/property-house-with-3-bedrooms-between-0-950000-in-western%2Bsydney%2C%2Bnsw/list-1';
const job='workflow-nsw-home-rea-search-20261115';
try{
 await withWorkflowCdpTab(9312,url,job,async(t,session,{mark})=>{
  await new Promise(r=>setTimeout(r,2200));
  const value=await evaluate(t,`(()=>({
    title:document.title,href:location.href,
    snippet:document.body.innerText.slice(0,2100),
    buttons:[...document.querySelectorAll('button,[role=button]')].filter(e=>e.getClientRects().length).slice(0,45).map(e=>({text:(e.innerText||'').trim().slice(0,70),aria:e.getAttribute('aria-label'),title:e.title})),
    links:[...document.querySelectorAll('a')].filter(e=>/save|search|log in|sign in/i.test(e.innerText||'')).slice(0,16).map(e=>({text:e.innerText.slice(0,45),href:e.href}))
  }))()`);
  console.log(JSON.stringify(value,null,2));
  await mark({phase:'active',pendingCount:0,note:'Search UI read; save/search action not yet attempted'});
 });
}catch(e){console.error('REA_UI_CHECK',e.message);process.exitCode=1}
