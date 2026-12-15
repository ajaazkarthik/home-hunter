// Headless Playwright smoke test of OPEN GOVERNMENT pages only.
// REA/Domain are deliberately NOT supported: both prohibit automated scraping.
// Uses one isolated ephemeral Chrome; never attaches to personal/agent profiles.
// Honors existing Mac resource governor and stops on a block/captcha.
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
const HOME=os.homedir();
const ROOT=path.join(HOME,'Projects/NSW_First_Home_Hunter');
const ALLOWED=new Set([
 'www.service.nsw.gov.au','service.nsw.gov.au',
 'penrithcity.nsw.gov.au','www.penrithcity.nsw.gov.au',
 'opendata.transport.nsw.gov.au',
 'www.planningportal.nsw.gov.au','planningportal.nsw.gov.au'
]);
const PAGES=[
 'https://www.service.nsw.gov.au/transaction/apply-online-for-a-planning-certificate',
 'https://penrithcity.nsw.gov.au/building-development/planning-zoning/planning-certificates'
];
const OUTPUT=path.join(ROOT,'data/headless_official_portal_probe.json');
async function governor(){
 const filename=path.join(HOME,'Library/Logs/AgentOps/latest.json');
 const p=JSON.parse(await fs.readFile(filename,'utf8'));
 const age=Date.now()-Date.parse(p.time_utc);
 if(p.heavy_job_advisory_ok!==true||!Number.isFinite(age)||age<0||age>660000)
  throw Error('MAC_RESOURCE_DEFER: pressure or stale snapshot; do not launch browser');
 return {snapshot:p.time_utc,healthy:true};
}
function allowed(u){
 try{const x=new URL(u);return x.protocol==='https:'&&ALLOWED.has(x.hostname)}catch{return false}
}
async function main(){
 const check=await governor();
 let browser=null;
 let result={time:new Date().toISOString(),test:'HEADLESS_OFFICIAL_ONLY',
   forbidden_sites:['www.realestate.com.au','www.domain.com.au'],
   avoided_forms:true,no_user_profile:true,resource_governor:check,pages:[]};
 try{
  browser=await chromium.launch({
   executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
   headless:true,args:['--no-first-run','--disable-extensions','--disable-background-networking'],
   timeout:20000
  });
  const context=await browser.newContext({serviceWorkers:'block',acceptDownloads:false,
    viewport:{width:1250,height:850}});
  await context.route('**/*',route=>{
   const url=route.request().url();
   if(allowed(url))return route.continue();
   return route.abort('blockedbyclient');
  });
  for(const url of PAGES){
   const page=await context.newPage();
   try{
    const response=await page.goto(url,{waitUntil:'domcontentloaded',timeout:20000});
    const title=await page.title();
    const h1=await page.locator('h1').first().innerText({timeout:2500}).catch(()=>null);
    const body=(await page.locator('body').innerText({timeout:4000}).catch(()=>''))?.slice(0,900);
    const challenge=/verify you are human|access denied|checking your browser|captcha/i.test(title+' '+(body||''));
    result.pages.push({url,status:response?.status()||null,title,h1,
      access:challenge?'BLOCKED_CHALLENGE':'HEADLESS_PAGE_READ_ONLY'});
    console.log('GOV_PLAYWRIGHT',response?.status(),title,url,'challenge',challenge);
   }catch(e){
    result.pages.push({url,access:'ERROR_OR_BLOCKED',error:String(e.message).slice(0,250)});
    console.log('GOV_PLAYWRIGHT_UNAVAILABLE',url,String(e.message).slice(0,130));
   }finally{await page.close()}
  }
  await context.close();
 }finally{
  if(browser)await browser.close().catch(()=>{});
  await fs.writeFile(OUTPUT,JSON.stringify(result,null,2)+'\n');
 }
}
main().catch(e=>{console.error(e.message);process.exitCode=1});
