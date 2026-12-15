import {invokeGoogleProfileTool} from '/Users/priya/.local/share/mac-mcp-gateway/src/google-profile-bridge.mjs';
import {chromium} from '/Users/priya/Projects/Little_Lessons_Big_Hearts/Experiments/ThreeJS_Football_Cinematic/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';
const r=await invokeGoogleProfileTool('google_profile_cdp_context',{slot:1,autoOpen:false});
const v=JSON.parse(r.content[0].text);
if(!v.verified||!v.endpoint)throw Error(v.error||'Profile not verified');
const browser=await chromium.connectOverCDP(v.endpoint);
const p=await browser.contexts()[0].newPage();
try{
 const response=await p.goto('https://www.microburbs.com.au/developers/api-docs',{waitUntil:'domcontentloaded',timeout:25000});
 await p.waitForTimeout(2500);
 const data={status:response?.status(),url:p.url(),title:await p.title(),text:(await p.locator('body').innerText()).slice(0,25000),buttons:await p.getByRole('button').allTextContents(),links:await p.locator('a').evaluateAll(a=>a.filter(e=>/playground|sandbox|demo|api/i.test(e.innerText)).slice(0,35).map(e=>({text:e.innerText,href:e.href})))};
 console.log(JSON.stringify(data,null,2));fs.writeFileSync('data/microburbs_browser_probe.json',JSON.stringify(data,null,2));
 // The opened tab is preserved for the next explicit playground action.
 console.log('OWNED_TAB_URL',p.url());
} finally {await browser.close();}
