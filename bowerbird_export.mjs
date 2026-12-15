/* Official public Analyst CSV export only. No private endpoints. */
import {invokeGoogleProfileTool} from '/Users/priya/.local/share/mac-mcp-gateway/src/google-profile-bridge.mjs';
import {chromium} from '/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';
import path from 'node:path';
const dir=path.resolve('data/free_source_cache');fs.mkdirSync(dir,{recursive:true});
const v=JSON.parse((await invokeGoogleProfileTool('google_profile_cdp_context',{slot:1,autoOpen:false})).content[0].text);if(!v.verified)throw Error(v.error||'Profile unverified');
const b=await chromium.connectOverCDP(v.endpoint),p=await b.contexts()[0].newPage();
try{
 const r=await p.goto('https://bowerbirdau.com/analyst#explore',{waitUntil:'domcontentloaded',timeout:18000});
 if(r?.status()!==200)throw Error('Analyst page not available');
 const button=p.getByRole('button',{name:'CSV',exact:true});await button.waitFor({timeout:12000});
 const body=await p.locator('body').innerText();
 if(!/4,542 of 4,542 suburbs/.test(body)&&!/(\d[\d,]*) of \1 suburbs/.test(body))throw Error('Unfiltered full suburb table not verified');
 const headers=await p.locator('th button[title]').evaluateAll(a=>a.map(e=>({label:e.innerText,title:e.title})));
 const dl=p.waitForEvent('download',{timeout:20000});await button.click();const download=await dl;
 const tmp=path.join(dir,'bowerbird_suburbs.download.csv');await download.saveAs(tmp);
 const data=fs.readFileSync(tmp,'utf8');console.log('CSV_SAMPLE',data.slice(0,3000),'rows',data.split('\n').length);
 if(data.length<50000||data.length>15000000)throw Error('Unexpected export size');
 fs.renameSync(tmp,path.join(dir,'bowerbird_suburbs.csv'));
 fs.writeFileSync(path.join(dir,'bowerbird_export_receipt.json'),JSON.stringify({retrieved_at:new Date().toISOString(),source:p.url(),headers,filename:download.suggestedFilename(),status:'DOWNLOADED',source_section:body.slice(body.indexOf('Reading it.'),body.indexOf('bowerbird',body.indexOf('Reading it.')))},null,2));
 console.log('EXPORTED',data.length,headers);
}finally{await p.close();await b.close()}
