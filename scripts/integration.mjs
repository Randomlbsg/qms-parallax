// Local end-to-end protocol test: use real Python urllib requests over an in-memory
// transport. No external server, production session, database or credentials.
import {spawn,spawnSync} from 'node:child_process';
import {createInterface} from 'node:readline';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
import worker from '../worker/index.js';
import {engine} from '../source/engine.js';
import {localDB} from './local-db.mjs';
const base=readFileSync('source/agent.py','utf8').match(/BASE = "(.*?)"/)[1];
const env={DB:localDB()};
let cookie='';
async function visit(page){
 const req=new Request(base+'/api/'+page,{method:'POST',headers:{Origin:base,'X-Orbit':'node',Cookie:cookie}});
 const res=await worker.fetch(req,env);
 assert.equal(res.status,200);
 cookie=res.headers.get('set-cookie')?.split(';')[0]??cookie;
 return res.json()
}
const {code}=await visit('link');
const py=spawn('python3',['-B','-I','-u','-c',`
import json,io,runpy,sys,tempfile
from pathlib import Path
a=runpy.run_path('source/agent.py')
class Transport:
    def open(self,req,timeout):
        print(json.dumps([req.full_url,dict(req.header_items()),req.data.decode()]))
        return io.BytesIO(input().encode())
def rpc(url,method=None,params=()):
    if method=='eth_chainId': return '0x4c18'
    if method=='eth_blockNumber': return '0x500'
    if method=='eth_getBlockByNumber': return {'number':'0x4fe','hash':'0x'+'11'*32,'timestamp':'0x1'}
    return dict(is_syncing=False,sync_distance='0')
a['measure'].__globals__.update(get=rpc,opener=Transport())
token=a['send']('pair',{'code':input()})['token']
with tempfile.TemporaryDirectory() as root:
    import time
    from unittest.mock import patch
    now=int(time.time())
    with a['closing'](a['connect_db'](Path(root)/"history.sqlite3",True)) as db:
        failed=dict(a['reading'](),pe="head=timeout",ph=None)
        a['record'](db,now-60,failed)
    with patch('time.time',return_value=now):
        payload=a['payload'](Path(root),None)
    assert a['send']('push',payload,token)['ok']
assert a['revoke'](token)
`],{stdio:['pipe','pipe','inherit']});
const finished=new Promise(resolve=>py.on('exit',resolve));
py.stdin.write(code+'\n');
let routes=[],result;
for await(const line of createInterface({input:py.stdout})){
 const [url,headers,body]=JSON.parse(line);
 assert.equal(new URL(url).origin,base);
 routes.push(new URL(url).pathname);
 if(routes.at(-1)==='/api/revoke')result=await visit('node');
 const res=await worker.fetch(new Request(url,{method:'POST',body,headers}),env);
 if(!res.ok){py.kill();throw Error('Transport returned '+res.status)}
 py.stdin.write((await res.text())+'\n');
}
assert.equal(await finished,0);
assert.deepEqual(routes,['/api/pair','/api/push','/api/revoke']);
assert.equal(result.state,'live');
assert.equal(result.sample.head,1280);assert.equal(result.sample.refFinal,1278);assert.deepEqual(result.sample.incidents,[['public_rpc',result.received-60,result.received]]);
const home=readFileSync('source/home.js','utf8');
const diagnostic=runInNewContext('('+home.slice(home.indexOf('function diagnose('),home.indexOf('function diagnosis('))+')');
assert.equal(diagnostic(result),'good');
const report=runInNewContext(home.slice(home.indexOf('function diagnose('),home.indexOf('function renderReading('))+';report',{api:engine()});
const text=report(result,false);
assert.match(text,/Current diagnosis[\s\S]*Your node is in sync[\s\S]*\n\nIncident History\nPublic RPC \| Start: .* UTC \| Status: Recovered \| Observed duration: 1m \| Recovery: .* UTC/);
assert(!text.includes('head=timeout')&&!text.includes(code)&&!text.includes('HISTORICAL DEMO'));

assert.equal((await visit('node')).state,'new');
console.log('PASS: actual Python request format → Worker → SQLite → diagnostics → agent revocation (synthetic RPC, local transport)');

const key='c'.repeat(32);
const snippet=home.slice(home.indexOf('function agentCommand('),home.indexOf('function countdown('));
for(const dry of [false,true]){
 const cmd=runInNewContext(snippet+'; removalCommand(dry)',{originBase:base,checksum:'a'.repeat(64),key,dry});
 assert(cmd.includes('curl -fsS '+base+'/agent.py'));
 assert(cmd.includes('sha256sum -c - && python3 -I "$f"'));
 assert(!cmd.includes(key)&&!cmd.includes('connect')&&!cmd.includes('\n'));
 assert(cmd.endsWith(dry?' uninstall --dry-run)':' uninstall)'));
 assert.equal(spawnSync('bash',['-n','-c',cmd]).status,0);
}
console.log('PASS: copy commands are separate, checksum-pinned, valid shell and contain no pairing code');
const context={originBase:base,checksum:'a'.repeat(64),key};
function setup(a,b){
 const $=id=>({value:id==='rethPort'?a:b});
 return runInNewContext(snippet+'; command()',{...context,$});
}
assert(setup('','').endsWith('connect '+key+')'));
assert(setup('18545','15052').endsWith('connect '+key+' --ports 18545 15052)'));
for (const [a,b] of [['8545',''],['0','5052'],['65536','5052'],['1234','1234'],['2;id','5052'],['85.4','5052'],['1e4','5052']])assert.equal(setup(a,b),'');
const lag=runInNewContext('('+home.slice(home.indexOf('function finalityLag('),home.indexOf('function network()'))+')',{api:engine()});
for(const [h,f,chain,out] of [[100,98,19480,2],[100,100,19480,0],[98,100,19480,null],[null,98,19480,null],[98,null,19480,null],[100,98,1,null]]){
 assert.equal(lag({chain:{value:chain},head:{value:{height:h}},final:{value:{height:f}}}),out);
}
assert.equal(lag(null),null);
console.log('PASS: default and explicit connection commands, invalid input, finality lag and missing readings');
