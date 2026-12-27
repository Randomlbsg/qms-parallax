let detached=false, removeMode='help';
let demo=false, mine=false, net=null,scan=null,previous=null;
let node=null, key='', keyVersion='', until=0, timer, serial=0, checked=null, copied=false, error='', running=false, aborter;
const words={
 network:'Network',mine:'My Node',privacy:'Privacy',
 monitor:'Monitor My Node',
 run:'Run Diagnostics',retry:'Try again',
 one:'Copy command',
 two:'Run in terminal',
 three:'Connected',
 safe:'Only metrics and recent incident summaries over HTTPS. Keep this command private. For local Telegram integration, run as root.',
 guide:'QMS node setup guide ↗',
 ports:'Custom ports',
 apply:'Copy settings command',
 show:'Show command',source:'View agent code ↗',
 alertsTitle:'Telegram Alerts',optional:'Optional',
 alertsIntro:'Get a private message when a check fails or recovers. Use a system installation to share the local journal. Already paired? Run the same command to send a test.',
 alertsBot:'— send /newbot, choose a name and a username ending in bot. BotFather will give you a token.',
 alertsSetup:'Run the command in the terminal as the user who installed the web agent. It installs local Parallax if needed (root or sudo). If asked to set up Telegram, enter y. Then copy the token from BotFather and paste it at the hidden prompt.',
 copyAlerts:'Copy setup command',alertsSource:'View code ↗',
 alertsPair:'Press Start in your bot’s private chat. Send it the code from the terminal within 5 minutes, then press Enter in the terminal. Enter the six digits from the test message there and confirm with y to enable alerts.',
 alertsLocal:'Parallax detects the Chat ID automatically. The token and Chat ID stay on your node and go directly to Telegram, never to this site. A fully offline machine cannot send alerts.',
 alertsManage:'Check status, turn off alerts or replace a token',
 alertsRoot:'Run as root or prefix each command with sudo. Disconnecting from the site leaves alerts on.',
 alertsStatus:'Check for “Paired: yes” and “Telegram timer: ON”',alertsEnable:'Enable a paired bot',
 alertsOff:'Turn off and remove local pairing',
 alertsRotate:'To change the token, run qms-parallax telegram-off first. Revoke the old token in @BotFather, get a new one and repeat setup with the command above.',
 browser:'Linked to this browser',
 remove:'Uninstall web agent',
 settings:'Node settings',help:'Help',
 removeScope:'Removes the web agent, its timer, access token and web readings and incidents. Your QMS node, local Parallax history and Telegram stay in place.',
 removeSteps:'Run the command in the terminal as the user who installed the agent. Type y to confirm. Preview checks the installation without changing anything.',
 copyRemove:'Copy uninstall command',
 copyDry:'Copy preview command',
 showRemove:'View uninstall command',
 showDry:'View preview command',
 unlink:'Disconnect',ind:'Independent community tool',docs:'Node guide',status:'Official status'
};
function paintLabels(){
 for(const el of document.querySelectorAll('[data-i]'))el.textContent=words[el.dataset.i];
 for(const [id,on] of [['netTab',!mine&&!demo],['myTab',mine]]){
  $(id).classList.toggle('on',on);$(id).setAttribute('aria-pressed',on)
 }
 $('kicker').textContent=mine?'QMS Testnet 2 · My Node':'QMS Testnet 2 · Network';
 $('close').setAttribute('aria-label','Close');
 $('closeRemove').setAttribute('aria-label','Close');
 $('removeHeading').textContent=words[removeMode];
}
function hero(tone,state,title,details){
 document.body.style.setProperty('--state','var(--'+tone+')');
 $('state').textContent=state;$('title').textContent=title;$('description').textContent=details
}
function panel(side,name,label,tone,lines){
 $(side).textContent=name;$(side+'Badge').className='badge '+tone;$(side+'Badge').textContent=label;
 $(side+'Data').innerHTML=lines.map(row=>line(...row)).join('')
}
function stats(list){
 $('stats').innerHTML=list.map(([a,b,c])=>'<div class="panel"><span class="small">'+a+'</span><div class="value">'+b+'</div><span class="small">'+c+'</span></div>').join('');
}
const pending=()=>'Checking',na=()=>'Unavailable',ok=()=>'OK';
const moment=n=>stamp(n*1000);
function finalityLag(obs){
 const head=api.height(obs),finalized=api.height(obs,'final');
 return api.ok(obs)&&head>=finalized?head-finalized:null
}
function network(){
 $('actions').hidden=false;$('monitor').hidden=false;
 $('stamp').textContent=net?.ended?stamp(net.ended)+' · Refreshes every minute':'Auto refresh · 60 s';
 const h=api.height(net),f=api.height(net,'final'),age=api.age(net),delta=api.progress(previous,net),valid=api.ok(net),same=scan?.value?.match;
 const source=net?.chain?.value,lag=finalityLag(net);
 const unavailable=!valid&&net;
 const old=net?.ended&&Date.now()-net.ended>150000;
 if(!net)hero('main',pending(),'Reading QMS Testnet 2','Checking the public RPC and the latest finalized block.');
 else if(old)hero('warn','Insufficient data','Stale','The last public reading is over 150 seconds old. Check your connection and refresh.');
 else if(source!=null&&source!==19480)hero('bad','Chain ID','Unexpected network','The endpoint did not return the expected chain ID 19480.');
 else if(unavailable)hero('warn','Insufficient data','Public RPC unavailable or incomplete','A failed request alone does not confirm an outage. Retrying automatically.');
 else if(same===false)hero('bad','QMS Scan','Finalized blocks disagree','RPC and explorer hashes differ at the same height. Check the official status.');
 else if(same==null)hero('warn','Insufficient data','QMS Scan unavailable','The RPC responded. The explorer check could not verify finality. This alone does not establish a network outage.');
 else if(age>120&&delta===0)hero('warn','Likely issue','Possible network delay','The latest block is old and unchanged. QMS Scan verified a past block only. Check another endpoint before concluding the network has stalled.');
 else if(f>h||age>120||age< -30||delta<0)hero('warn','Public RPC','Check the latest block','The timestamp or block order is unusual. Compare with QMS Scan.');
 else if(lag>5)hero('warn','Likely issue','Elevated finality lag','More than five blocks separate head and finality. Check whether finality advances on the next reading.');
 else if(delta===0)hero('warn','Public RPC','No new block observed','Waiting for another reading before confirming a stall.');
 else hero('ok','Live',delta>0?'Blocks are advancing':'Public RPC is responding','Monitor your QMS node, diagnose incidents and receive Telegram alerts.');
 stats([['Latest block',fmt(h),delta==null?'Public RPC':signed(delta)+' since last check'],
 ['Finalized',fmt(f),'Confirmed height'],
 ['Finality Lag',fmt(lag),'Latest − finalized · blocks'],
 ['Block age',age==null?'—':fmt(age)+' s','At measurement']]);
 panel('left','Public RPC',old?'Stale':!net?pending():valid?ok():na(),old?'warn':valid?'good':net?'warn':'',[
 ['Endpoint','rpc.testnet.qms.finance'],['Chain ID',source==null?'—':String(source)],['RPC response',net?.head?.value?fmt(net.head.ms)+' ms':'—']]);
 panel('right','Finality check',old?'Stale':same==null?(!scan&&f!=null||!net?pending():na()):same?'Match':'Mismatch',old?'warn':same==null?'':same?'good':'bad',[
 ['Source','QMS Scan'],['Finalized block time',net?.final?.value&&net.final.value.time<8640000000000?moment(net.final.value.time):'—'],['Finalized hash',net?.final?.value?net.final.value.hash.slice(0,9)+'…'+net.final.value.hash.slice(-6):'—']]);
}
function diagnose(n){
 if(!n?.sample||n.received==null||n.now-n.received>600)return 'offline';
 if(n.now-n.received>150||n.received>n.now+30)return 'stale';
 const m=n.sample,open=k=>m.incidents?.some(([kind,,end])=>kind===k&&end===null);
 if(m.rpc==='wrong')return 'wrong';
 if(m.rpc!=='ok')return 'local';
 if(m.match===false)return 'conflict';
 if(m.beacon==='unknown')return 'beacon';
 if(m.beacon==='syncing'||m.distance>0)return 'syncing';
 if(n.headSince!=null&&n.received-n.headSince>=300||open('local_head_stall'))return 'stopped';
 if(n.finalSince!=null&&n.received-n.finalSince>=300||open('local_finalized_stall'))return 'final';
 if(open('local_head_decrease')||open('local_finalized_decrease'))return 'lower';
 if(m.reference==null)return 'public';
 if(m.reference-m.head>5)return 'behind';
 if(m.head-m.reference>5)return 'ahead';
 if(m.refFinal!=null&&m.refFinal-m.final>5)return 'delayed';
 if(m.refFinal!=null&&m.final-m.refFinal>5||open('public_head_stall')||open('public_finalized_stall'))return 'reference';
 if(m.head-m.final>5)return 'lag';
 if(m.match==null)return 'partial';
 return 'good'
}
function diagnosis(n){
 const code=diagnose(n);
 const confirmed='Confirmed observation',likely='Likely issue',unknown='Insufficient data';
 const [category,title,observation,action]={
 offline:[unknown,'Offline','No reading in the last ten minutes. The node’s current state is unknown.','Check host availability, the qms-parallax-link timer and outbound HTTPS.'],
 stale:[unknown,'Stale','Freshness could not be verified. Last known values are shown.','Check the system clock and agent timer. Wait for a fresh reading.'],
 wrong:[confirmed,'Wrong network','The local RPC returned a different chain ID.','Check the Reth port and QMS Testnet 2 configuration. Expected chain ID 19480.'],
 local:[likely,'Incomplete Reth response','Local chain, head or finalized data could not be verified.','Check Reth and the local RPC port. Keep it private.'],
 conflict:[confirmed,'Finalized hashes disagree','Reth and the public RPC returned different hashes at a common height.','Compare that block on QMS Scan and share this report with support before making changes.'],
 beacon:[unknown,'Casimir status unavailable','The agent could not verify the local consensus API.','Check Casimir and its local API port.'],
 syncing:[confirmed,'Casimir is syncing','The sync flag or slot distance indicates synchronization is in progress.','Watch the slot distance. If it persists, check peers and free disk space.'],
 stopped:[likely,'Local head stalled','At least five minutes without observed local head progress.','Compare with Network. If public blocks advance, inspect Reth and Casimir connectivity.'],
 final:[likely,'Finality stalled','Local finality has not advanced for at least five minutes.','Check public finality. If it is advancing, inspect Casimir sync and its connection to Reth.'],
 lower:[confirmed,'Local height decreased','A local height fell between readings.','Verify the selected network and compare the next finalized block with QMS Scan.'],
 public:[unknown,'Public RPC check incomplete','The public head is unavailable. Local checks passed. This does not establish a network outage.','Retry the public RPC check before changing your node.'],
 behind:[likely,'Your node is behind','The public head is more than five blocks ahead.','Watch the gap and check sync, connectivity and free disk space if it persists.'],
 ahead:[likely,'Public RPC is behind','The local head is more than five blocks ahead.','Compare with QMS Scan and retry the public endpoint.'],
 delayed:[likely,'Local finality is behind','Public finality is more than five blocks ahead of local finality.','Check Casimir and its connection to Reth. Compare the next two readings.'],
 reference:[likely,'Check public progress','A public height is stalled or public finality trails local finality.','Compare Network with QMS Scan before intervening locally.'],
 lag:[likely,'Elevated finality lag','More than five blocks separate local head and finality.','Check both sources for continuing finality progress. A shared delay may affect the network.'],
 partial:[unknown,'Hash check unavailable','Local checks passed. No common finalized hash could be verified.','Retry on the next reading. Verify both finalized heights.'],
 good:[confirmed,'Your node is in sync','Reth responded, Casimir was in sync and the common finalized hash matched.','No action needed for this sample.']
 }[code];
 return {code,category,title,observation,action}
}
const utc=s=>new Date(s*1000).toISOString().replace('T',' ').slice(0,19)+' UTC';
const historyTimes=[['11:21','11:22'],['11:40','11:41'],['11:47','11:49'],['12:22','12:23'],['12:27','12:28']];
function historical(recovered){
 const ts=t=>Date.parse('2026-12-26T'+t+':17Z')/1000;
 const at=ts(recovered?'12:29':'12:27');
 return {now:at,received:at,sample:{
  head:recovered?224002:223983,final:recovered?224000:223981,
  reference:recovered?224002:null,refFinal:recovered?224000:223983,
  rpc:'ok',beacon:'ok',distance:null,match:recovered?true:null,
  incidents:historyTimes.map(([start,end])=>['public_rpc',ts(start),ts(end)>at?null:ts(end)]).reverse()}}
}
function incidentName(k){
 return ({local_rpc:'Local RPC',public_rpc:'Public RPC',casimir_api:'Casimir API',casimir_sync:'Casimir sync',hash_check:'Hash check',hash_mismatch:'Hash mismatch',height_gap_head:'Head gap',height_gap_finalized:'Finality gap'})[k]||k.replaceAll('_',' ').replace(/^./,x=>x.toUpperCase())
}
function span(s){
 const m=Math.floor(s/60);
 return s===0?'Just observed':m>=60?Math.floor(m/60)+'h '+m%60+'m':m?m+'m':s+'s'
}
function historyView(n){
 const events=n.sample.incidents;
 $('eventList').innerHTML=events?.length?events.map(([kind,start,end])=>
 '<div class="event"><b>'+incidentName(kind)+'</b><span>'+utc(start)+'</span><span>'+span((end??n.received)-start)+'</span><span class="'+(end?'good':'warn')+'">'+(end?'Recovered · '+utc(end):'Open at last sample')+'</span></div>').join(''):'';
 $('eventNote').textContent=!events?'Update the web agent to include local incident history.':!events.length?'No incidents in the available history.':'Up to 8 incidents started within 7 days. Duration is observed time. Gaps can hide earlier recovery.';
 $('upgrade').hidden=!!events||demo;
 $('updateText').textContent=events?'':agentCommand('update')
}
function details(n){
 const m=n.sample,hash=m.match==null?'Unavailable':m.match?'Match':'Mismatch';
 const at=m.final!=null&&m.refFinal!=null?' at #'+Math.min(m.final,m.refFinal):'';
 return {reth:m.rpc==='wrong'?'Wrong chain':m.rpc==='ok'?'Responding':'Incomplete',casimir:m.beacon==='syncing'?'Syncing':m.beacon==='ok'?'In sync':'Unavailable',hash:hash+(m.match==null?'':at)}
}
function reportHistory(n){
 const events=n.sample.incidents;
 if(!events)return ['Incident history unavailable for this sample.'];
 if(!events.length)return ['No incidents in the available history.'];
 return events.map(([kind,start,end])=>{
  // Stop open durations at the last observation, including in stale and demo reports.
  const seconds=(end??n.received)-start;
  const duration=seconds===0?'0s':span(seconds)+(seconds>=60&&seconds%60?' '+seconds%60+'s':'');
  const status=end==null?'Open at last sample':'Recovered';
  return [incidentName(kind),'Start: '+utc(start),'Status: '+status,
   'Observed duration: '+duration,'Recovery: '+(end==null?'not observed':utc(end))].join(' | ')
 })
}
function report(n,isDemo){
 const m=n.sample,r=diagnosis(n),v=details(n),num=x=>x??'unavailable';
 return ['QMS Parallax | QMS Testnet 2 (19480)'+(isDemo?' | HISTORICAL DEMO':''),
 '',isDemo?'Diagnosis at demo sample':'Current diagnosis',
 'Sample: '+utc(n.received),...(isDemo?['Archive: 26 Dec 2026 | 104/1440 minutes sampled by 12:29:17 UTC']:['Assessed: '+utc(n.now)]),
 'Result: '+r.category+' | '+r.title,
 'At sample time: Reth '+v.reth+' | Casimir '+v.casimir+' | Slot distance '+num(m.distance),
 'Local head / finalized: '+num(m.head)+' / '+num(m.final),
 'Public RPC head / finalized: '+num(m.reference)+' / '+num(m.refFinal),
 'Head gap (public minus local): '+num(api.delta(m.reference,m.head)),
 'Common finalized hash (local vs public RPC): '+v.hash,
 'Observation: '+r.observation,'Recommendation: '+r.action,
 '','Incident History',...reportHistory(n)].join('\n')
}
function renderReading(n){
 const m=n.sample,r=diagnosis(n),v=details(n);
 const old=['stale','offline'].includes(r.code);
 const tone=r.code==='good'?'ok':['wrong','local','conflict','offline'].includes(r.code)?'bad':'warn';
 hero(tone,r.category,r.title,r.observation+' '+r.action);
 $('stamp').textContent=(demo?'Historical · ':'Last sample · ')+utc(n.received);
 stats([['Local head',fmt(m.head),'Reth'],['Finalized',fmt(m.final),'Local node'],['Head gap',signed(api.delta(m.reference,m.head)),'Public minus local'],['Slot distance',fmt(m.distance),demo?'Not recorded':'Casimir']]);
 panel('left',old?'Last known checks':'Local checks',old?r.title:m.rpc==='ok'&&m.beacon==='ok'?ok():'Review',old||m.rpc!=='ok'||m.beacon!=='ok'?'warn':'good',[
 ['Reth',v.reth],['Casimir',v.casimir],['Finality lag',fmt(api.delta(m.head,m.final))]]);
 panel('right',old?'Last comparison':'Comparison','QMS Testnet 2','',[['Public head',fmt(m.reference)],['Public finalized',fmt(m.refFinal)],['Finalized hash',v.hash]]);
 $('evidence').hidden=false;
 historyView(n)
}
let recovered=false,receivedAt=0;
function currentReading(){
 if(demo)return historical(recovered);
 if(!mine||!node?.sample)return null;
 return {...node,now:node.now+Math.max(0,Math.floor((Date.now()-receivedAt)/1000))}
}
function showDemo(after){
 clearTimeout(timer);aborter?.abort();serial++;running=false;error='';node=null;
 mine=false;demo=true;recovered=after;paint()
}
$('demo').onclick=()=>showDemo(false);
$('during').onclick=()=>showDemo(false);
$('after').onclick=()=>showDemo(true);
$('report').onclick=async()=>{
 const n=currentReading();if(!n)return;
 const text=report(n,demo);
 try{await navigator.clipboard.writeText(text);$('report').textContent='Copied';setTimeout(()=>$('report').textContent='Copy Diagnostic Report',2000)}
 catch{$('plain').textContent=text;$('plain').hidden=false}
};
function alertsCommand(){
 return '(set -eu; f=$(mktemp); trap \'rm -f "$f"\' EXIT; curl -fsS '+originBase+'/alerts.py -o "$f"; echo "'+alertsChecksum+'  $f" | sha256sum -c - && python3 -I -B "$f")'
}
function agentCommand(action){
 return '(set -eu; f=$(mktemp); trap \'rm -f "$f"\' EXIT; curl -fsS '+originBase+'/agent.py -o "$f"; echo "'+checksum+'  $f" | sha256sum -c - && python3 -I "$f" '+action+')'
}
function portFlags(a,b){
 if(!a&&!b)return '';
 if(![a,b].every(v=>/^[1-9][0-9]{0,4}$/.test(v)&&Number(v)<=65535)||a===b)return null;
 return ' --ports '+a+' '+b
}
const portsChosen=()=>portFlags($('rethPort').value,$('casimirPort').value);
function command(){
 const ports=portsChosen();
 return key&&ports!==null?agentCommand('connect '+key+ports):''
}
let portIssue=false,settingsCopied=false,settingsFallback=false;
function showPorts(live,problem=false){
 $('ports').hidden=false;
 if(live&&!problem&&node?.state==='live'&&node.now-node.received<=150&&
    node.sample.rpc==='ok'&&node.sample.beacon!=='unknown'&&portIssue){
  if(settingsCopied||settingsFallback||portsChosen()==='')resetPorts()
 }
 if(problem&&!portIssue)$('ports').open=true;
 portIssue=problem;
 const flags=portsChosen(),invalid=flags===null;
 $('apply').hidden=!live;$('apply').disabled=!flags;
 $('chosen').textContent=flags?' · '+$('rethPort').value+' / '+$('casimirPort').value:'';
 $('portHelp').textContent='Default ports are Reth 8545 and Casimir 5052. Use local ports only.'+' '+
  (live?'Enter both, then run the settings command in the terminal as the original installer.':
  'Leave both blank to use existing settings or defaults.');
 $('portMessage').className=invalid?'warn':'good';
 $('portMessage').textContent=invalid?'Enter two different numbers from 1 to 65535.':
 live?(settingsCopied?'Copied. Run it in the terminal and wait for the next reading.':settingsFallback?'Copy the settings command below.':''):
 flags&&!copied?'Ports added. Copy the connection command above.':'';
 $('portCode').hidden=!live||!flags||!settingsFallback;
 $('portCode').textContent=$('portCode').hidden?'':agentCommand('configure'+flags);
}
function resetPorts(){
 $('rethPort').value='';$('casimirPort').value='';
 $('ports').open=false;settingsCopied=false;settingsFallback=false;portIssue=false;
 $('portCode').textContent=''
}
function removalCommand(dry=false){
 return agentCommand(dry?'uninstall --dry-run':'uninstall')
}
async function copyRemoval(dry){
 const cmd=removalCommand(dry);
 $('removeText').textContent=cmd;
 $('removeCode').querySelector('summary').dataset.i=dry?'showDry':'showRemove';
 $('removeCode').querySelector('summary').textContent=(dry?words.showDry:words.showRemove);
 const note=$('removeNote');
 $('removeCode').open=false;
 try{
  await navigator.clipboard.writeText(cmd);
  note.textContent=dry?'Preview command copied':'Uninstall command copied'
 }catch{
  note.textContent='Select the command below.';
  $('removeCode').open=true;
 }
}
function codePhase(){
 if(until&&Date.now()>=until)return 'expired';
 return key&&until?'ready':'waiting'
}
function countdown(){
 if(!mine&&!demo&&net?.ended&&Date.now()-net.ended>150000&&$('title').textContent!=='Stale')network();
 if(mine&&node?.sample){
  const code=diagnose(currentReading());
  if((code==='stale'||code==='offline')&&$('title').textContent!==(code==='offline'?'Offline':'Stale'))paint()
 }
 if(!mine||!node||!['new','waiting'].includes(node.state))return;
 const phase=codePhase();
 if(phase==='expired'&&key){key='';copied=false;$('command').textContent='';$('commandBox').open=false}
 if($('copy').dataset.phase!==phase){paint();return}
 if(phase==='expired'){$('time').textContent='Code expired';return}
 if(!until)return;
 const left=Math.max(0,Math.ceil((until-Date.now())/1000));
 $('time').textContent='Code expires in '+Math.floor(left/60)+':'+String(left%60).padStart(2,'0')
}
function personal(){
 if(detached&&!node&&!error){
  $('dashboard').hidden=true;
  $('stamp').textContent='';
  hero('main','Disconnected','No linked node','This browser no longer receives readings. Open My Node again to connect.');
  return
 }
 const live=node?.state==='live',paired=node?.state==='paired',setup=!!node&&!paired&&!live;
 const stale=live&&['offline','stale'].includes(diagnose(currentReading()));
 $('dashboard').hidden=!live;$('setup').hidden=!setup;$('journey').hidden=!setup&&!paired;
 $('guideLink').hidden=setup;
 $('nodeTools').hidden=!live&&!paired;
 const phase=codePhase();
 $('copy').dataset.phase=phase;
 $('copy').hidden=!setup;
 $('retry').hidden=!error;$('run').hidden=!live||stale;
 $('actions').hidden=!error&&!setup&&(!live||stale);
 $('run').disabled=running;$('copy').disabled=running||(phase==='ready'&&portsChosen()===null);
 $('stamp').textContent=live?'Last sample · '+moment(node.received):'';
 if(!node){hero(error?'warn':'main',error?'Insufficient data':'Parallax',error?'Offline':pending(),'Checking this browser for a paired node.');return}
 $('journey').dataset.step=paired?3:copied?2:1;
 if(paired&&node.now>=node.expires-510){
   showPorts(true,true);
   hero('warn','Insufficient data','Offline','Check the agent timer and HTTPS access. If your node uses different ports, set them below.');return
 }
 if(paired){hero('main','Connected','Offline · waiting for a sample','Keep this tab open. Diagnostics will be available when the first reading arrives.');return}
 if(setup){
  showPorts(false);
  hero('main','One-time setup','Connect your QMS node','Node monitoring and diagnostics. Telegram alerts and incident history are available after connecting your node.');
  $('copy').textContent=phase!=='ready'?'Get a new code':copied?'Copied':'Copy command';
  $('commandBox').hidden=phase!=='ready'||portsChosen()===null;
  $('command').textContent=phase==='ready'&&$('commandBox').open?command():'';
  $('hint').textContent=phase==='waiting'&&until?
   'Lost the command? Getting a new code will invalidate the previous command.':
   phase==='expired'?'Request a new code to continue.':
   copied||$('commandBox').open?
   'Paste into the terminal, press Enter and keep this tab open until Connected appears.':
   'Linux · systemd · Python 3.10+ · curl';
  $('time').textContent='';countdown();return
 }
 const m=node.sample;
 showPorts(true,!stale&&(m.rpc!=='ok'||m.beacon==='unknown'));
 renderReading(currentReading());
 $('time').textContent=running?pending():checked===node.received?'Latest reading checked':'Updated every minute';
}
function paint(){
 paintLabels();
 $('helpLink').hidden=!mine;
 const alertsVisible=mine&&['paired','live'].includes(node?.state);
 $('alerts').hidden=!alertsVisible;
 if(!alertsVisible){
  for(const id of ['alerts','alertsManage','alertsCode'])$(id).open=false;
  $('alertsText').textContent=''
 }else $('alertsText').textContent=alertsCommand();
 for(const id of ['actions','setup','nodeTools','monitor','copy','run','retry','journey','ports'])$(id).hidden=true;
 $('guideLink').hidden=false;$('time').textContent='';
 $('dashboard').hidden=false;
 $('error').hidden=!error;$('error').textContent=error;
 $('mining').hidden=$('demo').hidden=mine||demo;
 $('archive').hidden=$('demoMonitor').hidden=!demo;$('evidence').hidden=true;
 $('plain').hidden=true;$('plain').textContent='';
 if(demo){
  $('kicker').textContent='Historical demo · QMS Testnet 2';
  $('during').classList.toggle('on',!recovered);$('after').classList.toggle('on',recovered);
  renderReading(historical(recovered))
 }else if(mine)personal();else network();
 if($('evidence').hidden){
  $('eventList').replaceChildren();$('eventNote').textContent='';$('updateText').textContent=''
 }
 orbit()
}
async function post(path,replace){
 const headers={'X-Orbit':'node'};
 if(replace)headers['X-Replace-Version']=replace;
 const r=await fetch('/api/'+path,{method:'POST',cache:'no-store',redirect:'error',headers,signal:AbortSignal.timeout(12500)});
 if(!r.ok)throw Error(String(r.status));
 return r.json()
}
function later(id,ms){clearTimeout(timer);if(id===serial)timer=setTimeout(()=>refresh(),ms)}
async function link(id,replace){
 const next=await post('link',replace);
 if(serial!==id)return;
 if(!/^[0-9a-f]{32}$/.test(next.code))throw Error();
 key=next.code;keyVersion=next.version;until=Date.now()+300000;copied=false;node={state:'waiting',version:next.version}
}
async function refresh(manual=false,newCommand=false,replace=null){
 if(demo||detached&&mine)return;
 if(document.hidden&&!manual&&!newCommand)return;
 const id=++serial;clearTimeout(timer);aborter?.abort();aborter=new AbortController();
 const signal=aborter.signal;error='';
 if(!mine){
  const first=await remote(true,signal);
  if(id!==serial)return;
  if(net?.started!==first.obs?.started)previous=api.ok(net)?net:null;net=first.obs;
  scan=first.scan?.value?.height===api.height(net,'final')||first.scan?.error?first.scan:{error:'unavailable'};paint();
  later(id,api.ok(net)?60000:20000);return
 }
 running=true;paint();
 try{
  const result=await post('node');if(id!==serial)return;
  if(result.state==='new'&&['live','paired'].includes(node?.state)){
   detached=true;node=null;key='';until=0;checked=null;running=false;
   $('leftData').replaceChildren();$('rightData').replaceChildren();$('stats').replaceChildren();
   $('actions').hidden=true;paint();return
  }
  if(result.state==='new'&&key&&Date.now()+2000<until&&!newCommand){key='';node=null;throw Error('cookie')}
  if(result.state==='waiting'&&(!key||result.version!==keyVersion)){
   // A reload or another tab may have left this tab without a usable command.
   key='';copied=false;$('commandBox').open=false;$('command').textContent=''
  }
  node=result;receivedAt=Date.now();
  if(result.state==='new'||result.state==='waiting'){
   if(result.state==='waiting'){
    until=Date.now()+Math.max(0,result.expires-result.now)*1000;
    if(replace&&replace===result.version&&!key)await link(id,replace)
   }else if((!key&&!until)||newCommand){
    await link(id)
   }else if(until){
    key='';until=Math.min(until,Date.now());copied=false;$('commandBox').open=false
   }
  }else{if(key||copied)resetPorts();key='';until=0;copied=false;$('command').textContent='';$('commandBox').open=false;
   if(result.state==='live'&&(manual||checked!==null))checked=result.received}
 }catch(e){if(id!==serial)return;
  if(e.message==='409'&&replace)return refresh();
  error=e.message==='cookie'?'Allow cookies for this site and retry.':'Could not refresh My Node. Retry before using these readings.';if(node?.sample){node=currentReading();node.now=Math.max(node.now,node.received+151);receivedAt=Date.now()}else node=null}
 if(id!==serial)return;
 running=false;paint();later(id,error?15000:node?.state==='live'?30000:3500)
}
function switchPage(next){
 if(!demo&&mine===next&&serial&&!detached)return;
 demo=false;
 detached=false;$('removeCode').open=false;
 if($('removeDialog').open)$('removeDialog').close();
 $('removeNote').textContent='';
 resetPorts();mine=next;node=null;checked=null;error='';running=false;
 $('command').textContent='';$('commandBox').open=false;
 if(!mine){net=null;scan=null;previous=null;$('leftData').replaceChildren();$('rightData').replaceChildren();$('stats').replaceChildren()}
 paint();refresh()
}
$('monitor').onclick=()=>switchPage(true);
$('demoMonitor').onclick=()=>{
 switchPage(true);
 window.scrollTo(0,0);
 $('myTab').focus({preventScroll:true})
};
for(const id of ['rethPort','casimirPort'])$(id).oninput=()=>{
 copied=false;settingsCopied=false;settingsFallback=false;
 if(mine)paint()
};
$('ports').ontoggle=()=>{if(mine)orbit()};
$('apply').onclick=async()=>{
 const flags=portsChosen();
 if(!mine||!flags||!['paired','live'].includes(node?.state))return;
 try{
  await navigator.clipboard.writeText(agentCommand('configure'+flags));
  settingsCopied=true;settingsFallback=false
 }catch{settingsCopied=false;settingsFallback=true}
 paint()
};
$('netTab').onclick=()=>switchPage(false);$('myTab').onclick=()=>switchPage(true);
$('run').onclick=()=>refresh(true);$('retry').onclick=()=>refresh(true,true);
$('commandBox').ontoggle=()=>{if(mine)paint()};
$('copy').onclick=async()=>{
 try{
  if(running||!mine||!['new','waiting'].includes(node?.state))return;
  if(codePhase()!=='ready'){await refresh(false,true,node.state==='waiting'?node.version:null);return}
  const cmd=command();if(!cmd)return;
  await navigator.clipboard.writeText(cmd);copied=true;paint()
 }catch{$('commandBox').open=true;$('command').textContent=command();$('time').textContent='Select the command below.'}
};
$('copyAlerts').onclick=async()=>{
 if($('alerts').hidden)return;
 try{
  await navigator.clipboard.writeText(alertsCommand());
  $('copyAlerts').textContent='Copied'
 }catch{$('alertsCode').open=true}
};
$('copyRemove').onclick=()=>copyRemoval(false);
$('copyDry').onclick=()=>copyRemoval(true);
function openRemoval(mode){
 removeMode=mode;
 $('removeHeading').textContent=words[mode];
 $('removeNote').textContent='';$('removeCode').open=false;
 $('removeCode').querySelector('summary').dataset.i='showRemove';
 $('removeCode').querySelector('summary').textContent=words.showRemove;
 $('removeText').textContent=removalCommand();
 $('removeDialog').showModal()
}
$('nodeSettings').onclick=()=>openRemoval('settings');
$('helpLink').onclick=e=>{e.preventDefault();openRemoval('help')};
$('closeRemove').onclick=()=>$('removeDialog').close();
$('unlink').onclick=async()=>{
 if(!confirm('Delete this web link and its metrics? The agent stays installed on your server.'))return;
 clearTimeout(timer);serial++;
 try{await post('unlink');key='';until=0;node=null;checked=null;switchPage(false)}
 catch{error='Could not disconnect. Please retry.';paint()}
};
$('faqLink').onclick=e=>{
 e.preventDefault();
 $('faq').showModal()
};
$('closeFaq').onclick=()=>$('faq').close();
$('privacy').onclick=()=>{
 $('content').innerHTML='<h3>Network</h3><p>Network uses public QMS data. The demo shows an anonymized historical example. No pairing is needed.</p><h3>My Node</h3><p>The agent sends heights, sync status, slot distance, hash comparison, measurement time and up to eight incident summaries from the last seven days over HTTPS. Only type, start and recovery times leave the journal. The host sees the connection IP.</p><p>This browser can view the latest reading, progress times and incident summaries. Access expires after 24 hours without readings. Disconnect deletes the web data and revokes access. Your local history stays on the machine.</p><p>The agent does not collect keys or logs, open ports or accept remote commands.</p>';
 $('modal').showModal()
};
$('close').onclick=()=>$('modal').close();
window.addEventListener('resize',orbit);
window.addEventListener('pagehide',()=>{key='';until=0;node=null;checked=null;serial++;clearTimeout(timer);$('command').textContent='';$('dashboard').hidden=true;$('evidence').hidden=true;$('eventList').replaceChildren();$('plain').textContent=''});
window.addEventListener('pageshow',e=>{if(e.persisted){if(!mine&&!demo){net=null;scan=null}paint();refresh()}});
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearTimeout(timer);else refresh()});
setInterval(countdown,1000);paint();refresh();
