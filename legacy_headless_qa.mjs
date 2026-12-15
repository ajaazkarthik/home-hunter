import {createRequire} from 'node:module';
import fs from 'node:fs/promises';
import os from 'node:os';
const require=createRequire(import.meta.url);
const {chromium}=require('/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core');
const g=JSON.parse(await fs.readFile(os.homedir()+'/Library/Logs/AgentOps/latest.json','utf8'));
if(g.heavy_job_advisory_ok!==true||Math.abs(Date.now()-Date.parse(g.time_utc))>660000)throw Error('Resource governor defers browser');
const b=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',timeout:15000});
try {
 const c=await b.newContext({serviceWorkers:'block'});
 await c.route('**/*',r=>r.abort());
 const p=await c.newPage();
 const out=[];
 for(let i=1;i<=2;i++){
  const fixture={props:{listingsMap:{['fixture-'+i]:{listingModel:{id:'fixture-'+i,address:{displayAddress:i+' Example Street, Blacktown NSW 2148'},features:{beds:3,baths:2},propertyType:'House',price:{displayPrice:'$850,000 - $900,000'},url:'/fixture-'+i}}}}};
  await p.setContent('<script id="__NEXT_DATA__" type="application/json">'+JSON.stringify(fixture)+'</script>');
  out.push(JSON.parse(await p.locator('#__NEXT_DATA__').textContent()));
 }
 await fs.writeFile('data/legacy_headless_qa_fixture.json',JSON.stringify({fixture:true,pages:out},null,2));
 console.log('HEADLESS LOCAL FIXTURE PASS',out.length,'pages; zero external calls');
}finally{await b.close()}
