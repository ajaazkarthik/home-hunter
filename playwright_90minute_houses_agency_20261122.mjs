import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
const targets=[
 {address:'11B Hughes Street, Leumeah',url:'https://property.ljhooker.com.au/residential-leumeah-nsw-house-11b-hughes-street-1qqbfgq',host:'property.ljhooker.com.au'},
 {address:'17 Jirramba Court, Glenmore Park',url:'https://rwng.com.au/properties/residential-for-sale/nsw/glenmore-park-2745/house/3615293',host:'rwng.com.au'},
 {address:'109 Samarai Road, Whalan',url:'https://www.bhgre.com.au/office/propertysolutions/property/residential/buy/nsw/2770/whalan/2005331',host:'www.bhgre.com.au'}
];
let browser,page;
const results=[];
try{
 browser=await chromium.connectOverCDP('http://127.0.0.1:9331',{timeout:9000});
 const ctx=browser.contexts()[0];if(!ctx)throw Error('NO_AUTHORISED_CHROME_CONTEXT');
 page=await ctx.newPage();
 for(const t of targets){
  const r={address:t.address,url:t.url,method:'ON_DEMAND_ONE_PROPERTY_READ_ONLY',scraped_rea_domain:false};
  try{
   if(new URL(t.url).hostname!==t.host)throw Error('UNEXPECTED_DOMAIN');
   const resp=await page.goto(t.url,{waitUntil:'domcontentloaded',timeout:16500});
   const host=new URL(page.url()).hostname;
   if(host!==t.host)throw Error('REDIRECT_OFF_ALLOWLIST__STOP');
   let text=await page.locator('body').innerText({timeout:5000});
   const title=await page.title();
   if(/captcha|verify you are human|access denied|challenge in progress|checking your browser/i.test(title+' '+text.slice(0,400)))throw Error('ACCESS_CHALLENGE__STOP');
   r.status=resp?.status();r.page_title=title.slice(0,130);
   r.address_visible=text.toLowerCase().includes(t.address.toLowerCase());
   const prices=[...text.matchAll(/(?:price guide|\$)\s*(?:\$)?\s*([\d,]{5,})(?:\s*[-–to]+\s*\$\s*([\d,]{5,}))?/gi)].slice(0,7).map(m=>m[0].slice(0,75));
   r.price_matches=prices;
   r.for_sale_label=/\bfor sale\b/i.test(text.slice(0,4500));
   r.explicit_under_offer=/\bunder offer\b|\bunder contract\b|\bsold\b/i.test(text.slice(0,550));
   r.detail_excerpt=text.slice(Math.max(0,text.toLowerCase().indexOf(t.address.toLowerCase())),Math.max(0,text.toLowerCase().indexOf(t.address.toLowerCase()))+500);
   r.review='SOURCE_READ_ONLY_OK__AGENT_AVAILABILITY_NOT_INDEPENDENTLY_CONFIRMED';
  }catch(e){r.review='BLOCKED_OR_UNAVAILABLE';r.error=String(e.message||e).slice(0,170)}
  results.push(r);
  console.log(JSON.stringify({address:r.address,status:r.status,review:r.review,prices:r.price_matches,under_offer:r.explicit_under_offer,error:r.error},null,2));
 }
}finally{
 if(page)await page.close().catch(()=>{});
 await fs.writeFile('data/playwright_90minute_houses_agency_20261122.json',JSON.stringify({checked_on:new Date().toISOString(),read_only:true,owned_tab_closed:!!page,rows:results},null,2)+'\n');
 process.exit(0);
}
