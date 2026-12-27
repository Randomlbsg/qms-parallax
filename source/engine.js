function engine(){
 const RPC='https://rpc.testnet.qms.finance',WS='wss://rpc.testnet.qms.finance',SCAN='https://testnet.qmsscan.io/api/v2/blocks/',CHAIN=19480;
 function check(test,code='invalid'){if(!test)throw Error(code)}
 function quantity(hex){
  check(typeof hex==='string'&&/^0x(?:0|[1-9a-f][0-9a-f]{0,13})$/i.test(hex));
  const n=Number(hex);check(Number.isSafeInteger(n));return n
 }
 function block(v){
  check(v&&/^0x[0-9a-f]{64}$/i.test(v.hash));
  return {height:quantity(v.number),hash:v.hash.toLowerCase(),time:quantity(v.timestamp)}
 }
 function safe(e){
  return /^(?:HTTP [1-5]\d\d|RPC -?\d{1,8}|invalid|timeout|offline|unexpected chain|no record|unreachable)$/.test(e?.message)?e.message:'unreachable'
 }
 async function request(url,body,signal,ms=5500){
  const ctrl=new AbortController();
  const cutoff=setTimeout(()=>ctrl.abort(),ms);
  const stop=()=>ctrl.abort();signal?.addEventListener('abort',stop,{once:true});
  try{
   if(signal?.aborted)throw Error('offline');
   const res=await fetch(url,{...(body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{}),credentials:'omit',referrerPolicy:'no-referrer',redirect:'error',signal:ctrl.signal});
   check(res.ok,'HTTP '+res.status);
   check(Number(res.headers.get('content-length'))<2097152);
   const raw=await res.text();check(raw.length<2097152);
   try{return JSON.parse(raw)}catch{throw Error('invalid')}
  }catch(e){if(ctrl.signal.aborted)throw Error('timeout');throw e}finally{clearTimeout(cutoff);signal?.removeEventListener('abort',stop)}
 }
 function unpack(json,id){
  check(json&&json.jsonrpc==='2.0'&&json.id===id);
  if(json.error)throw Error('RPC '+Number(json.error.code));
  check(Object.hasOwn(json,'result'));return json.result
 }
 async function timed(fn){
  const start=performance.now();
  try{return {value:await fn(),ms:Math.round(performance.now()-start)}}
  catch(e){return {error:safe(e),ms:Math.round(performance.now()-start)}}
 }
 async function call(id,method,params,decode,signal){
  return timed(async()=>decode(unpack(await request(RPC,{jsonrpc:'2.0',method,params,id},signal),id)))
 }
 async function probe(signal){
  const out={started:Date.now()};
  out.chain=await call(1,'eth_chainId',[],quantity,signal);
  if(out.chain.value===CHAIN&&!signal?.aborted){
   [out.head,out.final]=await Promise.all(['latest','finalized'].map((tag,i)=>call(2+i,'eth_getBlockByNumber',[tag,false],block,signal)))
  }
  out.ended=Date.now();
  return out
 }
 async function at(p,target,signal){
  const h=height(p,'final');
  if(h==null||!Number.isSafeInteger(target)||target<0||target>h||h-target>64)return null;
  if(target===h)return p.final;
  return call(7,'eth_getBlockByNumber',['0x'+target.toString(16),false],v=>{const b=block(v);check(b.height===target);return b},signal)
 }
 async function scan(final,signal){
  if(!final?.value)return null;
  return timed(async()=>{
   const v=await request(SCAN+String(final.value.height),null,signal,9000);
   check(v&&v.height===final.value.height&&/^0x[\da-f]{64}$/i.test(v.hash));
   return {height:v.height,match:v.hash.toLowerCase()===final.value.hash}
  })
 }
 async function socket(signal){
  return timed(()=>new Promise((resolve,reject)=>{
   let ws,done=false;
   const finish=(reason,v)=>{if(done)return;done=true;clearTimeout(t);signal?.removeEventListener('abort',abort);try{ws?.close()}catch{};reason?reject(Error(reason)):resolve(v)};
   const abort=()=>finish('offline'),t=setTimeout(()=>finish('timeout'),5500);
   if(signal?.aborted)return abort();
   signal?.addEventListener('abort',abort,{once:true});
   try{
    ws=new WebSocket(WS);
    ws.onopen=()=>{try{ws.send(JSON.stringify({jsonrpc:'2.0',id:4,method:'eth_chainId',params:[]}))}catch{finish('unreachable')}};
    ws.onerror=ws.onclose=()=>finish('unreachable');
    ws.onmessage=e=>{try{finish(null,quantity(unpack(JSON.parse(e.data),4)))}catch(err){finish(safe(err)==='unreachable'?'invalid':safe(err))}}
   }catch{finish('unreachable')}
  }))
 }
 const height=(p,f='head')=>p?.[f]?.value?.height??null;
 const delta=(a,b)=>a==null||b==null?null:a-b;
 const progress=(a,b,field)=>delta(height(b,field),height(a,field));
 const comparable=(a,b)=>height(a,'final')!=null&&height(a,'final')===height(b,'final');
 const match=(a,b)=>comparable(a,b)?a.final.value.hash===b.final.value.hash:null;
 const ok=p=>p?.chain?.value===CHAIN&&height(p)!=null&&height(p,'final')!=null;
 const age=p=>p?.head?.value?Math.floor(p.ended/1000)-p.head.value.time:null;
 const errors=p=>[p?.error,p?.chain?.error,p?.head?.error,p?.final?.error].filter(Boolean);
 function verdict(run){
  const {b,s,b0,s0,ws,scan}=run;
  const all=[b,s,b0,s0].filter(Boolean),codes=all.flatMap(errors);
  if(all.some(p=>p.chain?.value!=null&&p.chain.value!==CHAIN)||(ws?.value!=null&&ws.value!==CHAIN))return 'chain';
  if(run.common?.match===false||match(b,s)===false||match(b0,s0)===false||scan?.value?.match===false)return 'conflict';
  if(codes.includes('HTTP 429'))return 'limit';
  if(!ok(b)&&!ok(s))return 'unknown';
  if(!ok(b))return 'browser';
  if(!ok(s))return 'server';
  if(all.some(p=>height(p)!=null&&height(p,'final')!=null&&height(p,'final')>height(p)))return 'order';
  if(all.some(p=>age(p)>120||age(p)<-30))return 'age';
  if(Math.abs(height(b)-height(s))>5)return 'gap';
  if(!b0||!s0)return 'single';
  if(!ok(b0)||!ok(s0))return 'partial';
  const heads=[progress(b0,b),progress(s0,s)],finals=[progress(b0,b,'final'),progress(s0,s,'final')];
  if([...heads,...finals].some(n=>n<0))return 'lower';
  if(heads.some(n=>n===0))return 'flat';
  if(finals.some(n=>n===0))return 'final';
  if(match(b,s)===null&&run.common?.match!==true)return 'different';
  if(ws?.value!==CHAIN||!scan?.value)return 'extra';
  return 'good'
 }
 return {CHAIN,RPC,WS,quantity,block,probe,at,scan,socket,verdict,match,ok,progress,height,age,delta,errors};
}
export {engine};
