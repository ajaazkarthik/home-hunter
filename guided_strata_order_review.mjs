/* Guided public government lookup; no authentication, payment or personal data.
   Usage: node guided_strata_order_review.mjs strata|orders "address" "SP12345 or keyword"
   Review the public result before converting to verified observations. */
import {invokeGoogleProfileTool} from '/Users/priya/.local/share/mac-mcp-gateway/src/google-profile-bridge.mjs';
import {chromium} from '/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';
const [name,address,query]=process.argv.slice(2);
if(!['strata','orders'].includes(name)||!address||!query||(name==='strata'&&!/^SP\d+$/i.test(query)))throw Error('Usage: strata|orders "address" "SP12345 or keyword"');
const profile=JSON.parse((await invokeGoogleProfileTool('google_profile_cdp_context',{slot:1,autoOpen:false})).content[0].text);
if(!profile.verified)throw Error('Verified Chrome profile unavailable');
const b=await chromium.connectOverCDP(profile.endpoint),p=await b.contexts()[0].newPage();
const row={name,address,query,checked_on:new Date().toISOString()};
try {
 if(name==='strata'){
  await p.goto('https://www.nsw.gov.au/housing-and-construction/strata/strata-search',{waitUntil:'domcontentloaded',timeout:15000});
  await p.waitForTimeout(2500);
  const f=p.frames().find(f=>f.url().includes('stratahub.nsw.gov.au'));
  if(!f)throw Error('Public strata frame not loaded');
  await f.getByText('Strata plan number',{exact:true}).first().click({timeout:5000});
  await f.getByPlaceholder('Enter strata plan number').fill(query.replace(/^SP/i,''));
  await f.getByRole('button',{name:'Search',exact:true}).click({timeout:5000});
  await p.waitForTimeout(3000);row.text=(await f.locator('body').innerText()).slice(0,15000);
 }else{
  await p.goto('https://www.nsw.gov.au/departments-and-agencies/building-commission/register-of-building-work-orders',{waitUntil:'domcontentloaded',timeout:15000});
  await p.getByPlaceholder('Search by address, builder or other keyword').fill(query);
  await p.getByRole('button',{name:'Apply filters'}).first().click({timeout:5000});
  await p.waitForTimeout(2000);
  row.text=(await p.locator('body').innerText()).slice(0,18000);
  if(new URL(p.url()).searchParams.get('keyword')!==query)throw Error('Requested filter was not confirmed');
 }
 row.url=p.url();
}catch(e){row.error=e.message.slice(0,300)}
finally{
 const file='data/five_source_guided_observations.json',rows=fs.existsSync(file)?JSON.parse(fs.readFileSync(file,'utf8')):[];
 rows.push(row);fs.writeFileSync(file+'.tmp',JSON.stringify(rows,null,2));fs.renameSync(file+'.tmp',file);
 console.log(JSON.stringify(row,null,2));await p.close();await b.close();
}
if(row.error)process.exitCode=1;
