/* Only previously created local property console or a new local owner tab.
   No REA or Domain automation, other browser tabs left untouched. */
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
let browser,page,created=false;
const url=pathToFileURL('/Users/priya/Projects/NSW_First_Home_Hunter/reports/property_search_console.html').href;
const report={checked_on:new Date().toISOString(),expected_listings:28,source:'Local user-owned compiled listings only'};
try{
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:9000});
 const context=browser.contexts()[0];
 page=context.pages().find(p=>p.url()===url);
 if(!page){page=await context.newPage();created=true;await page.goto(url,{waitUntil:'domcontentloaded',timeout:9000})}
 else await page.reload({waitUntil:'domcontentloaded',timeout:9000});
 await page.locator('#q').fill('Merrylands');
 await page.locator('#type').selectOption('Townhouse');
 const listed=await page.locator('#results tr td:first-child a').allTextContents();
 if(!listed.some(x=>x.includes('2/12-16 Bradman Street')))throw Error('Bradman townhouse not present after refresh');
 await page.locator('#q').fill('');
 await page.locator('#type').selectOption('');
 const total=await page.locator('#results tr').count();
 if(total!==28)throw Error('Expected 28 current refs, saw '+total);
 report.status='PASS';
 report.results_merrylands_townhouse=listed;
 report.total_current_listing_refs=total;
 report.console_created_new_tab=created;
 report.existing_tabs_modified=false;
 report.owner_console_refreshed=true;
 console.log(JSON.stringify(report,null,2));
 process.exit(0);
}catch(e){report.status='FAIL';report.error=String(e.message).slice(0,220);console.error(JSON.stringify(report,null,2));process.exit(1)}
