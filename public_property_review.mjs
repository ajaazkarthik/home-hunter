/* Guided single-address public UI; no signup, payment, private APIs or bulk scraping. */
import {invokeGoogleProfileTool} from '/Users/priya/.local/share/mac-mcp-gateway/src/google-profile-bridge.mjs';
import {chromium} from '/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';
const [mode,address]=process.argv.slice(2);
if(!['propertylookup','buildingtrace'].includes(mode)||!address)throw Error('Usage: node public_property_review.mjs propertylookup|buildingtrace "full NSW address"');
const v=JSON.parse((await invokeGoogleProfileTool('google_profile_cdp_context',{slot:1,autoOpen:false})).content[0].text);if(!v.verified)throw Error(v.error);
const b=await chromium.connectOverCDP(v.endpoint),p=await b.contexts()[0].newPage();
const file='data/'+mode+'_observations.json',item={address,checked_on:new Date().toISOString(),status:'FAILED'};
const norm=s=>s.toLowerCase().replace(/[^a-z0-9]/g,'');
const money=s=>Number(s.replace(/[^0-9]/g,''));
try{
 if(mode==='propertylookup'){
  if(!/^.+, .+ NSW \d{4}$/i.test(address))throw Error('Exact NSW street/suburb/postcode required');
  await p.goto('https://propertylookup.com.au/',{waitUntil:'domcontentloaded',timeout:18000});
  await p.getByPlaceholder('Search an Australian address').first().fill(address.replace(/ NSW \d{4}$/,'').replace(',',''));
  await p.getByText(address,{exact:true}).first().click({timeout:10000});
  const link=p.locator('a[href^="/property-details/"],a[href^="https://propertylookup.com.au/property-details/"]').filter({hasText:'Explore this address'}).first();
  await link.waitFor({timeout:8000});
  const u=new URL(await link.getAttribute('href'),p.url());
  if(u.origin!=='https://propertylookup.com.au'||!/^\/property-details\/[a-f0-9-]+$/.test(u.pathname))throw Error('No exact generated address link');
  await p.goto(u.href,{waitUntil:'domcontentloaded',timeout:18000});
  await p.getByText('PROPERTY INFORMATION',{exact:true}).waitFor({timeout:12000});
  const t=await p.locator('body').innerText();
  const lines=t.split('\n').map(x=>x.trim()).filter(Boolean);
  const i=lines.indexOf('PROPERTY ADDRESS');
  if(i<0||norm(lines[i+1]+' '+lines[i+2])!==norm(address))throw Error('Report address mismatch');
  const j=lines.indexOf('Property details'),k=lines.indexOf('SALE HISTORY');
  if(j<0||k<=j)throw Error('Property facts section missing');
  const facts=lines.slice(j+1,k);
  item.source=p.url();item.dwelling_type=facts[0];
  for(const [name,pattern] of [['beds',/^(\d+) beds?$/i],['bathrooms',/^(\d+) baths?$/i],['parking',/^(\d+) car spaces?$/i],['reported_area_m2',/^([\d,.]+) m²$/]]){
   const match=facts.map(s=>s.match(pattern)).find(Boolean);if(match)item[name]=Number(match[1].replaceAll(',',''));
  }
  // The site's unlabeled area is ambiguous for units; preserve as reported, never substitute unit land.
  item.sales=[];
  const end=lines.indexOf('Map Insights',k);
  for(let n=k+1;n<(end>k?end:Math.min(k+50,lines.length));n++){
   const m=lines[n].match(/^Sold (\d{1,2} [A-Za-z]{3} \d{4})$/);
   if(!m)continue;
   const pval=lines.slice(Math.max(k+1,n-5),n).reverse().map(z=>z.match(/^\$[\d,]+(?:\.\d{2})?(?:\s+\d{1,2} [A-Za-z]{3} \d{4})?$/)).find(Boolean);
   if(!pval)continue;
   const amt=pval[0].match(/^\$[\d,]+/)[0];
   const dt=new Date(m[1]+' 12:00:00 UTC');
   if(!Number.isNaN(dt.getTime()))item.sales.push({amount:money(amt),date:dt.toISOString().slice(0,10),source:'PropertyLookup reported sale',url:item.source});
  }
  item.status='RETRIEVED';item.note='Provider-reported attributes; land-area label not established for units. Compare current listing and title; do not overwrite conflicting facts. Map layers not extracted.';
 }else{
  const control=/^SP\d+$/i.test(address);
  const base=address.replace(/^\d+[A-Za-z]?\//,'');
  const query=control?address:base.replace(/ NSW \d{4}$/i,'').replace(',','');
  await p.goto('https://buildingtrace.com/',{waitUntil:'domcontentloaded',timeout:18000});
  const input=p.getByPlaceholder('Street, SP number or builder');
  await input.fill(query);await input.press('Enter');
  await p.waitForURL(u=>u.pathname.startsWith('/search')||u.pathname.startsWith('/building/'),{timeout:12000});
  await p.waitForTimeout(800);
  if(p.url().includes('/search')){
   const txt=await p.locator('body').innerText();
   if(/0 RESULTS FOR|No building here matches/i.test(txt)){
    item.status='NO_MATCH';item.source=p.url();item.note='Provider no match; not evidence of no defects or orders.';
   }else{
    const links=await p.locator('a[href*="/building/"]').evaluateAll(a=>a.filter(e=>e.getClientRects().length).map(e=>({href:e.href,text:e.innerText})));
    const needle=norm(query);const matches=links.filter(x=>norm(x.text).includes(needle));
    if(matches.length!==1){item.status='AMBIGUOUS_MATCH';item.source=p.url();item.note='No unique exact building match; manual review required.';}
    else await p.goto(matches[0].href,{waitUntil:'domcontentloaded',timeout:18000});
   }
  }
  if(p.url().includes('/building/')){
   const t=await p.locator('body').innerText(),l=t.split('\n').map(x=>x.trim()).filter(Boolean);
   const h=await p.locator('h1').first().innerText();
   if(control?!t.includes(address.toUpperCase()):!norm(t.slice(0,1800)).includes(norm(base.replace(/ NSW \d{4}$/i,'').replace(',',''))))throw Error('Building identity not verified');
   item.source=p.url();item.heading=h;item.strata_plan=t.match(/STRATA PLAN (SP\d+)/i)?.[1]||null;
   const first=l.indexOf('FIRST OCCUPATION CERT.');
   item.first_oc=first>=0?l[first+1]:null;
   const builder=l.indexOf('BUILT BY');item.builder=builder>=0?l.slice(builder+1,builder+4).find(x=>!/^(CONFIRMED|NOT CONFIRMED)$/i.test(x)):null;
   const orders=l.indexOf('ORDERS IN FORCE');item.orders=orders>=0?l[orders+1]:null;
   item.records_as_of=t.match(/RECORDS AS OF ([^\n]+)/i)?.[1]||null;
   item.status=control?'CONTROL_RETRIEVED':'BUILDING_RETRIEVED';
   item.note='Building-level only, not the individual unit. Occupation certificate date is not exact build year. Order register is time-limited, no absence-as-safety clearance.';
  }
 }
}catch(e){item.error=e.message.slice(0,260)}
finally{
 const d=fs.existsSync(file)?JSON.parse(fs.readFileSync(file,'utf8')):{rows:[],attempts:[]};
 const old=d.rows.find(x=>x.address===address);
 if(item.status!=='FAILED'||!old){d.rows=d.rows.filter(x=>x.address!==address);d.rows.push(item)}
 d.attempts.push({address,checked_on:item.checked_on,status:item.status,error:item.error});
 d.generated=new Date().toISOString();
 fs.writeFileSync(file+'.tmp',JSON.stringify(d,null,2));fs.renameSync(file+'.tmp',file);
 console.log(JSON.stringify(item,null,2));await p.close();await b.close();
}
