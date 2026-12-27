function canvas(id){
 const el=$(id),w=el.clientWidth,h=el.clientHeight,ratio=window.devicePixelRatio||1;
 el.width=w*ratio;el.height=h*ratio;const c=el.getContext('2d');c.scale(ratio,ratio);return {c,w,h,el}
}
function orbit(){
 if(!$('orb')||!$('orb').clientWidth)return;
 const {c,w,h}=canvas('orb');c.translate(w*.49,h*.5);c.scale(Math.min(w/390,h/210),Math.min(w/390,h/210));
 function ellipse(a,b,r,col,l=1){c.beginPath();c.ellipse(0,0,a,b,r,0,2*Math.PI);c.strokeStyle=col;c.lineWidth=l;c.stroke()}
 function dot(x,y,r,col){c.fillStyle=col;c.beginPath();c.arc(x,y,r,0,Math.PI*2);c.fill()}
 for(let i=-9;i<=9;i++)for(let j=-7;j<=7;j++)dot(i*21,j*21,.9,'#898eca45');
 for(let i=0;i<20;i++)ellipse(63+i*4,26+i*1.5,-.65+i*.05,'rgba(151,141,255,'+(.14+i*.012)+')');
 for(let i=0;i<12;i++)ellipse(79+i*4,33+i*1.7,-.58-i*.001,'rgba(91,230,205,'+(.1+.019*i)+')');
 ellipse(139,55,.30,'#a99afa',1.5);ellipse(123,50,-.59,'#68d6bf',1.5);
 for(let [x,y,col] of [[133,41,'#bbafff'],[-102,68,'#71ffdc'],[0,0,'#f1edff']]){
 let g=c.createRadialGradient(x,y,1,x,y,28);g.addColorStop(0,col+'8c');g.addColorStop(1,col+'00');dot(x,y,28,g);dot(x,y,4,col)}
}
const $=id=>document.getElementById(id),api=engine();

const fmt=n=>n==null?'—':n.toLocaleString('en-US');
const signed=n=>n==null?'—':(n>0?'+':'')+fmt(n);
const stamp=n=>new Date(n).toISOString().slice(11,19)+' UTC';
const msg=s=>({timeout:'Timed out',unreachable:'No readable response',invalid:'Invalid response',offline:'Cancelled',skipped:'Skipped'})[s]||s;
function line(k,v,t='',note=''){return '<div class="line"><span>'+k+'</span><b class="'+t+'">'+v+'</b>'+(note?'<small>'+note+'</small>':'')+'</div>'}
function sanitized(x){
 if(!x||!Number.isSafeInteger(x.ended)||!Number.isSafeInteger(x.started)||!x.chain)throw Error();
 for(const [key,v] of [['chain',x.chain],['head',x.head],['final',x.final]]){
  if(!v)continue;
  if(!Number.isSafeInteger(v.ms))throw Error();
  if(v.error){if(!/^(timeout|invalid|unreachable|offline|HTTP [1-5]\d\d|RPC -?\d{1,8})$/.test(v.error))throw Error()}
  else if(key==='chain'){if(!Number.isSafeInteger(v.value))throw Error()}
  else if(!Number.isSafeInteger(v.value.height)||!Number.isSafeInteger(v.value.time)||!/^0x[\da-f]{64}$/.test(v.value.hash))throw Error()
 }
 return x
}
async function remote(second,signal,want){
 const ctrl=new AbortController(),cancel=()=>ctrl.abort(),t=setTimeout(cancel,second?22000:12500);
 signal.addEventListener('abort',cancel,{once:true});
 try{
  const response=await fetch(second?'/api/verify':'/api/check',{method:'POST',headers:{'X-Orbit':'check',...(want!=null?{'X-Finalized':String(want)}:{})},signal:ctrl.signal,redirect:'error',cache:'no-store'});
  if(!response.ok)return {obs:{error:'HTTP '+response.status}};
  const {obs,scan,ref}=await response.json();
  if(ref)sanitized({...obs,final:ref});
  if(scan&&(!Number.isSafeInteger(scan.ms)||(!scan.error&&typeof scan.value?.match!=='boolean')||(scan.error&&!/^(timeout|invalid|unreachable|HTTP [1-5]\d\d)$/.test(scan.error))))throw Error();
  return {obs:sanitized(obs),scan,ref}
 }catch{return {obs:{error:ctrl.signal.aborted?'timeout':'unreachable'}}}
 finally{clearTimeout(t);signal.removeEventListener('abort',cancel)}
}
