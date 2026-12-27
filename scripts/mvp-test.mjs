import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import worker from '../worker/index.js';
import {localDB} from './local-db.mjs';
import {engine} from '../source/engine.js';
const code=readFileSync('source/home.js','utf8');
const lib=runInNewContext(code.slice(code.indexOf('function diagnose('),code.indexOf('function renderReading('))+';({diagnosis,report,historical})',{api:engine()});
let now=Date.now();Date.now=()=>now;
const at=Math.floor(now/1000)-12;
const sample={taken:at,head:120,final:118,reference:120,refFinal:118,beacon:'ok',distance:0,rpc:'ok',match:true,incidents:[['public_rpc',at-120,at-60],['casimir_api',at-604740,at-604700]]};
const env={DB:localDB()},root='https://demo.test';
async function req(path,cookie='',data,token){
 const headers=data?{'Content-Type':'application/json'}:{Origin:root,Cookie:cookie,'X-Orbit':'node'};
 if(token)headers['X-Parallax-Token']=token;
 const r=await worker.fetch(new Request(root+'/api/'+path,{method:'POST',headers,body:JSON.stringify(data)}),env);
 return {status:r.status,...await r.json(),cookie:r.headers.get('set-cookie')?.split(';')[0]}
}
const a=await req('link'),b=await req('link');
const {token}=await req('pair','',{code:a.code});
const push=data=>req('push','',data,token);
for(const bad of [{taken:at-300},{taken:at+500},{refFinal:'private'},{logs:'private'},{incidents:Array(9).fill(sample.incidents[0])},{incidents:[['unknown',at,null]]},{incidents:[['local_rpc',at,at-1]]},{incidents:[['public_rpc',at-605000,null]]},{incidents:[['local_rpc',at,null,'private']]}]){
 assert.equal((await push({...sample,...bad})).status,400)
}
assert.equal((await push(sample)).status,200);
const n=await req('node',a.cookie);
assert.equal(n.received,at);assert.deepEqual(n.sample,sample);
assert.equal((await req('node',b.cookie)).sample,undefined);
for(const [change,key] of [[{},'good'],[{match:false},'conflict'],[{reference:null},'public'],[{beacon:'unknown'},'beacon'],[{distance:20,beacon:'syncing'},'syncing'],[{head:110},'behind'],[{final:109},'delayed'],[{rpc:'down'},'local'],[{final:110,refFinal:110},'lag'],[{incidents:[['public_head_stall',at-300,null]]},'reference']]){
 const row={...n,sample:{...sample,...change}};
 assert.equal(lib.diagnosis(row).code,key);
 const report=lib.report({...row,ip:'192.0.2.1',token,logs:'raw data'},false);
 assert(!report.includes(token)&&!report.includes('192.0.2.1')&&!report.includes('raw data')&&!report.includes(a.code));
 assert(/UTC/.test(report)&&/Recommendation/.test(report)&&/Casimir/.test(report))
}
assert.equal(lib.diagnosis({}).code,'offline');
assert.equal(lib.diagnosis(lib.historical(false)).code,'public');
assert.equal(lib.diagnosis(lib.historical(true)).code,'good');
assert(lib.report(lib.historical(true),true).includes('HISTORICAL DEMO'));
now+=160000;
const stale=await req('node',a.cookie);
assert.equal(lib.diagnosis(stale).code,'stale');assert.equal(stale.sample.incidents.length,1);
now+=600000;
assert.equal(lib.diagnosis(await req('node',a.cookie)).code,'offline');
await req('unlink',a.cookie);
assert.equal((await req('node',a.cookie)).state,'new');
assert.equal(env.DB.db.prepare('select count(*) as n from links where sample is not null').get().n,0);
const c=await req('link');
const pair=await req('pair','',{code:c.code});
assert.equal((await req('push','',{...sample,taken:Math.floor(now/1000),incidents:[]},pair.token)).status,200);
now+=86401000;await worker.scheduled({},env);
assert.equal(env.DB.db.prepare('select count(*) as n from links').get().n,0);
console.log('PASS: incident schema, owner only, report allowlist, example replay, stale/offline, unlink and expiry');
const plain=await worker.fetch(new Request('http://demo.test/api/link',{method:'POST'}),env);
assert.equal(plain.status,403);
for(const route of ['/','/orbit.js','/orbit.css','/agent.py','/alerts.py']){
 const r=await worker.fetch(new Request(root+route),env);
 assert.equal(r.status,200);
 assert(!/[\u0400-\u04ff]/.test(await r.text()),'Non-English UI on '+route)
}
console.log('PASS: HTTPS guard and English-only published assets');
const openReport=lib.report({...n,now:at+864,sample:{...sample,incidents:[['casimir_api',at-65,null]]}},false);
assert.match(openReport,/Offline[\s\S]*Casimir API .*Open at last sample .*Observed duration: 1m 5s .*Recovery: not observed/);
assert(lib.report({...n,sample:{...sample,incidents:[]}},false).includes('No incidents in the available history.'));
