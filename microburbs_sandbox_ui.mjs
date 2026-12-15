import {invokeGoogleProfileTool} from '/Users/priya/.local/share/mac-mcp-gateway/src/google-profile-bridge.mjs';
import {chromium} from '/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';
const r=await invokeGoogleProfileTool('google_profile_cdp_context',{slot:1,autoOpen:false});
const v=JSON.parse(r.content[0].text);
if(!v.verified||!v.endpoint)throw Error(v.error||'Profile not verified');
const browser=await chromium.connectOverCDP(v.endpoint);
const candidates=browser.contexts()[0].pages().filter(p=>p.url()==='https://www.microburbs.com.au/developers/api-docs');
if(candidates.length!==1)throw Error('Cannot uniquely identify prior documentation tab');
const p=candidates[0];
try{
 await p.getByRole('link',{name:'Microburbs API',exact:true}).click({timeout:6000});
 await p.waitForTimeout(2000);
 const data={url:p.url(),title:await p.title(),text:(await p.locator('body').innerText()).slice(0,22000),buttons:await p.locator('button').evaluateAll(a=>a.filter(e=>e.getClientRects().length).map(e=>({text:e.innerText, aria:e.getAttribute('aria-label')})).slice(0,60)),inputs:await p.locator('input,select,textarea').evaluateAll(a=>a.filter(e=>e.getClientRects().length).map(e=>({tag:e.tagName,placeholder:e.placeholder,type:e.type,name:e.name})).slice(0,35))};
 console.log(JSON.stringify(data,null,2));fs.writeFileSync('data/microburbs_playground_controls.json',JSON.stringify(data,null,2));
}finally{await browser.close()}
