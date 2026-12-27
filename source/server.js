const core=engine();
let pending, cached;
async function shared(){
 if(cached&&Date.now()-cached.started<25000)return cached;
 if(!pending)pending=core.probe().then(x=>cached=x).finally(()=>pending=null);
 return pending
}
const guard={
 'Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; img-src 'self' data:",
 'Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Permissions-Policy':'camera=(), microphone=(), geolocation=()','Cache-Control':'no-store'
};
const serve=(body,type,status=200)=>new Response(body,{status,headers:{...guard,'Content-Type':type+'; charset=utf-8'}});
export default {
 async scheduled(event,env){
  const now=Math.floor(Date.now()/1000);
  await env.DB.prepare('DELETE FROM links WHERE expires<=?').bind(now).run()
 },
 async fetch(req,env){
 const url=new URL(req.url),route=url.pathname;
 if(url.protocol!=='https:'&&!['127.0.0.1','localhost','[::1]'].includes(url.hostname)){
  url.protocol='https:';
  return req.method==='GET'?Response.redirect(url.href,308):denied()
 }
 if(['/api/link','/api/node','/api/unlink','/api/pair','/api/push','/api/revoke'].includes(route)){
  try{return await nodeRoute(req,env,route)}catch{return denied(503)}
 }
 if(req.method==='GET'){
  if(route==='/alerts.py')return serve(alertsText,'text/plain');
  if(route==='/agent.py')return serve(agentText,'text/plain');
  if(route==='/')return serve(html,'text/html');
  if(route==='/orbit.js')return serve(client,'text/javascript');
  if(route==='/orbit.css')return serve(styles,'text/css');
 }
 if(req.method==='POST'&&(route==='/api/check'||route==='/api/verify')){
  if((req.headers.get('Origin')&&req.headers.get('Origin')!==url.origin)||req.headers.get('X-Orbit')!=='check')return serve('Denied','text/plain',403);
  const obs=await shared();
  const raw=req.headers.get('X-Finalized');
  const want=raw&&/^\d{1,15}$/.test(raw)?Number(raw):null;
  const height=core.height(obs,'final');
  const target=height!=null&&want!=null?Math.min(height,want):height;
  const [ref,scan]=await Promise.all([
    route==='/api/verify'&&height!=null&&target!==height?core.at(obs,target):null,
    route==='/api/verify'?core.scan(obs.final):null]);
  return serve(JSON.stringify({obs,scan,ref}),'application/json');
 }
 return serve('Not found','text/plain',404)
}};
