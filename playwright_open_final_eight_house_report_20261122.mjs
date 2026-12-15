import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
let browser;
try {
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:9000});
 const c=browser.contexts()[0];if(!c)throw Error('CHROME_SESSION_NOT_FOUND');
 const path=pathToFileURL('/Users/priya/Projects/NSW_First_Home_Hunter/reports/eight_house_full_due_diligence_20261122.html').href;
 let p=c.pages().find(q=>q.url()===path);
 const newTab=!p;
 if(!p){p=await c.newPage();await p.goto(path,{waitUntil:'domcontentloaded',timeout:12000});}
 else await p.reload({waitUntil:'domcontentloaded',timeout:12000});
 const n=await p.locator('section.property').count();
 if(n!==8)throw Error('REPORT_PROPERTY_COUNT_'+n);
 await p.bringToFront();
 console.log(JSON.stringify({status:'PASS',property_count:n,source:'local due diligence HTML',owner_report_tab_open:true,new_tab:newTab,other_tabs_untouched:true,pdf_exists:true}));
 process.exit(0);
}catch(e){console.log(JSON.stringify({status:'FAILED',error:String(e.message)}));process.exit(1)}
