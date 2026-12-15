/* Single-address, on-demand public valuation UI; no account/signup/payment.
 * Does not perform bulk crawling or use undocumented endpoints.
 * Usage: node proplo_review.mjs '16 Tyler Street' 'Jordan Springs' '2747'
 */
import {invokeGoogleProfileTool} from '/Users/priya/.local/share/mac-mcp-gateway/src/google-profile-bridge.mjs';
import {chromium} from '/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';
import path from 'node:path';
const [street,suburb,postcode]=process.argv.slice(2);
if(!street||!suburb||!/^[0-9]{4}$/.test(postcode??''))throw Error('Street, suburb, NSW postcode required');
const address=street+', '+suburb+' NSW '+postcode;
const v=JSON.parse((await invokeGoogleProfileTool('google_profile_cdp_context',{slot:1,autoOpen:false})).content[0].text);
if(!v.verified)throw Error(v.error||'Verified primary browser unavailable');
const b=await chromium.connectOverCDP(v.endpoint),p=await b.contexts()[0].newPage();
const file=path.resolve('data/free_valuation_observations.json');
function save(item){
 const d=fs.existsSync(file)?JSON.parse(fs.readFileSync(file,'utf8')):{records:[],attempts:[]};
 if(item.status==='RETRIEVED_INDICATIVE')d.records=[...d.records.filter(x=>x.address!==address),item];
 d.attempts=[...(d.attempts||[]),{address,status:item.status,as_of:item.as_of}];
 d.generated=new Date().toISOString();
 fs.writeFileSync(file+'.tmp',JSON.stringify(d,null,2));fs.renameSync(file+'.tmp',file);
}
try{
 const r=await p.goto('https://proplo.com.au/value/',{waitUntil:'networkidle',timeout:18000});
 if(r?.status()!==200)throw Error('Public valuation page not accessible');
 await p.getByPlaceholder('Your suburb or postcode').fill(suburb);
 const opt=p.getByText(new RegExp('^'+suburb.replace(/[.*+?^$(){}|[\]\\]/g,'\\$&')+' '+postcode+'(?: · .+)?$','i'));
 await opt.waitFor({timeout:7000});
 if(await opt.count()!==1)throw Error('Suburb not unique');
 await opt.click();
 await p.getByPlaceholder('e.g. 12 Smith St').fill(street);
 await p.getByText('Reveal the value →',{exact:true}).click({timeout:6000});
 await p.getByText('Estimated value',{exact:false}).first().waitFor({timeout:8000});
 const txt=await p.locator('body').innerText();
 const lines=txt.split('\n').map(x=>x.trim()).filter(Boolean);
 const i=lines.findIndex(x=>/^Estimated value · /i.test(x));
 if(i<0||lines[i+1]?.toLowerCase()!==(street+', '+suburb).toLowerCase())throw Error('Displayed address does not match request');
 const amt=x=>Number(x.replace(/[^0-9]/g,''));
 const m=lines[i+2]?.match(/^\$[\d,]+$/),ri=lines.indexOf('RANGE',i);
 const range=lines[ri+1]?.match(/^\$([\d,]+)[–—-]\$([\d,]+)$/);
 if(!m||!range)throw Error('Expected valuation format missing');
 const mid=amt(m[0]),low=amt(range[1]),high=amt(range[2]);
 if(!(0<low&&low<=mid&&mid<=high))throw Error('Invalid estimate');
 const item={address,provider:'Proplo',source:p.url(),as_of:new Date().toISOString(),status:'RETRIEVED_INDICATIVE',low,mid,high,confidence:lines[i+3],displayed_dwelling_type:lines[i].split(' · ')[1],notes:'Indicative model derived from NSW Valuer-General sales; comparability and subject land/layout not verified. No formal valuation, not an independent raw-data source.'};
 save(item);console.log(JSON.stringify(item,null,2));
}catch(e){save({address,status:'FAILED_RETAIN_PRIOR',as_of:new Date().toISOString()});throw e}
finally{await p.close();await b.close()}
