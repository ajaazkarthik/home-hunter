/**
 * Explicitly owner-requested one-off Playwright inspection of a direct
 * real-estate agency property listing (starrpartners.com.au).
 * Does NOT navigate or automate REA, Domain, Addie, or authentication;
 * no CAPTCHA bypass, no forms, no storage/cookies changed,
 * and only one newly created page in user's authorised Chrome Slot 1.
 */
import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
const url='https://www.starrpartners.com.au/2-12-16-bradman-street-merrylands-21700018';
const out='/Users/priya/Projects/NSW_First_Home_Hunter/data/playwright_on_demand_agent_review_20261122.json';
let browser,page;
let record={checked_on:new Date().toISOString(),url,mode:'user_requested_single_agency_listing_read',auto_rea_domain_access:false,anti_bot_bypass:false,forms_submitted:false};
try{
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:9000});
 const ctx=browser.contexts()[0];
 if(!ctx)throw Error('Authorized existing Chrome context unavailable');
 page=await ctx.newPage();
 let response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:18000});
 record.http_status=response?.status()??null;
 record.title=await page.title();
 const text=await page.locator('body').innerText({timeout:6500});
 if(/captcha|access denied|verify you are human|checking your browser/i.test(record.title+' '+text.slice(0,700)))throw Error('BOT_CHALLENGE__STOP');
 const a=text.indexOf('2/12-16 Bradman Street');
 record.listing_excerpt=text.slice(Math.max(0,a-50),a+1200);
 record.price_guide=(record.listing_excerpt.match(/Price Guide\s*\$[\d,]+\s*-\s*\$[\d,]+/i)||[])[0]??null;
 record.strata_fee=(text.match(/Strata\s*:?\s*\$[\d,]+\s*pq/i)||[])[0]??null;
 record.status='READ_ONLY_SUCCESS';
}catch(e){record.status='UNAVAILABLE_OR_BLOCKED';record.error=String(e.message||e).slice(0,240);}
finally{
 if(page){try{await page.close();record.own_tab_closed=true;}catch{record.own_tab_closed=false;}}
 await fs.writeFile(out,JSON.stringify(record,null,2)+'\n');
 console.log(JSON.stringify(record,null,2));
 process.exit(record.status==='READ_ONLY_SUCCESS'?0:1);
}
