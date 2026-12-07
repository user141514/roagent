"use strict";
// Real Electron + direct HTTP API + native tools/Sub; local protocol simulator, no real LLM.
// No model credentials, no paid inference, no user database or external agent CLI.
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {spawn}=require('node:child_process');
const {findUnusedPort,httpJson,stopOwnedRuntime}=require('../frontend/desktop/runtime-service.cjs');
const {startFrontendServer}=require('../frontend/desktop/frontend-server.cjs');
const root=path.resolve(__dirname,'..');
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const check=(v,m)=>{if(!v)throw Error(m);};

async function electronMain(){
  const {app,BrowserWindow}=require('electron');
  const dir=process.env.ROAGENT_NATIVE_FIXTURE_DIR;
  check(dir&&path.basename(dir).startsWith('roagent-api-acceptance-'),'Disposable directory required');
  app.setPath('userData',path.join(dir,'profile'));
  await app.whenReady();
  const port=await findUnusedPort();
  const backend=spawn(path.join(root,'.venv','Scripts','python.exe'),[
    path.join(root,'scripts','qa_api_fixture_server.py'),'--port',String(port),'--db',path.join(dir,'runtime.sqlite3')
  ],{cwd:root,windowsHide:true,stdio:['pipe','pipe','pipe'],env:{...process.env,PYTHONUNBUFFERED:'1'}});
  let errors='';backend.stderr.on('data',b=>{errors=(errors+b).slice(-3000);});backend.stdout.on('data',()=>{});
  const deadline=Date.now()+25000;let ready=false;
  while(Date.now()<deadline){
    if(backend.exitCode!==null)throw Error('Fixture backend exited '+errors);
    try{const r=await httpJson(port,'/health');if(r.code===200){ready=true;break;}}catch{}
    await sleep(100);
  }
  check(ready,'Fixture backend not ready '+errors);
  const ui=await startFrontendServer({dist:path.join(root,'frontend','dist'),backendOrigin:'http://127.0.0.1:'+port});
  const win=new BrowserWindow({width:1360,height:900,show:true,autoHideMenuBar:true,
    title:'RoAgent · API/Sub 隔离协议验收' ,webPreferences:{contextIsolation:true,nodeIntegration:false,sandbox:true,webSecurity:true,backgroundThrottling:false}});
  win.webContents.setWindowOpenHandler(()=>({action:'deny'}));
  win.webContents.session.setPermissionRequestHandler((_w,_p,callback)=>callback(false));
  let closing=false;
  app.on('window-all-closed',()=>app.quit());
  app.on('before-quit',event=>{
    if(closing)return;event.preventDefault();closing=true;
    void (async()=>{await ui.close();await stopOwnedRuntime(backend,7000);app.quit();})();
  });
  await win.loadURL(ui.origin+'/');
}

async function harness(){
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'roagent-api-acceptance-'));
  const evidence=process.env.ROAGENT_QA_EVIDENCE_DIR ||
    'D:/Tools/roagent-ui-preview/roagent-electron-chat-work-evidence';
  fs.mkdirSync(evidence,{recursive:true});
  const debug=await findUnusedPort();
  const child=spawn(path.join(root,'frontend','node_modules','electron','dist','electron.exe'),[
    '--remote-debugging-port='+debug,__filename
  ],{cwd:root,windowsHide:true,stdio:['ignore','pipe','pipe'],env:{...process.env,ROAGENT_NATIVE_FIXTURE_DIR:dir}});
  let log='';child.stderr.on('data',b=>{log=(log+b).slice(-4000);});child.stdout.on('data',b=>{log=(log+b).slice(-4000);});
  let socket,origin,token;let seq=0;const waiters=new Map();let rendererExceptions=0;
  async function cdp(method,params={}){
    const id=++seq;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>{waiters.delete(id);reject(Error('CDP timeout '+method));},20000);
      waiters.set(id,{resolve,reject,timer});socket.send(JSON.stringify({id,method,params}));
    });
  }
  async function evaluate(expression){const r=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error('Renderer expression failed '+expression.slice(0,120));return r.result?.value;}
  async function until(expression,timeout=25000){const deadline=Date.now()+timeout;while(Date.now()<deadline){if(await evaluate(expression))return;await sleep(100);}throw Error('UI timeout '+expression);}
  async function click(selector){
    const p=await evaluate('(async()=>{const e=document.querySelector('+JSON.stringify(selector)+');if(!e||e.disabled)return null;e.scrollIntoView({block:"center",behavior:"instant"});await new Promise(r=>setTimeout(r,80));const b=e.getBoundingClientRect();const x=b.x+b.width/2,y=b.y+b.height/2;const hit=document.elementFromPoint(x,y);if(!hit||!(hit===e||e.contains(hit)))throw Error("Target obscured");return {x,y};})()');
    check(p,'Clickable missing '+selector);
    await cdp('Input.dispatchMouseEvent',{type:'mouseMoved',button:'none',...p});
    await cdp('Input.dispatchMouseEvent',{type:'mousePressed',button:'left',clickCount:1,...p});
    await cdp('Input.dispatchMouseEvent',{type:'mouseReleased',button:'left',clickCount:1,...p});await sleep(100);
  }
  async function api(route){const r=await fetch(origin+route,{headers:{'X-RoAgent-Terminal-Key':token},signal:AbortSignal.timeout(8000)});check(r.ok,'HTTP '+r.status+' '+route);return r.json();}
  async function shot(name){const r=await cdp('Page.captureScreenshot',{format:'png'});const target=path.join(evidence,name);fs.writeFileSync(target,Buffer.from(r.data,'base64'));console.log('IMAGE',target);}
  async function enter(prompt){await click('textarea[aria-label="对话草稿"]');await cdp('Input.insertText',{text:prompt});await click('button[aria-label="发送 Chat 消息"]');}
  async function post(route,payload){
    const response=await fetch(origin+route,{method:"POST",
      headers:{"Content-Type":"application/json","X-RoAgent-Terminal-Key":token},
      body:JSON.stringify(payload),signal:AbortSignal.timeout(8000)});
    return {status:response.status,result:response.status===204?null:await response.json()};
  }
  async function verifyUserConfirmedChatWork(){
    const beforeEvents=JSON.stringify(await api("/events"));
    // The source Chat and Sub evidence is inserted ONLY into the disposable
    // fixture SQLite. It never invokes a model. Prior real model tests stay untouched.
    const seeded=await post("/studio/qa/seed-work-handoff",{});
    check(seeded.status===200&&seeded.result.kind==="synthetic_persisted_chat_source_no_model",
      "No isolated Chat source was seeded");
    const {conversation_id,turn_id}=seeded.result;
    const all=await api("/studio/chat/conversations");
    check(all.length===1&&all[0].id===conversation_id,"Unexpected source conversation");
    await click(".studio-tree-item");
    await click(".studio-mode-switch button:first-child");
    await until('Boolean(document.querySelector('+JSON.stringify(
      '.studio-chat-turn[data-turn-id="'+turn_id+'"]')+'))',18000);
    await until('Boolean(document.querySelector('+JSON.stringify(
      '[aria-label="将这轮 Chat 交接给 Work"]')+'))',15000);
    check((await api("/studio/terminals")).length===0,"Unexpected terminal before operator confirm");
    await click('[aria-label="将这轮 Chat 交接给 Work"]');
    await until('document.querySelector('+
      JSON.stringify('dialog[aria-label="确认 Chat 到 Work 交接"]')+')?.open===true');
    check(await evaluate('document.querySelector(".chat-work-confirm")?.textContent?.includes("1 个完成")==false'),
      "Do not misreport two completed children as a partial result");
    check(await evaluate('document.querySelector(".chat-work-confirm")?.textContent?.includes("2 个完成")'),
      "Chat preview lacks two actual Sub completion records");
    check(await evaluate('document.querySelector(".chat-work-confirm-goal")?.textContent?.includes("完成两个 Sub")'),
      "The actual user goal is not prominent in handoff confirmation");
    await shot("H00-chat-work-proposal-operator-preview.png");
    // A short, narrow viewport must preserve a visible confirm/cancel footer,
    // while longer provenance can scroll inside the modal rather than clipping.
    await cdp("Emulation.setDeviceMetricsOverride",{
      width:390,height:430,deviceScaleFactor:1,mobile:false,
    });
    await sleep(180);
    const mobileDialog=await evaluate(`(()=>{
      const d=document.querySelector(".chat-work-confirm");
      const body=d?.querySelector(".chat-work-confirm-body");
      const footer=d?.querySelector(".studio-native-dialog-actions");
      const rect=footer?.getBoundingClientRect();
      return {bodyRole:body?.getAttribute("role"),footerTop:rect?.top,
        footerBottom:rect?.bottom,viewport:innerHeight,
        dialogTop:d?.getBoundingClientRect().top,dialogBottom:d?.getBoundingClientRect().bottom,
        dialogMaxHeight:d?getComputedStyle(d).maxHeight:null,
        formHeight:d?.querySelector("form")?.getBoundingClientRect().height,
        scrollDistance:(body?.scrollHeight||0)-(body?.clientHeight||0),
        pageOverflow:document.documentElement.scrollWidth>innerWidth};
    })()`);
    await shot("H00b-chat-work-confirm-mobile.png");
    check(mobileDialog.bodyRole==="region"&&mobileDialog.footerTop>=0&&
      mobileDialog.footerBottom<=mobileDialog.viewport&&
      mobileDialog.scrollDistance>0&&!mobileDialog.pageOverflow,
      "Short mobile handoff dialog clips actions or lacks an independent scroll region "+JSON.stringify(mobileDialog));
    await cdp("Emulation.clearDeviceMetricsOverride");
    await click('dialog[aria-label="确认 Chat 到 Work 交接"] button[type="button"]');
    await until('!document.querySelector("dialog[aria-label=\\\"确认 Chat 到 Work 交接\\\"]")');
    check((await api("/studio/observations/handoffs")).length===0,
      "Cancellation created a Work handoff without authorization");
    await click('[aria-label="将这轮 Chat 交接给 Work"]');
    await until('document.querySelector("dialog.chat-work-confirm")?.open===true');
    await cdp("Input.dispatchKeyEvent",{type:"rawKeyDown",key:"Escape",code:"Escape",windowsVirtualKeyCode:27});
    await cdp("Input.dispatchKeyEvent",{type:"keyUp",key:"Escape",code:"Escape",windowsVirtualKeyCode:27});
    await until('!document.querySelector("dialog.chat-work-confirm")');
    check((await api("/studio/observations/handoffs")).length===0,
      "Keyboard Escape accidentally created a handoff");

    await click('[aria-label="将这轮 Chat 交接给 Work"]');
    await until('document.querySelector('+
      JSON.stringify('dialog[aria-label="确认 Chat 到 Work 交接"]')+')?.open===true');
    await click('dialog[aria-label="确认 Chat 到 Work 交接"] button[type="submit"]');
    await until('document.querySelector(".studio-mode-switch button:nth-child(2)")?.getAttribute("aria-pressed")==="true"',16000);
    await until('Boolean(document.querySelector(".studio-work-handoff"))',16000);
    // Work should prioritize a VS Code-style terminal surface, with a
    // one-line handoff summary and opt-in right-side evidence inspector.
    await until('Boolean(document.querySelector(".studio-work-handoff-toggle"))',16000);
    const beforeExpand=await evaluate('document.querySelector(".orca-terminal-display")?.getBoundingClientRect().height');
    check(await evaluate('!document.querySelector(".studio-work-handoff-panel")'),
      "Work handoff starts expanded and takes terminal space");
    check(await evaluate('document.querySelector(".studio-work-handoff")?.getBoundingClientRect().height<=54'),
      "Collapsed handoff bar is not compact");
    check(await evaluate('document.querySelector(".studio-work-handoff-summary")?.textContent?.includes("完成两个 Sub")'),
      "Collapsed handoff loses the original task identity");
    await shot("H01a-work-compact-default.png");
    await click('[aria-label="查看交接详情"]');
    await until('document.querySelector(".studio-work-source-evidence")?.textContent?.includes("2 个完成")',16000);
    const expanded=await evaluate(`(()=>{
      const p=document.querySelector(".studio-work-handoff-panel");
      const b=p?.getBoundingClientRect();
      return {left:b?.left,right:b?.right,top:b?.top,bottom:b?.bottom,
        viewportWidth:innerWidth,viewportHeight:innerHeight,
        terminalHeight:document.querySelector(".orca-terminal-display")?.getBoundingClientRect().height};
    })()`);
    check(expanded.left>=0&&expanded.right<=expanded.viewportWidth&&
      expanded.top>=0&&expanded.bottom<=expanded.viewportHeight&&
      Math.abs(expanded.terminalHeight-beforeExpand)<=1,
      "Opening inspector steals terminal height or clips beyond viewport "+JSON.stringify(expanded));
    const handed=await api("/studio/observations/handoffs");
    check(handed.length===1&&handed[0].source_conversation_id===conversation_id&&
      handed[0].source_turn_id===turn_id&&handed[0].status==="prepared",
      "Source Chat turn was not durably bound to the prepared Work handoff");
    check((await api("/studio/terminals")).length===0,
      "Preparing a Chat proposal unexpectedly launched a Work terminal");
    check(await evaluate('document.querySelector(".studio-work-handoff-goal")?.textContent?.includes("完成两个 Sub")'),
      "Work does not show the original task goal after Chat handoff");
    check(await evaluate('document.querySelector(".studio-work-source-identity summary")?.textContent?.includes("来源")'),
      "Work cannot expand full source conversation/turn IDs for verification");
    check(await evaluate('document.querySelector(".orca-terminal-placeholder")?.textContent?.includes("交接")'),
      "Empty Work view fails to explain that a pending handoff needs linked terminal confirmation");
    check(await evaluate('!document.querySelector(".orca-terminal-placeholder button")'),
      "A second standalone PowerShell action disguises itself as the pending handoff");
    check(await evaluate('document.querySelector("button.orca-terminal-primary")?.textContent?.includes("独立")'),
      "Manual new-terminal action is not distinguished from linked handoff");
    check(await evaluate('document.querySelector("button.orca-terminal-primary")?.getAttribute("aria-label")==="新建独立终端"'),
      "Assistive technology cannot distinguish a standalone terminal from an attached handoff");
    await click(".studio-work-source-identity summary");
    await cdp("Input.dispatchKeyEvent",{type:"rawKeyDown",key:"Escape",code:"Escape",windowsVirtualKeyCode:27});
    await cdp("Input.dispatchKeyEvent",{type:"keyUp",key:"Escape",code:"Escape",windowsVirtualKeyCode:27});
    await until('!document.querySelector(".studio-work-handoff-panel")');
    check(await evaluate('document.activeElement?.getAttribute("aria-label")==="查看交接详情"'),
      "Escape does not restore keyboard focus to the inspector toggle");
    check((await api("/studio/terminals")).length===0,
      "Keyboard-only inspector collapse created an unintended terminal");
    await click('[aria-label="查看交接详情"]');
    await until('document.querySelector(".studio-work-source-evidence")?.textContent?.includes("2 个完成")');
    await shot("H01-work-source-sub-evidence-no-terminal.png");
    await click('[aria-label="收起交接详情"]');
    await until('!document.querySelector(".studio-work-handoff-panel")');
    check((await api("/studio/terminals")).length===0,
      "Closing source inspector unexpectedly created a terminal");
    await cdp("Emulation.setDeviceMetricsOverride",{
      width:390,height:650,deviceScaleFactor:1,mobile:false,
    });
    await sleep(180);
    const mobileWork=await evaluate(`(()=>{
      const action=document.querySelector('button[aria-label="创建交接终端"]');
      const rect=action?.getBoundingClientRect();
      return {actionLeft:rect?.left,actionRight:rect?.right,actionTop:rect?.top,
        actionBottom:rect?.bottom,viewportWidth:innerWidth,viewportHeight:innerHeight,
        pageWidth:document.documentElement.scrollWidth,
        barHeight:document.querySelector(".studio-work-handoff")?.getBoundingClientRect().height,
        terminalHeight:document.querySelector(".orca-terminal-display")?.getBoundingClientRect().height,
        placeholderHeight:document.querySelector(".orca-terminal-placeholder")?.getBoundingClientRect().height};
    })()`);
    await shot("H01b-work-pending-mobile.png");
    check(mobileWork.actionLeft>=0&&mobileWork.actionRight<=mobileWork.viewportWidth&&
      mobileWork.actionTop>=0&&mobileWork.actionBottom<=mobileWork.viewportHeight&&
      mobileWork.pageWidth<=mobileWork.viewportWidth&&mobileWork.placeholderHeight>=100&&
      mobileWork.terminalHeight>=180&&mobileWork.barHeight<=54,
      "Mobile Work clips handoff actions or collapses the terminal "+JSON.stringify(mobileWork));
    await click('[aria-label="查看交接详情"]');
    await until('Boolean(document.querySelector(".studio-work-handoff-panel"))');
    const mobileInspector=await evaluate(`(()=>{
      const p=document.querySelector(".studio-work-handoff-panel");
      const r=p?.getBoundingClientRect();
      const goal=document.querySelector(".studio-work-handoff-goal");
      return {left:r?.left,right:r?.right,top:r?.top,bottom:r?.bottom,
        vw:innerWidth,vh:innerHeight,goalVisible:Boolean(goal?.textContent?.includes("完成两个 Sub")),
        terminalHeight:document.querySelector(".orca-terminal-display")?.getBoundingClientRect().height};
    })()`);
    await shot("H01c-work-inspector-mobile.png");
    check(mobileInspector.left>=0&&mobileInspector.right<=mobileInspector.vw&&
      mobileInspector.top>=0&&mobileInspector.bottom<=mobileInspector.vh&&
      mobileInspector.goalVisible&&
      Math.abs(mobileInspector.terminalHeight-mobileWork.terminalHeight)<=1,
      "Mobile inspector covers outside viewport or resizes terminal "+JSON.stringify(mobileInspector));
    await click('[aria-label="收起交接详情"]');
    await cdp("Emulation.clearDeviceMetricsOverride");
    await click('[aria-label="创建交接终端"]');
    await until('document.querySelector('+
      JSON.stringify('dialog[aria-label="确认启动 Work 终端"]')+')?.open===true');
    check((await api("/studio/terminals")).length===0,
      "Clicking a launch offer without confirming started a terminal");
    await shot("H02-work-terminal-second-explicit-confirmation.png");
    await click('dialog[aria-label="确认启动 Work 终端"] button[type="button"]');
    await until('!document.querySelector("dialog[aria-label=\\\"确认启动 Work 终端\\\"]")');
    check((await api("/studio/terminals")).length===0,
      "Cancelling launch created a terminal");
    await click('[aria-label="创建交接终端"]');
    await until('document.querySelector('+
      JSON.stringify('dialog[aria-label="确认启动 Work 终端"]')+')?.open===true');
    await click('dialog[aria-label="确认启动 Work 终端"] button[type="submit"]');
    await until('document.querySelector(".studio-work-handoff-state")?.textContent?.includes("已关联")',17000);
    const after=await api("/studio/terminals");
    check(after.length===1&&after[0].preset==="powershell","Not exactly one operator-confirmed Work PTY");
    const linked=await api("/studio/observations/handoffs");
    check(linked.length===1&&linked[0].status==="attached"&&
      linked[0].terminal_id===after[0].terminal_id,"Work handoff is not attached");
    // The review entry must reopen its source panel, not require a hunt for
    // hidden editing controls. Cancel is presentation-only, not a review.
    check(await evaluate('!document.querySelector(".studio-work-handoff-panel")'),
      "Review inspector should default to collapsed after terminal attach");
    await click('[aria-label="记录 Work 验收"]');
    await until('Boolean(document.querySelector(".studio-work-review-editor"))');
    check(await evaluate('document.querySelector(".studio-work-handoff-panel")?.contains(document.querySelector(".studio-work-review-editor"))'),
      "Review editor is not reachable inside the source inspector");
    await shot("H03a-work-review-inspector-opens.png");
    await click('[aria-label="取消 Work 验收编辑"]');
    check((await api("/studio/observations/handoffs"))[0].status==="attached",
      "Cancelling the review UI accidentally committed review");
    await click('[aria-label="收起交接详情"]');
    await until('!document.querySelector(".studio-work-handoff-panel")');
    check((await api("/studio/terminals")).length===1,
      "Collapsing the source panel released the real terminal");
    // Atomic API identity: a repeated request with the same logical intent
    // returns exactly the original terminal, even if its first HTTP ACK was lost.
    const duplicate=await post("/studio/terminals",{
      worktree:handed[0].worktree,preset:"powershell",
      request_id:"handoff-term-"+handed[0].id,
    });
    check(duplicate.status===200&&duplicate.result.terminal_id===after[0].terminal_id,
      "Repeated terminal request created a second PTY");
    const conflicting=await post("/studio/terminals",{
      worktree:handed[0].worktree,preset:"powershell",cols:119,
      request_id:"handoff-term-"+handed[0].id,
    });
    check(conflicting.status===409,"Conflicting repeated request was accepted");
    check((await api("/studio/terminals")).length===1,"Terminal duplicate escaped owner boundary");
    await shot("H03-work-terminal-attached-evidence.png");
    // Simulate frontend loss; the backend PTY and attachment must remain
    // observable, but no command or model request should be replayed.
    await cdp("Network.emulateNetworkConditions",{
      offline:true,latency:0,downloadThroughput:0,uploadThroughput:0,
    });
    await sleep(1100);
    await cdp("Network.emulateNetworkConditions",{
      offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1,
    });
    const start=await evaluate("performance.timeOrigin");
    await cdp("Page.reload",{ignoreCache:true});
    await until('performance.timeOrigin!=='+start+' && document.querySelector(".studio-work-handoff-state")?.textContent?.includes("已关联")',20000);
    check((await api("/studio/terminals")).length===1,"Network recovery launched another terminal");
    check(JSON.stringify(await api("/events"))===beforeEvents,
      "Read-only Chat/Work handoff wrote Runtime Core events");
    check(rendererExceptions===0,"Electron renderer exceptions: "+rendererExceptions);
    const messages=await api("/studio/qa/receipts");
    check(messages.external_model_requests===0&&messages.requests.length===0,
      "Synthetic UI scenario accidentally sent model inference");
    await shot("H04-work-recovered-after-network-refresh.png");
    // Close only the one owned disposable PTY. Never touch user terminals.
    const remove=await fetch(origin+"/studio/terminals/"+encodeURIComponent(after[0].terminal_id),{
      method:"DELETE",headers:{"X-RoAgent-Terminal-Key":token},
      signal:AbortSignal.timeout(6000),
    });
    check(remove.status===204,"Fixture PTY cleanup refused");
    check((await api("/studio/terminals")).length===0,"Test terminal survived cleanup");
    console.log("CHAT_WORK_REAL_ELECTRON_EXPLICIT_HANDOFF=PASS",JSON.stringify({
      sourceConversationBound:true,sourceTurnBound:true,twoSubReceiptsVisible:true,
      creationConfirmationRequired:true,terminalConfirmationRequired:true,
      repeatedIdempotent:true,noModelRequests:true,networkRecovery:true,
    }));
  }
  try{
    let page;const deadline=Date.now()+35000;
    while(Date.now()<deadline){
      check(child.exitCode===null,'Electron exit '+log);
      try{const r=await fetch('http://127.0.0.1:'+debug+'/json/list');const list=await r.json();page=list.find(x=>x.type==='page'&&x.url.startsWith('http://127.0.0.1:'));if(page?.webSocketDebuggerUrl)break;}catch{}
      await sleep(150);
    }
    check(page?.webSocketDebuggerUrl,'Missing Electron page '+log);origin=new URL(page.url).origin;
    socket=new WebSocket(page.webSocketDebuggerUrl);
    socket.addEventListener('message',e=>{const m=JSON.parse(e.data);if(m.id&&waiters.has(m.id)){const w=waiters.get(m.id);clearTimeout(w.timer);waiters.delete(m.id);m.error?w.reject(Error(m.error.message)):w.resolve(m.result);}if(m.method==='Runtime.exceptionThrown')rendererExceptions++;});
    await new Promise((resolve,reject)=>{socket.addEventListener('open',resolve,{once:true});socket.addEventListener('error',reject,{once:true});});
    await cdp('Runtime.enable');await cdp('Page.enable');await cdp('Network.enable');
    await until('Boolean(document.querySelector(".studio-tree-item"))');
    token=(await api('/studio/terminal-access')).token;
    if(process.env.ROAGENT_QA_CHAT_WORK_UI==="1"){
      await verifyUserConfirmedChatWork();
      return;
    }
    const beforeEvents=JSON.stringify(await api('/events'));
    await click('.studio-tree-item');
    await click('.studio-mode-switch button:first-child');
    await until('document.querySelector(".studio-mode-switch button:first-child")?.getAttribute("aria-pressed")==="true"');
    await until('Boolean(document.querySelector(".api-chat"))');
    await until('document.querySelector(".api-chat-header")?.textContent?.includes("protocol-simulator")');
    check(await evaluate('!document.querySelector(".studio-chat-engine-switch,select[aria-label=\\"Chat 智能体\\"]")'),'Removed engine menu reappeared');
    await until('Boolean(document.querySelector("select[aria-label=\\"选择本轮 API 模型\\"] option[value=\\"protocol-simulator-secondary\\"]"))',15000);
    await click('button[aria-label="API 设置"]');
    await until('document.querySelector("dialog.api-connection-dialog")?.open===true');
    check(await evaluate('document.querySelector("input[aria-label=\\"API Key\\"]")?.type==="password"'),'Key is not masked');
    check(await evaluate('document.querySelectorAll(".api-connection-dialog input").length===3'),'API setup is not minimal');
    await shot('A00-api-settings.png');
    const originalApiUrl=await evaluate('document.querySelector('
      +JSON.stringify('input[aria-label="API 服务地址"]')+')?.value');
    // Known DeepSeek route must match its wire protocol BEFORE any request.
    // This is a disposable DOM-only change; do not save or touch real keys.
    await evaluate('(()=>{const e=document.querySelector('
      +JSON.stringify('input[aria-label="API 服务地址"]')+');'
      +'Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call('
      +'e,"https://api.deepseek.com/anthropic");'
      +'e.dispatchEvent(new Event("input",{bubbles:true}));return e.value})()');
    await until('document.querySelector("select[aria-label=\\"API 协议\\"]")?.value==="anthropic_messages"',8000);
    check(await evaluate('document.querySelector(".api-settings-route-hint")?.textContent?.includes("DeepSeek")'),
      'The DeepSeek route must show its actual Anthropic API protocol');
    await shot('A00c-deepseek-route-protocol-auto.png');
    await evaluate('(()=>{const e=document.querySelector('
      +JSON.stringify('input[aria-label="API 服务地址"]')+');'
      +'Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,"value").set.call('
      +'e,'+JSON.stringify(originalApiUrl)+');'
      +'e.dispatchEvent(new Event("input",{bubbles:true}));return e.value})()');
    await evaluate('(()=>{const e=document.querySelector('
      +JSON.stringify('select[aria-label="API 协议"]')+');'
      +'Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,"value").set.call('
      +'e,"chat_completions");'
      +'e.dispatchEvent(new Event("change",{bubbles:true}));return e.value})()');
    await until('document.querySelector("select[aria-label=\\"API 协议\\"]")?.value==="chat_completions"',8000);
    await click('.api-connection-check');
    await until('document.querySelector(".api-connection-result")?.textContent?.includes("官方 API 可访问")',12000);
    await shot('A00b-api-connection-check.png');
    await click('.api-connection-dialog button[type=submit]');
    await until('!document.querySelector("dialog.api-connection-dialog[open]")');
    await shot('A01-api-only-chat.png');
    await click('.api-scope > summary');await click('.api-scope input');await click('.api-scope > summary');
    await enter('查看本机各盘符的容量和占用，只读，输出中文 Markdown 表格。');
    await until('Boolean(document.querySelector("[data-tool-name=list_drives][data-tool-state=completed]"))');
    await until('document.querySelector(".studio-chat-reply")?.textContent?.length>5');
    await shot('A02-api-stream-in-progress.png');
    const chats=await api('/studio/chat/conversations');check(chats.length===1&&chats[0].provider==='api_agent','Wrong native conversation');
    const id=chats[0].id;
    const beforeReload=await evaluate('performance.timeOrigin');
    await cdp('Page.reload',{ignoreCache:true});
    await until('performance.timeOrigin!=='+beforeReload+'&&Boolean(document.querySelector(".studio-chat-markdown table"))');
    let snapshot;const end=Date.now()+25000;
    while(Date.now()<end){snapshot=await api('/studio/chat/conversations/'+id);if(snapshot.turns[0].status==='completed')break;await sleep(100);}
    check(snapshot.turns[0].status==='completed','Native tool loop did not complete');
    check(snapshot.turns[0].model_id==='protocol-simulator','Original turn must own its initial model');
    await until('document.querySelector(".studio-chat-reply")?.textContent?.includes("本地 API 协议测试")');
    await until('document.querySelector(".studio-chat-turn")?.dataset.turnState==="completed"');
    const events=await api('/studio/chat/conversations/'+id+'/events?after=0');
    check(events.filter(e=>e.kind==='user').length===1,'Reload resent a prompt');
    const tool=events.find(e=>e.kind==='tool.completed'&&e.data?.name==='list_drives');
    check(tool?.data?.result?.source==='local_os'&&tool.data.result.volumes.length>0,'No real OS volume evidence');
    check(events.filter(e=>e.kind==='delta').map(e=>e.text).join('')===snapshot.turns[0].reply,'Delta replay does not match durable final output');
    check(await evaluate('[...document.querySelectorAll(".studio-chat-markdown table tbody tr")].every(r=>r.cells.length===4)&&document.querySelector(".studio-chat-markdown tbody td")?.textContent==="C:"'),'GFM table column mapping corrupted');
    await shot('A03-api-os-table-after-reload.png');
    // Change the model INSIDE the same conversation; no new conversation and
    // no mutation of earlier turn's already-authoritative model identity.
    const selector='select[aria-label="选择本轮 API 模型"]';
    await evaluate('(()=>{const e=document.querySelector('+JSON.stringify(selector)+');'
      +'Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,"value").set.call(e,"protocol-simulator-secondary");'
      +'e.dispatchEvent(new Event("change",{bubbles:true}));return true})()');
    await until('document.querySelector("[data-effective-model]")?.dataset.effectiveModel==="protocol-simulator-secondary"');
    await shot('A03b-api-model-switched-same-chat.png');
    // A new explicit grant after page reload; the prior task's scope is not silently inherited.
    await click('.api-scope > summary');await click('.api-scope input');await click('.api-scope > summary');
    await click('button[aria-label="启用 Sub 子智能体"]');
    await enter('请委派两个子智能体分别检查 D 和 E 盘，只读有限扫描，然后汇总。');
    await until('document.querySelectorAll(".native-child").length===2');
    await cdp('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
    await sleep(2200);
    await cdp('Network.emulateNetworkConditions',{offline:false,latency:0,downloadThroughput:-1,uploadThroughput:-1});
    const teamEnd=Date.now()+25000;
    while(Date.now()<teamEnd){snapshot=await api('/studio/chat/conversations/'+id);if(snapshot.turns[1]?.status==='completed')break;await sleep(100);}
    check(snapshot.turns[1]?.status==='completed','Delegation fixture did not complete');
    check(snapshot.turns[1].model_id==='protocol-simulator-secondary',
      'Sub turn did not preserve manually switched model');
    check(snapshot.turns[0].model_id==='protocol-simulator',
      'Switch overwrote prior turn model identity');
    check((await api('/studio/chat/conversations')).length===1,
      'Changing model created an unwanted second conversation');
    const requestLog=await api('/studio/qa/receipts');
    const chosen=requestLog.requests.map(x=>x.model);
    check(chosen.includes('protocol-simulator')&&chosen.includes('protocol-simulator-secondary'),
      'Real HTTP fixture did not receive both distinct model choices');
    check(chosen.filter(x=>x==='protocol-simulator-secondary').length>=2,
      'Child model did not inherit the parent turn model');
    await until('document.querySelector(".studio-chat-messages")?.textContent?.includes("两个子任务的汇总")');
    check(snapshot.activity.filter(e=>e.kind==='agent.started'&&e.turn_id===snapshot.turns[1].id).length===3,'Missing main + 2 distinct agent lifecycles');
    check(snapshot.activity.filter(e=>e.kind==='tool.completed'&&e.data?.name==='inspect_directory').length===2,'Two actual directory tools not observed');
    await until('document.querySelectorAll(".studio-chat-turn")[1]?.dataset.turnState==="completed"');
    await evaluate('(()=>{const area=document.querySelector(".studio-chat-messages");const card=document.querySelectorAll(".native-chat-activity")[1];area.scrollTop+=card.getBoundingClientRect().top-area.getBoundingClientRect().top;})()');
    await shot('A04-api-sub-after-reconnect.png');
    // Restore the SAME conversation after changing models; next default
    // should be its latest durable turn model, not the original model.
    const secondReload=await evaluate('performance.timeOrigin');
    await cdp('Page.reload',{ignoreCache:true});
    await until('performance.timeOrigin!=='+secondReload+'&&'
      +'document.querySelector("select[aria-label=\\"选择本轮 API 模型\\"]")?.value==='
      +'"protocol-simulator-secondary"',18000);
    await until('document.querySelectorAll(".native-child").length===2',13000);
    // Explicitly opt into local automatic choice and confirm visible preflight.
    await evaluate('(()=>{const e=document.querySelector('
      +JSON.stringify('select[aria-label="选择本轮 API 模型"]')+');'
      +'Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,"value")'
      +'.set.call(e,"auto");e.dispatchEvent(new Event("change",{bubbles:true}));return true})()');
    await until('document.querySelector("[data-effective-model]")?.dataset.effectiveModel==='
      +'"protocol-simulator"',8000);
    await shot('A04b-api-auto-model-preview.png');
    await enter('停止测试');
    await until('Boolean(document.querySelector("button[aria-label=\\"停止当前任务\\"]"))');
    await click('button[aria-label="停止当前任务"]');
    const stopEnd=Date.now()+10000;
    while(Date.now()<stopEnd){snapshot=await api('/studio/chat/conversations/'+id);if(snapshot.turns[2]?.status==='cancelled')break;await sleep(100);}
    check(snapshot.turns[2]?.status==='cancelled','Native stop did not propagate');
    check(snapshot.turns.length===3,'Unexpected automatic replays');
    check(snapshot.turns[2].model_id==='protocol-simulator',
      'Automatic preflight did not store the exact chosen model');
    check(JSON.stringify(await api('/events'))===beforeEvents,'Read-only native Chat mutated Runtime Core');
    await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:780,deviceScaleFactor:1,mobile:false});
    await until('document.querySelector(".studio-sidebar").getBoundingClientRect().right<=1');
    check(await evaluate('document.documentElement.scrollWidth<=innerWidth&&document.querySelector(".api-chat-header").getBoundingClientRect().left>=0'),'Mobile content clipped or sidebar overlapping');
    await shot('A05-api-chat-mobile.png');
    check(rendererExceptions===0,'Renderer threw '+rendererExceptions+' exceptions');
    fs.writeFileSync(path.join(evidence,'api-chat-isolated-acceptance.json'),JSON.stringify({
      kind:'loopback_http_protocol_simulator_real_os_tools',paid_model_requests:0,conversation:snapshot,
      checks:{stream:true,refresh_no_resend:true,two_children:true,reconnect:true,cancel:true,markdown:true},
      observed_at:new Date().toISOString()
    },null,2));
    console.log('API_CHAT_REAL_HTTP_TOOL_SUB_E2E=PASS');
  }catch(error){
    if(socket?.readyState===WebSocket.OPEN){
      try{await shot('A09-api-acceptance-failure.png');
        console.log('DIAGNOSTIC',await evaluate('JSON.stringify({activeTree:document.querySelector(".studio-tree-item.active")?.title,mode:document.querySelector(".studio-mode-switch .selected")?.textContent,body:document.body.innerText.slice(-3000)})'));}catch{}
    }
    throw error;
  }finally{
    if(socket?.readyState===WebSocket.OPEN){try{await cdp('Page.close');}catch{}socket.close();}
    const deadline=Date.now()+12000;while(child.exitCode===null&&Date.now()<deadline)await sleep(100);
    if(child.exitCode===null)child.kill();
    console.log('OWNED_TEST_PROCESS_EXITED',child.exitCode!==null);
  }
}
if(process.versions.electron){electronMain().catch(e=>{console.error(e.message);process.exitCode=1;require('electron').app.quit();});}
else{harness().catch(e=>{console.error('NATIVE_CHAT_ACCEPTANCE_FAILED',e.stack);process.exitCode=1;});}
