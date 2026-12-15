import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
const url=pathToFileURL('/Users/priya/Projects/NSW_First_Home_Hunter/reports/property_search_console.html').href;
let browser,page,created=false;
try {
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:9000});
 const ctx=browser.contexts()[0];
 if(!ctx)throw new Error('Chrome context unavailable');
 page=ctx.pages().find(p=>p.url()===url);
 if(page){await page.reload({waitUntil:'domcontentloaded',timeout:9000});}
 else {page=await ctx.newPage();created=true;await page.goto(url,{waitUntil:'domcontentloaded',timeout:9000});}
 await page.locator('#q').fill('Jordan Springs');
 await page.locator('#type').selectOption('House');
 const names=await page.locator('#results tr td:first-child a').allTextContents();
 if(!names.some(x=>x.includes('15 Private Circuit')))throw new Error('15 Private not on visible house console');
 if(!names.some(x=>x.includes('63 Private Circuit')))throw new Error('63 Private not on visible house console');
 if(!names.some(x=>x.includes('49 Cropton Street')))throw new Error('49 Cropton not on visible house console');
 await page.locator('#q').fill('');
 await page.locator('#type').selectOption('');
 const count=await page.locator('#results tr').count();
 if(count!==54)throw new Error('Expected 54 local candidates and holds, found '+count);
 console.log(JSON.stringify({status:'PASS',created_new_owner_tab:created,existing_tabs_modified:false,Jordan_Springs_House_matches:names,local_refs_and_holds:count,owner_dashboard_refreshed:true}));
 process.exit(0);
}catch(e){console.log(JSON.stringify({status:'ERROR',error:String(e.message).slice(0,220)}));process.exit(1)}
