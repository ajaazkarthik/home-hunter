// A single read-only check of Domain API registration availability.
import {withWorkflowCdpTab,closeVerifiedWorkflow} from '/Users/priya/.local/share/mac-mcp-gateway/src/browser-cdp-ownership.mjs';
import {evaluate} from '/Users/priya/.local/share/mac-mcp-gateway/src/browser-tab-guardian.mjs';
const job="workflow-nsw-home-domain-signup-review-20261115";
const url="https://developer.domain.com.au/";
try{
 const value=await withWorkflowCdpTab(9312,url,job,async(target,session,{mark})=>{
  await new Promise(resolve=>setTimeout(resolve,2200));
  const info=await evaluate(target,"(()=>({title:document.title,url:location.href,visible:document.body?.innerText?.slice(0,1800),registrationLinks:[...document.querySelectorAll('a')].filter(a=>/sign up|create an account|get started|register|log in/i.test(a.innerText)).map(a=>({label:a.innerText,url:a.href})).slice(0,8)}))()");
  console.log(JSON.stringify(info,null,2));
  await mark({phase:"verified",pendingCount:0,note:"Registration requirements inspected, no signup or payment submitted"});
  await closeVerifiedWorkflow(session);
  return info;
 });
 if(!value?.url)throw Error("No page URL");
}catch(ex){console.error("DOMAIN SIGNUP REVIEW:",ex.message);process.exitCode=1}
