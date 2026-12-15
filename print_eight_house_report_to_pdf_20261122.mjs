/**
 * Generate PDF from user-owned local report in existing Chrome Slot 1.
 * New own tab only, no external website navigation, no other tab changes.
 */
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import fs from 'node:fs/promises';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
const infile='/Users/priya/Projects/NSW_First_Home_Hunter/reports/eight_house_full_due_diligence_20261122.html';
const outfile='/Users/priya/Projects/NSW_First_Home_Hunter/reports/eight_house_full_due_diligence_20261122.pdf';
let browser,page;
try{
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:11000});
 const ctx=browser.contexts()[0];
 if(!ctx)throw Error('No owner Chrome session');
 page=await ctx.newPage();
 await page.goto(pathToFileURL(infile).href,{waitUntil:'domcontentloaded',timeout:10000});
 const sections=await page.locator('section.property').count();
 if(sections!==8)throw Error('Unexpected dossier section count '+sections);
 await page.pdf({path:outfile,format:'A4',printBackground:true,margin:{top:'12mm',right:'11mm',bottom:'12mm',left:'11mm'},preferCSSPageSize:false,timeout:25000});
 const stat=await fs.stat(outfile);
 if(stat.size<30000)throw Error('Suspiciously small PDF '+stat.size);
 console.log(JSON.stringify({status:'PDF_CREATED_FROM_LOCAL_REPORT',path:outfile,size:stat.size,property_sections:sections,other_browser_tabs_modified:false}));
}catch(e){console.log(JSON.stringify({status:'PDF_CREATION_FAILED_USE_HTML_AND_MARKDOWN',error:String(e.message||e).slice(0,300)}));process.exitCode=1;}
finally{if(page)await page.close().catch(()=>{});}
