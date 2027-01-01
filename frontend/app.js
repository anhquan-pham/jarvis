const $ = (id) => document.getElementById(id);
const panel = $('chat-panel'), backdrop = $('chat-backdrop');
function setPanel(open){const toggle=$('chat-toggle');toggle.classList.toggle('open',open);toggle.setAttribute('aria-expanded',open);toggle.textContent=open?'HIDE CHAT ›':'‹ SHOW CHAT'}
function openChat(){setPanel(true);panel.classList.add('open');backdrop.classList.add('show');panel.setAttribute('aria-hidden','false');setTimeout(()=>$('chat-message').focus(),350)}
function closeChat(){setPanel(false);panel.classList.remove('open');backdrop.classList.remove('show');panel.setAttribute('aria-hidden','true')}
function stamp(){return new Date().toLocaleTimeString('en-GB',{hour12:false})}
function activity(text){const item=document.createElement('div');item.className='activity-item';const time=document.createElement('time');time.textContent=stamp();const label=document.createElement('span');label.textContent=text;item.append(time,label);$('activity').prepend(item);while($('activity').children.length>6)$('activity').lastElementChild.remove()}

// Markdown for replies. Built with DOM nodes only (never innerHTML), so reply text cannot inject HTML.
function inlineMd(parent,text){
  const pattern=/(`[^`]+`)|(\*\*[^*]+\*\*)|(\[[^\]]+\]\(https?:\/\/[^\s)]+\))|(\*[^*\s][^*]*\*)/g;let last=0,m;
  while((m=pattern.exec(text))){
    if(m.index>last)parent.append(text.slice(last,m.index));
    const t=m[0];let el;
    if(m[1]){el=document.createElement('code');el.textContent=t.slice(1,-1)}
    else if(m[2]){el=document.createElement('strong');inlineMd(el,t.slice(2,-2))}
    else if(m[3]){const i=t.indexOf('](');el=document.createElement('a');el.textContent=t.slice(1,i);el.href=t.slice(i+2,-1);el.target='_blank';el.rel='noopener noreferrer'}
    else{el=document.createElement('em');el.textContent=t.slice(1,-1)}
    parent.append(el);last=m.index+t.length;
  }
  if(last<text.length)parent.append(text.slice(last));
}
const isRow=l=>/^\s*\|.*\|\s*$/.test(l),isRule=l=>/^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(l);
const cells=l=>l.trim().replace(/^\||\|$/g,'').split('|').map(c=>c.trim());
function renderMarkdown(root,text){
  root.replaceChildren();root.classList.add('md');
  const lines=text.split('\n');let i=0;
  const add=(tag,fill)=>{const el=document.createElement(tag);fill(el);root.append(el);return el};
  while(i<lines.length){
    const line=lines[i];
    if(/^\s*```/.test(line)){const code=[];i++;while(i<lines.length&&!/^\s*```/.test(lines[i]))code.push(lines[i++]);i++;
      add('pre',pre=>{const c=document.createElement('code');c.textContent=code.join('\n');pre.append(c)});continue}
    if(isRow(line)&&i+1<lines.length&&isRule(lines[i+1])){
      const head=cells(line);i+=2;const rows=[];while(i<lines.length&&isRow(lines[i]))rows.push(cells(lines[i++]));
      const wrap=add('div',w=>{w.className='table-wrap';const t=document.createElement('table');
        const tr=document.createElement('tr');for(const h of head){const th=document.createElement('th');inlineMd(th,h);tr.append(th)}
        const thead=document.createElement('thead');thead.append(tr);t.append(thead);const body=document.createElement('tbody');
        for(const r of rows){const row=document.createElement('tr');for(let c=0;c<head.length;c++){const td=document.createElement('td');inlineMd(td,r[c]||'');row.append(td)}body.append(row)}
        t.append(body);w.append(t)});continue}
    const h=line.match(/^(#{1,4})\s+(.*)$/);
    if(h){add('h'+(h[1].length+2),el=>inlineMd(el,h[2]));i++;continue}
    if(/^\s*([-*•]|\d+[.)])\s+/.test(line)){
      const ordered=/^\s*\d/.test(line),items=[];
      while(i<lines.length&&/^\s*([-*•]|\d+[.)])\s+/.test(lines[i]))items.push(lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/,''));
      add(ordered?'ol':'ul',list=>{for(const it of items){const li=document.createElement('li');inlineMd(li,it);list.append(li)}});continue}
    if(/^\s*(-{3,}|\*{3,})\s*$/.test(line)){add('hr',()=>{});i++;continue}
    if(!line.trim()){i++;continue}
    const para=[];while(i<lines.length&&lines[i].trim()&&!/^\s*(```|#{1,4}\s|([-*•]|\d+[.)])\s)/.test(lines[i])&&!(isRow(lines[i])&&i+1<lines.length&&isRule(lines[i+1])))para.push(lines[i++]);
    add('p',el=>{para.forEach((l,n)=>{if(n)el.append(document.createElement('br'));inlineMd(el,l)})});
  }
}
// Reads aloud without symbols such as ** or |.
const spoken=t=>t.replace(/```[\s\S]*?```/g,' code block ').replace(/[*_`#|>]/g,'').replace(/\[([^\]]+)\]\([^)]+\)/g,'$1').replace(/^-{3,}$/gm,'');
function addMessage(text,who='user'){const wrap=document.createElement('div');wrap.className='message '+who;const label=document.createElement('small');label.textContent=who==='user'?'OPERATOR':'J.A.R.V.I.S';const p=document.createElement(who==='user'?'p':'div');p.textContent=text;wrap.append(label,p);$('messages').append(wrap);$('messages').scrollTop=$('messages').scrollHeight}
const fromLink=new URLSearchParams(location.hash.slice(1)).get('token');
if(fromLink){try{localStorage.setItem('jarvis-token',fromLink)}catch{}history.replaceState(null,'',location.pathname)}
function savedToken(){try{return localStorage.getItem('jarvis-token')||''}catch{return ''}}
const token=fromLink||savedToken();
let conversationId=null,busy=false,provider='local',chosenModel=null;
const providerNames={local:'LM Studio',groq:'Groq',gemini:'Gemini'};
function api(path,options={}){return fetch('/api/v1'+path,{...options,headers:{'Content-Type':'application/json','X-Jarvis-Token':token}})}
function showStatus(ok,model){$('api-status').textContent=ok?'READY':'OFFLINE';$('api-status').classList.toggle('good',ok);$('model').textContent=ok?model:'UNAVAILABLE';$('chat-model').textContent=ok?model:providerNames[provider].toUpperCase()+' UNAVAILABLE';
  const local=provider==='local';$('endpoint').textContent=local?'127.0.0.1:1234':providerNames[provider].toUpperCase()+' CLOUD';$('security').textContent=local?'LOCAL':'CLOUD';$('channel').textContent=local?'SECURE LOCAL CHANNEL':'CLOUD CHANNEL // '+providerNames[provider].toUpperCase()}
async function checkHealth(){try{const r=await api('/health?provider='+provider+(chosenModel?'&model='+encodeURIComponent(chosenModel):''));if(!r.ok)throw new Error();const h=await r.json();showStatus(h.llm,h.model)}catch{showStatus(false)}}
function approvalCard(request){
  const card=document.createElement('div');card.className='message assistant approval';card.id='approval-'+request.id;
  const label=document.createElement('small');label.textContent='WAITING FOR YOUR APPROVAL';
  const title=document.createElement('p');title.textContent=request.title;
  const detail=document.createElement('pre');detail.textContent=request.detail;
  const row=document.createElement('div');row.className='approval-actions';row.dataset.shown=Date.now();
  // "For this task" only appears for clicks and typing in a site or app, never for sending, buying or deleting.
  const choices=[['APPROVE (ENTER)','approve',true,'once'],...(request.task?[['APPROVE FOR THIS TASK','task',true,'task']]:[]),['REJECT','reject',false,'once']];
  for(const [name,action,approved,scope] of choices){
    const button=document.createElement('button');button.type='button';button.textContent=name;button.dataset.action=action;
    button.addEventListener('click',async()=>{row.querySelectorAll('button').forEach(b=>b.disabled=true);
      try{const r=await api('/approvals/'+request.id,{method:'POST',body:JSON.stringify({approved,scope})});if(!r.ok)activity('Approval expired')}
      catch{row.querySelectorAll('button').forEach(b=>b.disabled=false);activity('Could not send decision')}});
    row.append(button);
  }
  card.append(label,title,detail,row);$('messages').append(card);if(document.activeElement.tagName==='INPUT'&&!document.activeElement.value)document.activeElement.blur();$('messages').scrollTop=$('messages').scrollHeight;
}
function resolveCard(result){const card=$('approval-'+result.id);if(!card)return;card.querySelector('small').textContent='REQUEST '+result.decision.toUpperCase();card.querySelector('.approval-actions').remove();activity('Request '+result.decision)}
function finishState(state){document.body.classList.remove('thinking','speaking');$('core-state').textContent=state;$('speed').textContent='STANDBY'}
let running=null,controller=null;
// How much of the unspoken text is ready to be read out: whole sentences, never half a code block.
function sentenceEnd(text,final){
  if(final)return text.length;
  if(text.split('```').length%2===0)return 0;
  let end=0;for(const found of text.matchAll(/[.!?:](?=\s)|\n/g))end=found.index+1;
  return end>=25?end:0;
}
// Reads a reply aloud sentence by sentence while the rest is still arriving.
function speaker(session){
  let used=0,total=0,failed=null,chain=Promise.resolve();
  const alive=()=>voice===session&&!session.interrupted;
  async function play(request){
    const response=await request;if(!alive())return;
    if(!response.ok)throw new Error((await response.json()).error||'Speech failed');
    const blob=await response.blob();if(!blob.size||!alive())return;
    const url=URL.createObjectURL(blob);
    voiceState('SPEAKING','RESPONDING','speaking');
    await new Promise(done=>{session.skip=done;showStop();session.player.src=url;session.player.onended=session.player.onerror=done;session.player.play().catch(done)});
    session.skip=null;showStop();URL.revokeObjectURL(url);
  }
  return{
    feed(reply,final){
      const end=sentenceEnd(reply.slice(used),final);if(!end)return;
      let text=spoken(reply.slice(used,used+end)).trim();used+=end;
      if(!alive()||total>=1500||!/[\p{L}\p{N}]/u.test(text))return;
      text=text.slice(0,1500-total);total+=text.length;
      const request=api('/voice/speak',{method:'POST',body:JSON.stringify({text})});
      request.catch(()=>{});  // reported when its turn to play comes
      chain=chain.then(()=>play(request)).catch(error=>{failed=failed||error});
    },
    async done(){await chain;if(failed)throw failed}
  };
}
function showStop(){const on=busy||!!(voice&&voice.skip);document.querySelectorAll('.stop-btn').forEach(b=>b.hidden=!on)}
function interrupt(){
  if(controller)controller.abort();
  if(voice){voice.interrupted=true;if(voice.skip){voice.player.pause();voice.skip()}}
}
async function send(text){
  if(!text.trim())return;
  while(busy){interrupt();await running}
  running=reply_to(text);return running;
}
// Camera and hand gestures. The backend owns the camera; the page only shows its preview frames.
let cameraOn=false,viewShown=true,frameLoop=0;
function cameraUi(){
  $('cam-toggle').textContent=cameraOn?'CAMERA ON':'CAMERA OFF';$('cam-toggle').setAttribute('aria-pressed',cameraOn);
  $('cam-view').hidden=!cameraOn;$('cam-view').textContent=viewShown?'HIDE VIEW':'SHOW VIEW';$('cam-view').setAttribute('aria-pressed',!viewShown);
  $('cam-card').hidden=!(cameraOn&&viewShown);
  if(cameraOn&&viewShown&&!frameLoop)pullFrames();
}
async function pullFrames(){
  const id=frameLoop=Date.now();let seq=-1;
  while(frameLoop===id&&cameraOn&&viewShown){
    try{
      // The server answers as soon as a newer picture exists, so there is no polling delay.
      const r=await api('/camera/frame?after='+seq);
      if(frameLoop!==id)break;
      if(r.status===200){
        seq=+r.headers.get('X-Frame');const url=URL.createObjectURL(await r.blob()),old=$('cam-img').src;
        $('cam-img').src=url;if(old.startsWith('blob:'))setTimeout(()=>URL.revokeObjectURL(old),500);
      }else if(r.status===204){
        const s=await (await api('/camera')).json();if(!s.on){cameraOn=false;if(s.error)activity(s.error);cameraUi();break}
        await new Promise(done=>setTimeout(done,200));
      }else break;
    }catch{break}
  }
  if(frameLoop===id)frameLoop=0;
}
// Drag the top-right corner to resize; the size is remembered.
(function(){
  const card=$('cam-card'),grip=$('cam-grip');
  const clamp=w=>Math.min(Math.max(w,200),Math.min(900,innerWidth-70));
  try{const saved=+localStorage.getItem('camWidth');if(saved)card.style.width=clamp(saved)+'px'}catch{}
  grip.addEventListener('pointerdown',e=>{
    e.preventDefault();grip.setPointerCapture(e.pointerId);card.classList.add('resizing');
    const x0=e.clientX,y0=e.clientY,w0=card.getBoundingClientRect().width;
    const move=m=>{card.style.width=clamp(w0+((m.clientX-x0)+(y0-m.clientY)*4/3)/2)+'px'};
    const up=()=>{grip.removeEventListener('pointermove',move);grip.removeEventListener('pointerup',up);grip.removeEventListener('pointercancel',up);card.classList.remove('resizing');
      try{localStorage.setItem('camWidth',Math.round(card.getBoundingClientRect().width))}catch{}};
    grip.addEventListener('pointermove',move);grip.addEventListener('pointerup',up);grip.addEventListener('pointercancel',up);
  });
})();
async function setCamera(on){
  if(on===cameraOn)return on?'The camera is already on.':'The camera is already off.';
  $('cam-toggle').disabled=true;if(on)$('cam-toggle').textContent='STARTING...';
  try{
    const r=await api('/camera',{method:'POST',body:JSON.stringify({on})});const data=await r.json();
    if(!r.ok){activity(data.error||'Camera failed');cameraOn=false;return data.error||'The camera could not start.'}
    cameraOn=data.on;if(on)viewShown=true;
    activity(cameraOn?'Camera on, gestures active':'Camera off');
    return cameraOn?'Camera on. Gesture control is active.':'Camera off.';
  }catch{cameraOn=false;return 'Backend is not reachable.'}
  finally{$('cam-toggle').disabled=false;cameraUi()}
}
function showView(show){if(!cameraOn)return 'The camera is off.';viewShown=show;cameraUi();return show?'Showing the camera view.':'Camera view hidden. Gestures still work.'}
// "turn on the camera", "close camera", "show the camera view", "hide the camera"
function cameraCommand(text){
  const said=text.toLowerCase().replace(/[^a-z ]/g,' ').replace(/\s+/g,' ').trim();
  const m=said.match(/^(?:please |hey |jarvis |can you |could you )*(turn on|turn off|switch on|switch off|open|close|start|stop|enable|disable|activate|deactivate|show|display|hide)(?: the| my| your)? (camera|webcam)(?: view| feed| window)?(?: please)?$/);
  if(!m)return null;
  const verb=m[1];
  if(/^(show|display)$/.test(verb))return ()=>showView(true);
  if(verb==='hide')return ()=>showView(false);
  return ()=>setCamera(/^(turn on|switch on|open|start|enable|activate)$/.test(verb));
}
$('cam-toggle').addEventListener('click',()=>setCamera(!cameraOn));
$('cam-view').addEventListener('click',()=>showView(!viewShown));
api('/camera').then(r=>r.json()).then(s=>{cameraOn=!!s.on;cameraUi()}).catch(()=>{});
// Switches provider and, for Gemini, the model. Returns the message to show.
function useModel(name,model=null){
  provider=name;chosenModel=model;checkHealth();
  return name==='local'?'Now using the local model.':'Now using '+providerNames[name]+(model?' ('+model+')':'')+'. Your messages are sent to their servers. Say or type "switch to local" to go back.';
}
// "/models": pick a provider, then one of its models.
function modelsCommand(text){
  const said=text.toLowerCase().replace(/[^a-z/ ]/g,' ').replace(/\s+/g,' ').trim();
  return /^\/models?$/.test(said)||/^(?:please |hey |jarvis )*(?:show|list|switch|change)(?: the| my)? models(?: please)?$/.test(said);
}
async function modelMenu(){
  let lists;
  try{const r=await api('/models');if(!r.ok)throw new Error();lists=await r.json()}catch{return 'Backend is not reachable.'}
  openChat();
  const card=document.createElement('div');card.className='message assistant approval';
  const title=document.createElement('p');
  const row=document.createElement('div');row.className='model-choices';
  function show(heading,choices){
    title.textContent=heading;row.textContent='';
    for(const [label,pick] of choices){const b=document.createElement('button');b.type='button';b.textContent=label;b.addEventListener('click',pick);row.append(b)}
    $('messages').scrollTop=$('messages').scrollHeight;
  }
  function choose(name,model){card.remove();addMessage(useModel(name,model),'assistant')}
  const providers=()=>show('Choose a provider',[['GROQ',()=>models('groq')],['GEMINI',()=>models('gemini')],['LOCAL',()=>choose('local')]]);
  const models=name=>show(providerNames[name]+' models',[...lists[name].map(m=>[m,()=>choose(name,name==='gemini'?m:null)]),['BACK',providers]]);
  card.append(title,row);$('messages').append(card);providers();
  return 'Choose a model on screen.';
}
// Typed (/groq) or spoken ("switch to Grok model"). Speech often writes Groq as Grok, Grock or Croc.
function modelCommand(text){
  const said=text.toLowerCase().replace(/[^a-z0-9/ ]/g,' ').replace(/\s+/g,' ').trim();
  const slash=said.match(/^\/(local|groq|gemini)$/);if(slash)return slash[1];
  const m=said.match(/^(?:please |hey |jarvis )*(?:switch|change|go|use|swap)(?: back)?(?: over)?(?: to| the)?(?: to)?(?: the)? (local|qwen|lm studio|groq|grok|grock|croc|gemini|germany|jiminy|google)(?: ai)?(?: model)?(?: please)?$/);
  if(!m)return null;
  return /^(local|qwen|lm studio)$/.test(m[1])?'local':/^(gemini|germany|jiminy|google)$/.test(m[1])?'gemini':'groq';
}
// "open the widget", "show my widget"
function widgetCommand(text){
  const said=text.toLowerCase().replace(/[^a-z ]/g,' ').replace(/\s+/g,' ').trim();
  return /^(?:please |hey |jarvis |can you |could you )*(open|show|start|launch)(?: the| my| your)? widget(?: please)?$/.test(said);
}
// "open the web interface": this page is it, so nothing needs opening.
function webCommand(text){
  const said=text.toLowerCase().replace(/[^a-z ]/g,' ').replace(/\s+/g,' ').trim();
  return /^(?:please |hey |jarvis |can you |could you )*(?:open|show|launch|start)(?: up)?(?: the| my| your| its)?(?: own)?(?: jarvis)? (?:web(?: ?(?:interface|page|app|ui))?|interface|dashboard)(?: please)?$/.test(said);
}
// Said on its own, "stop" or "stop listening" turns voice mode off.
function stopCommand(text){
  const said=text.toLowerCase().replace(/[^a-z ]/g,' ').replace(/\s+/g,' ').trim();
  return /^(?:(?:hey )?jarvis )?stop(?: listening| talking| voice| voice mode)?(?: jarvis| please)?$/.test(said);
}
async function reply_to(text){
  if(!voice)openChat();
  if(widgetCommand(text)){addMessage(text,'user');const note=await openWidget();addMessage(note,'assistant');return note}
  if(webCommand(text)){const note='You are already on the web interface.';addMessage(text,'user');addMessage(note,'assistant');return note}
  const cam=cameraCommand(text);
  if(cam){addMessage(text,'user');const note=await cam();addMessage(note,'assistant');return note}
  if(modelsCommand(text)){addMessage(text,'user');return modelMenu()}
  const command=modelCommand(text);
  if(command){addMessage(text,'user');const note=useModel(command);addMessage(note,'assistant');return note}
  busy=true;controller=new AbortController();showStop();addMessage(text,'user');activity('Operator command received');
  $('core-state').textContent='PROCESSING';$('speed').textContent='ACTIVE';document.body.classList.add('thinking');
  addMessage('...','assistant');const output=$('messages').lastElementChild.querySelector('p,div');
  let reply='',done=false,speed=null;
  try{
    const response=await api('/chat',{method:'POST',signal:controller.signal,body:JSON.stringify({message:text,conversation_id:conversationId,provider,model:chosenModel})});
    if(response.status===401)throw new Error('Access denied. Open the private link shown when JARVIS starts.');
    if(!response.ok)throw new Error(response.status===422?'That message is too long (8000 characters maximum).':'Request failed ('+response.status+').');
    const reader=response.body.getReader(),decoder=new TextDecoder();let buffer='';
    for(;;){
      const chunk=await reader.read();if(chunk.done)break;
      buffer+=decoder.decode(chunk.value,{stream:true});
      const blocks=buffer.split('\n\n');buffer=blocks.pop();
      for(const block of blocks){
        const [eventLine,dataLine]=block.split('\n');const type=eventLine.slice(7),data=JSON.parse(dataLine.slice(6));
        if(type==='message.started')conversationId=data.conversation_id;
        if(type==='message.delta'){reply+=data.text;renderMarkdown(output,reply);voice?.speech?.feed(reply);$('messages').append(output.parentElement);document.body.classList.remove('thinking');document.body.classList.add('speaking');$('core-state').textContent='RESPONDING';$('messages').scrollTop=$('messages').scrollHeight}
        if(type==='message.completed'){done=true;speed=data.speed}
        if(type==='approval.required'){openChat();approvalCard(data);$('core-state').textContent='AWAITING APPROVAL';voice?.speech?.feed(reply,true);if(voice)voiceApproval(voice,data.id)}
        if(type==='approval.resolved')resolveCard(data);
        if(type==='action.auto')activity('Allowed: '+data.title);
        if(type==='tool.started'){processRow('AGENT LINK',true);activity('Running '+data.tool.replace('_',' '));$('core-state').textContent='EXECUTING';document.body.classList.remove('speaking');document.body.classList.add('thinking')}
        if(type==='tool.completed')processRow('AGENT LINK',false),activity(data.tool.replace('_',' ')+(data.ok?' done':' failed'));
        if(type==='system.error')throw new Error(data.message);
      }
    }
    if(!done)throw new Error('The connection closed before the reply finished.');
    finishState('AWAITING COMMAND');if(speed)$('speed').textContent='~'+speed+' TOK/S';activity('Reply complete');return reply;
  }catch(error){
    if(error.name==='AbortError'){output.textContent=(reply?reply+'\n\n':'')+'[stopped]';output.style.whiteSpace='pre-wrap';finishState('AWAITING COMMAND');activity('Reply stopped');return}
    const message=error instanceof TypeError?'Backend is not reachable.':error.message;
    output.textContent=(reply?reply+'\n\n':'')+'Error: '+message;output.style.whiteSpace='pre-wrap';
    finishState('LINK ERROR');activity('Request failed');
  }finally{processRow('AGENT LINK',false);busy=false;controller=null;showStop();checkHealth();document.querySelectorAll('.approval-actions').forEach(row=>row.remove())}
}
$('command-form').addEventListener('submit',e=>{e.preventDefault();const value=$('command').value;$('command').value='';send(value)});
$('chat-form').addEventListener('submit',e=>{e.preventDefault();const value=$('chat-message').value;$('chat-message').value='';send(value)});
$('close-chat').addEventListener('click',closeChat);backdrop.addEventListener('click',closeChat);
document.addEventListener('keydown',e=>{
  if(e.key==='Enter'&&!e.repeat&&!e.isComposing&&panel.classList.contains('open')){
    const card=document.querySelector('.approval-actions');
    const typing=e.target.tagName==='INPUT'&&e.target.value.trim(),onButton=e.target.tagName==='BUTTON';
    if(card&&!typing&&!onButton){e.preventDefault();
      if(Date.now()-Number(card.dataset.shown)>800)card.firstElementChild.click();return}
  }
if(e.key==='Escape'){if(busy||(voice&&voice.skip))interrupt();else closeChat()}if((e.ctrlKey||e.metaKey)&&e.key==='k'){e.preventDefault();panel.classList.contains('open')?closeChat():openChat()}});
// Voice mode: listen, transcribe, reply, speak, then listen again.
let voice=null;
function voiceButtons(on){processRow('VOICE ENGINE',on);const button=$('chat-voice-btn');button.classList.toggle('on',on);button.setAttribute('aria-pressed',on);$('chat-message').placeholder=on?'Voice mode on...':'Transmit a message...'}
function voiceState(label,core,cls){if(voice)$('chat-message').placeholder=label.charAt(0)+label.slice(1).toLowerCase()+'...';$('voice-label').textContent=label;$('core-state').textContent=core;document.body.classList.remove('listening','thinking','speaking');if(cls)document.body.classList.add(cls)}
function stopVoice(message){
  const session=voice;if(!session)return;voice=null;showLive('');if(session.skip)session.skip();
  clearInterval(session.timer);clearInterval(session.watch);if(session.recorder&&session.recorder.state!=='inactive'){session.recorder.onstop=null;session.recorder.stop()}
  if(session.player)session.player.pause();session.stream.getTracks().forEach(t=>t.stop());session.context.close();
  voiceState('VOICE STANDBY','AWAITING COMMAND');voiceButtons(false);$('voice-btn').innerHTML='<span>◉</span> ACTIVATE VOICE';
  document.querySelector('.voice-state small').textContent='MICROPHONE OFF';activity(message||'Voice mode off');
}
async function startVoice(){
  let stream;
  try{stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}})}
  catch{activity('Microphone blocked or missing');$('voice-label').textContent='NO MICROPHONE';return}
  const context=new AudioContext(),analyser=context.createAnalyser();context.createMediaStreamSource(stream).connect(analyser);
  voice={stream,context,analyser,player:new Audio()};
  followVoice(voice);
  $('voice-btn').innerHTML='<span>◉</span> STOP VOICE';document.querySelector('.voice-state small').textContent='MICROPHONE ON';
  activity('Voice mode on');voiceButtons(true);openChat();listen(voice);
}
// While JARVIS talks, the core and logo blink with the loudness of its voice.
function followVoice(session){
  const out=session.context.createAnalyser();out.fftSize=512;
  session.context.createMediaElementSource(session.player).connect(out);out.connect(session.context.destination);
  const samples=new Float32Array(out.fftSize);
  function frame(){
    const talking=voice===session&&!session.player.paused&&!session.player.ended;
    document.body.classList.toggle('voiced',talking);
    if(talking){
      out.getFloatTimeDomainData(samples);
      const level=Math.sqrt(samples.reduce((sum,x)=>sum+x*x,0)/samples.length);
      document.body.style.setProperty('--voice',Math.min(1,level*5).toFixed(2));
    }
    if(voice===session)requestAnimationFrame(frame);
  }
  session.context.resume();frame();
}
// Talking over a reply stops it. Raise BARGE_LEVEL if JARVIS interrupts itself.
const BARGE_LEVEL=0.025,BARGE_TICKS=3,BARGE_WINDOW=8;
function micLevel(session){
  const samples=new Float32Array(session.analyser.fftSize);session.analyser.getFloatTimeDomainData(samples);
  return Math.sqrt(samples.reduce((sum,x)=>sum+x*x,0)/samples.length);
}
// Speech is what stands out from the quietest moment heard so far, so quiet voices and short words still count.
function speechLimit(state,level){state.floor=Math.min(state.floor??1,level);return Math.min(0.02,Math.max(0.005,state.floor*2.5))}
function watchForSpeech(session){
  clearInterval(session.watch);let recent=[],peak=0;
  session.watch=setInterval(()=>{
    // Never cancel while an approval card is waiting for a click.
    if(document.querySelector('.approval-actions')){recent=[];return}
    const level=micLevel(session);peak=Math.max(peak*0.95,level);
    // Shown so the sensitivity can be tuned: talk during a reply and compare with BARGE_LEVEL.
    document.querySelector('.voice-state small').textContent='MIC '+peak.toFixed(3)+' / STOP AT '+BARGE_LEVEL;
    recent=[...recent,level>BARGE_LEVEL].slice(-BARGE_WINDOW);
    if(recent.filter(Boolean).length>=BARGE_TICKS){clearInterval(session.watch);session.bargedIn=true;activity('Interrupted by voice');interrupt()}
  },100);
}
// After an interruption, wait until you stop talking so those words are not sent as a command.
function listenWhenQuiet(session){
  if(voice!==session)return;
  voiceState('LISTENING','LISTENING','listening');let quiet=0;
  session.timer=setInterval(()=>{quiet=micLevel(session)>0.02?0:quiet+1;if(quiet>=7){clearInterval(session.timer);listen(session)}},100);
}
// The words heard so far, shown in the chat while you are still speaking.
function showLive(text){
  let live=$('live-speech');
  if(!text)return live&&live.remove();
  if(!live){addMessage(text,'user');live=$('messages').lastElementChild;live.id='live-speech'}
  live.querySelector('p,div').textContent=text+' …';$('messages').scrollTop=$('messages').scrollHeight;
}
async function transcribeAudio(audio){
  const response=await api('/voice/transcribe',{method:'POST',body:audio}),data=await response.json();
  if(!response.ok)throw new Error(data.error||'Transcription failed');
  return data.text;
}
function listen(session){
  if(voice!==session)return;
  voiceState('LISTENING','LISTENING','listening');
  const recorder=new MediaRecorder(session.stream),chunks=[],samples=new Float32Array(session.analyser.fftSize);
  session.recorder=recorder;
  let started=Date.now(),lastSound=0,loud=0;const noise={};
  // One transcription at a time runs while you speak. "covered" is how far into the speech it reaches.
  let chunkAt=0,covered=0,partial=null,busyPartial=false;
  recorder.ondataavailable=e=>{chunks.push(e.data);chunkAt=Date.now()};
  const audio=()=>new Blob(chunks,{type:recorder.mimeType});
  function preview(){
    if(busyPartial||!lastSound||!chunks.length||covered>=lastSound+300)return;
    busyPartial=true;covered=chunkAt;
    partial=transcribeAudio(audio()).then(text=>{if(voice===session&&session.recorder===recorder&&recorder.state==='recording')showLive(text);return text})
      .catch(()=>null).finally(()=>busyPartial=false);
  }
  recorder.onstop=()=>{
    clearInterval(session.timer);
    if(!lastSound){
      showLive('');
      // Voice started by "Hey Jarvis" switches itself off after two quiet turns.
      if(session.wake&&++session.quietTurns>=2)return stopVoice('Voice off. Say "Hey Jarvis" to wake me.');
      return listen(session);
    }
    session.quietTurns=0;
    // If the last preview already heard everything, use it instead of transcribing again.
    handleSpeech(session,audio(),covered>=lastSound+300?partial:null);
  };
  recorder.start(250);
  session.timer=setInterval(()=>{
    session.analyser.getFloatTimeDomainData(samples);
    const level=Math.sqrt(samples.reduce((sum,x)=>sum+x*x,0)/samples.length),now=Date.now();
    const limit=speechLimit(noise,level);
    loud=level>limit?loud+1:0;
    if(loud>=2||(lastSound&&level>limit))lastSound=now;
    preview();
    // Stop after a pause, after 30 seconds, or restart if nothing was said.
    if((lastSound&&now-lastSound>800)||now-started>(lastSound?30000:8000))recorder.stop();
  },50);
}
function resume(session){session.handling=false;clearInterval(session.watch);if(session.bargedIn){session.bargedIn=false;listenWhenQuiet(session)}else listen(session)}
// Voice approval. Only the whole phrase counts, so "I would not approve that" does nothing.
const APPROVE_WORDS=['approve','approved','i approve','approve it','yes','yes please','yeah','yep'],REJECT_WORDS=['reject','rejected','cancel','no','no thanks','nope'];
const TASK_WORDS=['approve task','approve the task','approve for this task','approve all','yes for this task','allow this task'];
function recordUntil(session,stillWanted){
  return new Promise(resolve=>{
    const recorder=new MediaRecorder(session.stream),chunks=[];session.recorder=recorder;
    const started=Date.now();let lastSound=0,loud=0;const noise={};
    recorder.ondataavailable=e=>chunks.push(e.data);
    recorder.onstop=()=>{clearInterval(session.timer);resolve(lastSound?new Blob(chunks,{type:recorder.mimeType}):null)};
    recorder.start();
    session.timer=setInterval(()=>{
      const level=micLevel(session),now=Date.now();
      // Speech is what stands out from the quietest moment so far.
      const limit=speechLimit(noise,level);
      if(level>limit){loud++;if(loud>=2||lastSound)lastSound=now}else loud=0
      if(!stillWanted()){lastSound=0;recorder.stop()}
      else if((lastSound&&now-lastSound>900)||now-started>(lastSound?10000:8000))recorder.stop();
    },50);
  });
}
function discardRecording(session){
  showLive('');
  clearInterval(session.timer);
  if(session.recorder&&session.recorder.state!=='inactive'){session.recorder.onstop=null;session.recorder.stop()}
}
async function voiceApproval(session,id){
  const card=$('approval-'+id),waiting=()=>voice===session&&!!card.querySelector('.approval-actions');
  discardRecording(session);
  try{
    await session.speech?.done().catch(()=>{});  // finish what was being said first
    voiceState('WAITING FOR APPROVAL','AWAITING APPROVAL','thinking');
    const response=await api('/voice/speak',{method:'POST',body:JSON.stringify({text:'Waiting for your approval.'})});
    if(response.ok&&waiting()){
      const url=URL.createObjectURL(await response.blob());
      await new Promise(done=>{
        const check=setInterval(()=>{if(!waiting()){session.player.pause();finish()}},100);
        function finish(){clearInterval(check);done()}
        session.player.src=url;session.player.onended=session.player.onerror=finish;session.player.play().catch(finish);
      });
      URL.revokeObjectURL(url);
    }
    while(waiting()){
      voiceState('SAY YES OR NO','AWAITING APPROVAL','listening');
      const audio=await recordUntil(session,waiting);
      if(!audio||!waiting())continue;
      const answer=await api('/voice/transcribe',{method:'POST',body:audio});if(!answer.ok)break;
      const said=((await answer.json()).text||'').toLowerCase().replace(/[^a-z ]/g,'').trim();
      if(!waiting()||!panel.classList.contains('open'))continue;
      if(said)activity('Heard: '+said.slice(0,40));
      const press=action=>card.querySelector('.approval-actions [data-action="'+action+'"]');
      if(stopCommand(said))return stopVoice('Voice off');
      if(TASK_WORDS.includes(said)&&press('task')){activity('Approved for this task by voice');press('task').click();break}
      if(APPROVE_WORDS.includes(said)){activity('Approved by voice');press('approve').click();break}
      if(REJECT_WORDS.includes(said)){activity('Rejected by voice');press('reject').click();break}
    }
  }catch{activity('Voice approval unavailable, please click')}
  // A typed request has no voice turn waiting, so go back to normal listening.
  const resolved=setInterval(()=>{if(voice!==session)return clearInterval(resolved);if(!waiting()){clearInterval(resolved);if(!session.handling)listen(session)}},100);
}
async function handleSpeech(session,audio,heard){
  session.handling=true;session.speech=null;
  try{
    voiceState('TRANSCRIBING','TRANSCRIBING','thinking');
    const text=(await heard)??await transcribeAudio(audio);
    showLive('');
    if(voice!==session)return;
    if(stopCommand(text))return stopVoice('Voice off');
    if(text){
      voiceState('THINKING','PROCESSING','thinking');session.interrupted=false;session.bargedIn=false;watchForSpeech(session);
      session.speech=speaker(session);
      const reply=await send(text);
      if(voice!==session)return;
      if(reply&&!session.interrupted)session.speech.feed(reply,true);
      await session.speech.done();
      session.speech=null;
      if(voice!==session)return;
    }
    resume(session);
  }catch(error){clearInterval(session.watch);if(voice===session){stopVoice('Voice error');openChat();addMessage('Voice error: '+error.message,'assistant')}}
}
let voiceStarting=false;
async function toggleVoice(){
  if(voice)return stopVoice();
  if(voiceStarting)return;voiceStarting=true;
  try{await startVoice()}finally{voiceStarting=false}
}
// "Hey Jarvis": the backend hears it, and one open page starts voice mode.
let wakeOn=false,wakeLoop=0;
function wakeUi(){const b=$('wake-toggle');b.textContent=wakeOn?'WAKE ON':'WAKE OFF';b.setAttribute('aria-pressed',wakeOn);if(wakeOn&&!wakeLoop)waitForWake()}
async function waitForWake(){
  const id=wakeLoop=Date.now();
  while(wakeLoop===id&&wakeOn){
    try{
      const r=await api('/wake/wait');if(!r.ok)throw new Error();
      const s=await r.json();
      if(wakeLoop!==id)break;
      if(!s.on){
        // Right after a restart the listener may still be loading, so only an error switches it off.
        if(s.error){wakeOn=false;activity(s.error);wakeUi();break}
        await new Promise(done=>setTimeout(done,1000));
      }else if(s.woke){
        if(!voice)await new Promise(done=>setTimeout(done,900));
        if((await (await api('/wake/claim',{method:'POST'})).json()).ok)await wakeUp();
        else await new Promise(done=>setTimeout(done,500));
      }
    }catch{await new Promise(done=>setTimeout(done,3000))}
  }
  if(wakeLoop===id)wakeLoop=0;
}
async function wakeUp(){
  if(voice)return;
  activity('Heard "Hey Jarvis"');
  await toggleVoice();
  const session=voice;if(!session)return;
  session.wake=true;session.quietTurns=0;
  // A page that was just opened may not be allowed to use sound until it is clicked.
  await Promise.race([session.context.resume(),new Promise(done=>setTimeout(done,500))]);
  if(voice===session&&session.context.state!=='running'){
    addMessage('Click this page once so I can hear you.','assistant');
    addEventListener('pointerdown',()=>{if(voice===session)session.context.resume()},{once:true});
  }
}
$('wake-toggle').addEventListener('click',async()=>{
  const button=$('wake-toggle'),on=!wakeOn;button.disabled=true;if(on)button.textContent='STARTING...';
  try{
    const r=await api('/wake',{method:'POST',body:JSON.stringify({on})}),data=await r.json();
    if(r.ok){wakeOn=data.on;activity(wakeOn?'Wake word on. Say "Hey Jarvis".':'Wake word off')}
    else{wakeOn=false;activity(data.error||'Wake word failed');openChat();addMessage(data.error||'Wake word failed','assistant')}
  }catch{activity('Backend is not reachable.')}
  button.disabled=false;wakeUi();
});
api('/wake').then(r=>r.json()).then(s=>{wakeOn=!!s.on;wakeUi()}).catch(()=>{});
$('chat-toggle').addEventListener('click',()=>panel.classList.contains('open')?closeChat():openChat());
document.querySelectorAll('.stop-btn').forEach(b=>b.addEventListener('click',interrupt));
$('voice-btn').addEventListener('click',toggleVoice);$('chat-voice-btn').addEventListener('click',toggleVoice);
// The user's instructions for how JARVIS answers.
const instructionsBox=$('instructions');
async function openInstructions(){
  $('instructions-note').textContent='';$('instructions-save').disabled=true;instructionsBox.showModal();
  try{const r=await api('/instructions');if(!r.ok)throw new Error();const saved=await r.json();
    $('instructions-text').value=saved.text;$('instructions-cloud').checked=saved.cloud;$('instructions-save').disabled=false}
  // Save stays off, so a failed load can never overwrite what is saved.
  catch{$('instructions-note').textContent='Could not load. Is JARVIS running?'}
}
$('instructions-btn').addEventListener('click',openInstructions);
$('instructions-close').addEventListener('click',()=>instructionsBox.close());
// Enter and Escape in this box must not approve actions or stop replies.
instructionsBox.addEventListener('keydown',e=>e.stopPropagation());
$('instructions-form').addEventListener('submit',async e=>{
  e.preventDefault();
  try{const r=await api('/instructions',{method:'POST',body:JSON.stringify({text:$('instructions-text').value,cloud:$('instructions-cloud').checked})});
    if(!r.ok)throw new Error();$('instructions-note').textContent='Saved'}
  catch{$('instructions-note').textContent='Could not save.'}
});
// Saved actions, newest first.
const historyBox=$('history');
async function openHistory(){
  const list=$('history-list');list.replaceChildren();$('history-note').textContent='Loading';historyBox.showModal();
  try{const r=await api('/activity');if(!r.ok)throw new Error();const {items}=await r.json();
    for(const item of items){const row=document.createElement('div');row.className='history-item';
      const cell=(tag,text,name)=>{const el=document.createElement(tag);el.textContent=text;if(name)el.className=name;row.append(el)};
      // Saved times are UTC.
      cell('time',new Date(item.time.replace(' ','T')+'Z').toLocaleString('en-CA',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}));
      cell('span',item.target?item.action+': '+item.target:item.action);
      cell('b',item.status.toUpperCase(),item.status==='done'?'good':'bad');list.append(row)}
    $('history-note').textContent=items.length?'':'Nothing yet.'}
  catch{$('history-note').textContent='Could not load. Is JARVIS running?'}
}
$('history-btn').addEventListener('click',openHistory);
$('history-close').addEventListener('click',()=>historyBox.close());
historyBox.addEventListener('keydown',e=>e.stopPropagation());
function tick(){$('clock').textContent=stamp()}tick();setInterval(tick,1000);
checkHealth();setInterval(()=>{if(!busy)checkHealth()},15000);
window.addEventListener('hashchange',()=>{if(location.hash.includes('token='))location.reload()});
// The rings turn slowly while listening and fast while working, without jumping.
new MutationObserver(()=>{
  const list=document.body.classList,rate=list.contains('thinking')?16:list.contains('listening')?4:1;
  document.getAnimations().filter(a=>/^rotate/.test(a.animationName)).forEach(a=>a.updatePlaybackRate(rate));
}).observe(document.body,{attributeFilter:['class']});
// Puts the floating widget on the desktop. This page stays open.
async function openWidget(){
  const button=$('widget-btn');button.disabled=true;
  if(voice)stopVoice('Voice moved to the widget'); // two open microphones would answer twice
  try{
    const r=await api('/widget',{method:'POST'}),data=await r.json();const note=r.ok?data.message:data.error;
    activity(note);return note;
  }catch{activity('Backend is not reachable.');return 'Backend is not reachable.'}
  finally{button.disabled=false}
}
$('widget-btn').addEventListener('click',async()=>{
  const note=await openWidget();
  if(!/^(Widget opened|The widget is already)/.test(note)){openChat();addMessage(note,'assistant')}
});
// Real readings from the PC. Unknown values show as "--".
function processRow(name,active){const row=[...document.querySelectorAll('.process')].find(r=>r.textContent.includes(name));if(!row)return;row.classList.toggle('muted',!active);row.querySelector('b').textContent=active?'ACTIVE':'STANDBY'}
function meter(id,value){const strong=$(id);strong.firstChild.textContent=value??'--';strong.closest('.metric').querySelector('.meter i').style.width=(value??0)+'%'}
async function telemetry(){
  if(!document.hidden){try{const r=await api('/system/telemetry');if(!r.ok)throw new Error();const t=await r.json();meter('cpu',t.cpu);meter('gpu',t.gpu);meter('ram',t.ram)}catch{['cpu','gpu','ram'].forEach(id=>meter(id,null))}}
  setTimeout(telemetry,3000);
}
telemetry();
