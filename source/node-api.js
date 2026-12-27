// Pair a browser and a write-only publisher. Only digests of the three secrets persist.
const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,'0')).join('');
const secret=(size=32)=>hex(crypto.getRandomValues(new Uint8Array(size)));
const digest=async s=>hex(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(s)));
const json=(value,status=200,cookie)=>{
 const r=serve(JSON.stringify(value),'application/json',status);
 if(cookie)r.headers.set('Set-Cookie',cookie);
 return r
};
const denied=(status=403)=>json({error:status},status);
const cookieName='__Host-parallax';
const session=(s,ttl=7776000)=>cookieName+'='+s+'; Path=/; Max-Age='+ttl+'; Secure; HttpOnly; SameSite=Strict';
const incidentKind=/^(?:local_rpc|public_rpc|casimir_api|casimir_sync|hash_check|hash_mismatch|height_gap_(?:head|finalized)|(?:local|public)_(?:head|finalized)_(?:stall|decrease))$/;
function validMetrics(x,now){
 const fields='beacon,distance,final,head,match,reference,rpc';
 if(!x||typeof x!=='object'||Array.isArray(x))return false;
 const keys=Object.keys(x).sort().join(',');
 if(keys!==fields){
  if(keys!=='beacon,distance,final,head,incidents,match,refFinal,reference,rpc,taken')return false;
  if(!Number.isSafeInteger(x.taken)||x.taken<now-150||x.taken>now+30)return false;
  if(!Array.isArray(x.incidents)||x.incidents.length>8)return false;
  for(const item of x.incidents){
   if(!Array.isArray(item)||item.length!==3)return false;
   const [kind,start,end]=item;
   if(typeof kind!=='string'||!incidentKind.test(kind)||!Number.isSafeInteger(start)||start<x.taken-604800||start>x.taken||
      (end!==null&&(!Number.isSafeInteger(end)||end<start||end>x.taken)))return false
  }
  if(x.refFinal!==null&&(!Number.isSafeInteger(x.refFinal)||x.refFinal<0||x.refFinal>1e12||
      (x.reference!==null&&x.refFinal>x.reference)))return false;
  if(x.match!=null&&(x.final==null||x.refFinal==null))return false;
 }
 const n=v=>v===null||(Number.isSafeInteger(v)&&v>=0&&v<=1e12);
 return [x.head,x.final,x.reference,x.distance].every(n)&&[true,false,null].includes(x.match)&&
 ['ok','wrong','down'].includes(x.rpc)&&['ok','syncing','unknown'].includes(x.beacon)&&
 (x.rpc!=='ok'||(x.head!=null&&x.final!=null&&x.final<=x.head))&&
 (x.beacon!=='ok'||x.distance===0)
}
async function bodyOf(req){
 if(req.headers.get('content-type')?.split(';')[0]!=='application/json'||Number(req.headers.get('content-length'))>1200)return null;
 const stream=req.body?.getReader();if(!stream)return null;
 try{
  let all='',total=0;
  while(true){let {done,value}=await stream.read();if(done)break;
   total+=value.byteLength;if(total>1200){await stream.cancel();return null}
   all+=new TextDecoder().decode(value)}
  return JSON.parse(all)
 }catch{return null}
}
async function nodeRoute(req,env,path){
 const agent=path==='/api/pair'||path==='/api/push'||path==='/api/revoke',url=new URL(req.url);
 if(req.method!=='POST')return denied(405);
 if(!agent&&(req.headers.get('Origin')!==url.origin||req.headers.get('X-Orbit')!=='node'))return denied();
 if(agent&&req.headers.has('Origin'))return denied();
 const now=Math.floor(Date.now()/1000);
 const db=env?.DB;
 if(!db)return denied(503);
 const q=(sql,...args)=>db.prepare(sql).bind(...args);
 // Agent credentials are accepted only on agent routes, never for reading.
 if(agent){
  const body=await bodyOf(req);
  if(path==='/api/pair'){
   if(!body||Object.keys(body).join()!=='code'||typeof body.code!=='string'||!/^[0-9a-f]{32}$/.test(body.code))return denied();
   const token=secret();
   const result=await q('UPDATE links SET code=NULL,sender=?,expires=? WHERE code=? AND expires>? AND sender IS NULL',await digest(token),now+600,await digest(body.code),now).run();
   return result.meta.changes===1?json({token}):denied();
  }
  const token=req.headers.get('X-Parallax-Token');
  if(!/^[a-f0-9]{64}$/.test(token||''))return denied();
  if(path==='/api/revoke'){
   // No viewer ID, lookup result, or metric data is accepted or returned.
   if(!body||Object.keys(body).length!==1||body.action!=='uninstall')return denied(400);
   await q('DELETE FROM links WHERE sender=?',await digest(token)).run();
   return json({ok:true})
  }
  if(!validMetrics(body,now))return denied(400);
  const at=body.taken??now;
  if(body.incidents)body.incidents=body.incidents.filter(e=>e[1]>=now-604800);
  const writer=await digest(token);
  const result=await q(`UPDATE links SET
   head_since=CASE WHEN coalesce(json_extract(sample,'$.taken'),received)>=? AND json_extract(sample,'$.head')=? THEN head_since ELSE ? END,
   final_since=CASE WHEN coalesce(json_extract(sample,'$.taken'),received)>=? AND json_extract(sample,'$.final')=? THEN final_since ELSE ? END,
   sample=?,received=?,expires=? WHERE sender=? AND expires>? AND (received IS NULL OR received<=?)
   AND (received IS NULL OR coalesce(json_extract(sample,'$.taken'),received)<? )`,
   at-150,body.head,at,at-150,body.final,at,JSON.stringify(body),now,at+86400,writer,now,now-15,at).run();
  if(result.meta.changes!==1){
   const found=await q('SELECT 1 AS seen FROM links WHERE sender=? AND expires>?',writer,now).first();
   return denied(found?429:410)
  }
  if(crypto.getRandomValues(new Uint8Array(1))[0]<4)await cleanup();
  return json({ok:true})
 }
 async function cleanup(){await q('DELETE FROM links WHERE viewer IN (SELECT viewer FROM links WHERE expires<=? LIMIT 128)',now).run()}
 const value=req.headers.get('cookie')?.match(/(?:^|;\s*)__Host-parallax=([a-f0-9]{64})(?:;|$)/)?.[1];
 const viewer=value?await digest(value):null;
 if(path==='/api/link'){
  const replace=req.headers.get('X-Replace-Version');
  const owner=value||secret(),key=viewer||await digest(owner),code=secret(16);
  const hash=await digest(code),expires=now+300;
  let out;
  if(replace!==null){
   if(!viewer||!/^[a-f0-9]{64}$/.test(replace))return denied();
   const current=await q('SELECT code FROM links WHERE viewer=? AND sender IS NULL AND expires>?',viewer,now).first();
   if(!current?.code||await digest(current.code)!==replace)return denied(409);
   // Only replace the pending code this tab saw. Pairing or a competing renewal wins atomically.
   out=await q(`UPDATE links SET code=?,expires=? WHERE viewer=? AND code=? AND sender IS NULL AND expires>?`,
    hash,expires,viewer,current.code,now).run()
  }else{
   await cleanup();
   out=await q(`INSERT INTO links(viewer,code,expires) SELECT ?,?,?
    WHERE (SELECT count(*) FROM links WHERE sender IS NULL)<2000
    ON CONFLICT(viewer) DO UPDATE SET code=excluded.code,expires=excluded.expires
    WHERE links.sender IS NULL AND links.expires<=?`,key,hash,expires,now).run()
  }
  if(out.meta.changes!==1)return denied(409);
  return json({code,expires,version:await digest(hash)},200,session(owner))
 }
 if(path==='/api/unlink'){
  if(viewer)await q('DELETE FROM links WHERE viewer=?',viewer).run();
  return json({state:'new'},200,session('',0))
 }
 if(path!=='/api/node')return denied(404);
 const row=viewer?await q('SELECT received,sample,head_since,final_since,expires,code FROM links WHERE viewer=? AND expires>?',viewer,now).first():null;
 if(!row)return json({state:'new'});
 if(row.code)return json({state:'waiting',expires:row.expires,now,version:await digest(row.code)});
 if(!row.sample)return json({state:'paired',now,expires:row.expires});
 const sample=JSON.parse(row.sample);
 if(sample.incidents)sample.incidents=sample.incidents.filter(e=>e[1]>=now-604800);
 return json({state:'live',now,received:sample.taken??row.received,headSince:row.head_since,finalSince:row.final_since,sample},200,session(value))
}
