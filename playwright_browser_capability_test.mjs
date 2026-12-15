/**
 * No REA/Domain access or scraping.
 * Connect to existing authorised Slot 1 Chrome CDP; operate ONLY on a
 * self-created local test tab and close only that tab.
 * Zero navigation to external domains, zero reading of other tab content.
 */
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
let browser,tab;
const outcome={checked_on:new Date().toISOString(),source:'isolated user-owned Chrome CDP on 9331',actual_portal_scraping:false,external_network_requests:false,existing_tabs_modified:false,steps:{}};
try{
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:9500});
 const context=browser.contexts()[0];
 if(!context)throw Error('NO_CHROME_CONTEXT');
 outcome.steps.attach_existing_chrome='PASS';
 outcome.steps.existing_tab_count=context.pages().length;
 tab=await context.newPage();
 await tab.setContent('<!DOCTYPE html><html><body><input id="suburb" value="Westmead"><button id="go">Search</button><div id="results"></div><script>document.getElementById("go").onclick=()=>{document.getElementById("results").innerText="Westmead 3/2/2 $799,000 - source fixture only";};</script></body></html>');
 await tab.getByRole('button',{name:'Search'}).click();
 const text=await tab.locator('#results').innerText();
 if(!text.includes('Westmead 3/2/2 $799,000'))throw Error('LOCAL_UI_TEST_FAILED');
 outcome.steps.local_navigation_form_and_dom='PASS';
 outcome.steps.test_is_local_fixture_only=true;
}catch(e){outcome.error=String(e.message||e).slice(0,250);process.exitCode=1;}finally{
 if(tab){try{await tab.close();outcome.steps.own_test_tab_closed='PASS';}catch(e){outcome.steps.own_test_tab_closed='ERROR:'+e.message;}}
 // Connection is local to this node process and terminates on process exit;
 // do NOT call context.close() or close any existing owner Chrome tabs.
 console.log(JSON.stringify(outcome,null,2));
}
