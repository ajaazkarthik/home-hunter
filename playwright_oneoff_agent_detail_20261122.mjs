/**
 * Owner explicitly requested one-off automated review of individual agency
 * property pages, not a scheduled crawler. Do not access REA/Domain/Addie.
 * Read only one agency listing in a brand-new Chrome tab, close it afterwards.
 */
import fs from 'node:fs/promises';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
const url='https://lps.harcourts.net/listing/l21748421-4-35-37-abigail-street-seven-hills-nsw-2147';
let browser,page;let output={checked_on:new Date().toISOString(),url,mode:'owner_initiated_one_listing_review',no_rea_domain_navigation:true};
try{
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:9500});
 const context=browser.contexts()[0];
 if(!context)throw Error('Chrome context unavailable');
 page=await context.newPage();
 const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:18000});
 const body=await page.locator('body').innerText({timeout:7000});
 output.http_status=response?.status();
 output.title=await page.title();
 if(/verify you are human|captcha|access denied|browser checking/i.test(output.title+' '+body.slice(0,350)))throw Error('ACCESS_CHALLENGE__STOP');
 const a=body.indexOf('4/35-37 Abigail Street');
 output.excerpt=body.slice(Math.max(0,a),a+1450);
 output.status='PASS_INDIVIDUAL_AGENCY_LISTING';
}catch(e){output.status='BLOCKED_OR_FAILED';output.error=String(e.message).slice(0,260)}
finally{
 if(page){try{await page.close();output.closed_owned_tab=true}catch{output.closed_owned_tab=false}}
 await fs.writeFile('data/playwright_oneoff_harcourts_20261122.json',JSON.stringify(output,null,2)+'\n');
 console.log(JSON.stringify(output,null,2));
 process.exit(output.status.startsWith('PASS')?0:1);
}
