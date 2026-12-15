// Read-only browser proof using the shared, isolated persistent-tab workflow.
import {withWorkflowCdpTab,closeVerifiedWorkflow} from '/Users/priya/.local/share/mac-mcp-gateway/src/browser-cdp-ownership.mjs';
import {evaluate} from '/Users/priya/.local/share/mac-mcp-gateway/src/browser-tab-guardian.mjs';
const job='workflow-nsw-home-hunter-20261115';
const url='https://www.domain.com.au/property-profile/12-13-17-wilson-street-st-marys-nsw-2760';
try {
 const data=await withWorkflowCdpTab(9312,url,job,async (tab,session,{mark})=>{
  await new Promise(resolve=>setTimeout(resolve,1800));
  const result=await evaluate(tab,"(()=>({title:document.title,url:location.href,body:document.body?.innerText?.slice(0,1400)??'',forms:document.querySelectorAll('form').length}))()");
  console.log(JSON.stringify({source:'isolated Chrome owned tab',result},null,2));
  await mark({phase:'verified',pendingCount:0,note:'Read-only listing page observed; no edits, forms or purchases'});
  await closeVerifiedWorkflow(session);
  return result;
 });
 if (!data?.url)throw Error('No DOM proof');
} catch (error) {
 console.error('BROWSER PROBE INCOMPLETE:',error.message);
 process.exitCode=1;
}
