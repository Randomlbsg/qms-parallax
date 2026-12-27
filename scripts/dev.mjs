import {localDB} from './local-db.mjs';
const env={DB:localDB()};
import http from 'node:http';
import worker from '../worker/index.js';
http.createServer(async(q,r)=>{
 try{
 const origin=q.headers.origin||'http://'+q.headers.host;
 const req=new Request(origin+q.url,{method:q.method,headers:q.headers,...(q.method==="POST"?{body:q,duplex:"half"}:{})});
 const res=await worker.fetch(req,env);
 r.writeHead(res.status,Object.fromEntries(res.headers));
 r.end(Buffer.from(await res.arrayBuffer()));
 }catch{r.writeHead(503);r.end()}
}).listen(Number(process.argv.includes('--port')?process.argv[process.argv.indexOf('--port')+1]:process.env.PORT||3000),'127.0.0.1');
