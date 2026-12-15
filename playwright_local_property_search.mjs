/**
 * Connect to owner's existing Karthik Slot 1 Chrome CDP (9331).
 * Open ONLY local user-owned property console, exercise filtering in Playwright;
 * do not navigate REA/Domain via automation, do not read other personal tabs.
 */
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
const target=pathToFileURL('/Users/priya/Projects/NSW_First_Home_Hunter/reports/property_search_console.html').href;
let browser,tab;
let outcome={checked_on:new Date().toISOString(),chrome_port:9331,live_rea_domain_scraping:false,local_browser_ui:true,read_other_tabs:false,modified_other_tabs:false};
try{
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:9000});
 const ctx=browser.contexts()[0];
 if(!ctx)throw Error('Missing existing Karthik Chrome context');
 tab=await ctx.newPage();
 await tab.goto(target,{waitUntil:'domcontentloaded',timeout:9000});
 await tab.locator('#q').fill('Westmead');
 await tab.locator('#type').selectOption('Townhouse');
 const names=await tab.locator('#results tr td:first-child a').allTextContents();
 outcome.westmead_townhouses_found=names;
 if(!names.some(n=>n.includes('49/47 Wentworth Avenue')))throw Error('Missed Westmead townhouse in local UI');
 if(!names.some(n=>n.includes('62/3 Reid Avenue')))throw Error('Missed second Westmead townhouse');
 await tab.locator('#q').fill('');
 await tab.locator('#type').selectOption('');
 const total=await tab.locator('#results tr').count();
 outcome.local_current_candidates=total;
 outcome.ui_filter_test='PASS';
 outcome.tabs_created=1;
 outcome.new_tab_retained_for_owner=true;
 console.log(JSON.stringify(outcome,null,2));
 process.exit(0); // close the local CDP client, NOT the running owner browser or new report tab
}catch(e){
 outcome.ui_filter_test='FAILED';
 outcome.error=String(e.message||e).slice(0,240);
 console.error(JSON.stringify(outcome,null,2));
 if(tab)await tab.close().catch(()=>{});
 process.exit(1);
}
