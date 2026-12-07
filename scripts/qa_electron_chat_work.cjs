"use strict";
// Real Electron + React + WinPTY acceptance. Disposable DB and profile;
// no paid model calls, no Runtime Task mutations, no other repository writes.
const fs=require("node:fs"),path=require("node:path"),os=require("node:os");
const {DatabaseSync}=require("node:sqlite");
const {spawn}=require("node:child_process");
const {findUnusedPort}=require("../frontend/desktop/runtime-service.cjs");
const {gateOutcome}=require("../frontend/desktop/terminal-gate.cjs");
const root=path.resolve(__dirname,"..");
const imageDir="D:\\Tools\\roagent-ui-preview\\roagent-electron-chat-work-evidence";
const temp=fs.mkdtempSync(path.join(os.tmpdir(),"roagent-chat-work-real-"));
fs.mkdirSync(imageDir,{recursive:true});
const delay=ms=>new Promise(r=>setTimeout(r,ms)),check=(x,msg)=>{if(!x)throw Error(msg)};
let appProc,ws,origin,token,tabId,seq=0,exceptions=0,terminal=null;
const waiters=new Map(),events=new Map();

async function rpc(method,params={},timeout=15000){
  const id=++seq;
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{waiters.delete(id);reject(Error("CDP timeout "+method));},timeout);
    waiters.set(id,{resolve,reject,timer});
    ws.send(JSON.stringify({id,method,params}));
  });
}
async function evaluate(expr){
  const result=await rpc("Runtime.evaluate",{expression:expr,returnByValue:true,awaitPromise:true});
  if(result.exceptionDetails)throw Error("Browser JS error");
  return result.result?.value;
}
async function until(expr,timeout=25000){
  const end=Date.now()+timeout;
  while(Date.now()<end){if(await evaluate(expr))return;await delay(180);}
  throw Error("UI timed out "+expr.slice(0,135));
}
async function click(selector){
  const obj=await evaluate('(()=>{const e=document.querySelector('+JSON.stringify(selector)+');if(!e||e.disabled)return null;e.scrollIntoView({block:"center"});const b=e.getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2,w:b.width,h:b.height};})()');
  check(obj?.w>0&&obj?.h>0,"Missing clickable "+selector);
  for(const type of ["mouseMoved","mousePressed","mouseReleased"]){
    await rpc("Input.dispatchMouseEvent",{type,x:obj.x,y:obj.y,button:type==="mouseMoved"?"none":"left",clickCount:1});
  }
  await delay(120);
}
async function hover(selector){
  const point=await evaluate('(()=>{const e=document.querySelector('+JSON.stringify(selector)+');if(!e)return null;const b=e.getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2}})()');
  check(point,"Missing hover target "+selector);
  await rpc("Input.dispatchMouseEvent",{type:"mouseMoved",x:point.x,y:point.y,button:"none"});
  await delay(300); // wait for the CSS background transition to settle
}
async function doubleClick(selector){
  const obj=await evaluate('(()=>{const e=document.querySelector('+
    JSON.stringify(selector)+');if(!e)return null;const b=e.getBoundingClientRect();'+
    'return {x:b.x+b.width/2,y:b.y+b.height/2,w:b.width,h:b.height}})()');
  check(obj?.w>0&&obj?.h>0,"Cannot double-click "+selector);
  for(let count=1;count<=2;count++){
    await rpc("Input.dispatchMouseEvent",{
      type:"mousePressed",x:obj.x,y:obj.y,button:"left",clickCount:count,
    });
    await rpc("Input.dispatchMouseEvent",{
      type:"mouseReleased",x:obj.x,y:obj.y,button:"left",clickCount:count,
    });
  }
  await delay(200);
}
async function screenshot(name){
  const shot=await rpc("Page.captureScreenshot",{format:"png"},26000);
  const dest=path.join(imageDir,name);
  fs.writeFileSync(dest,Buffer.from(shot.data,"base64"));
  console.log("IMAGE",dest,fs.statSync(dest).size);
}
async function localApi(route,method="GET",body){
  const response=await fetch(origin+route,{
    method,
    headers:{"Content-Type":"application/json",...(token?{"X-RoAgent-Terminal-Key":token}:{})},
    body:body===undefined?undefined:JSON.stringify(body),
    signal:AbortSignal.timeout(15000),
  });
  const data=await response.text();
  if(!response.ok)throw Error("Backend "+method+" "+route+" HTTP "+response.status+" "+data.slice(0,150));
  return data?JSON.parse(data):null;
}
async function query(url){
  try{const response=await fetch(url,{signal:AbortSignal.timeout(1400)});return response.ok?response.json():null;}
  catch{return null;}
}
async function boot(){
  const binary=path.join(root,"frontend","node_modules","electron","dist","electron.exe");
  check(fs.existsSync(binary),"Patched Electron binary unavailable");
  const debug=await findUnusedPort();
  appProc=spawn(binary,["--remote-debugging-port="+debug,
    path.join(root,"frontend","desktop","main.cjs"),"--roagent-qa-size=1360x900"],{
    cwd:root,windowsHide:true,stdio:["ignore","pipe","pipe"],
    env:{...process.env,
      ROAGENT_DESKTOP_TEST_PROFILE:path.join(temp,"profile"),
      ROAGENT_DESKTOP_DB:path.join(temp,"runtime.sqlite3"),
      ROAGENT_PRIVATE_STATE_DIR:path.join(temp,"private"),
    },
  });
  let log="";
  appProc.stderr.on("data",buffer=>{log=(log+buffer.toString()).slice(-4000);});
  appProc.stdout.on("data",()=>{});
  const deadline=Date.now()+34000;
  let page;
  while(Date.now()<deadline){
    if(appProc.exitCode!==null)throw Error("Electron exited "+log.slice(-400));
    const list=await query("http://127.0.0.1:"+debug+"/json/list");
    page=list?.find(x=>x.type==="page"&&x.url.startsWith("http://127.0.0.1:"));
    if(page?.webSocketDebuggerUrl)break;
    await delay(250);
  }
  check(page?.webSocketDebuggerUrl,"Electron CDP native page unavailable "+log.slice(-300));
  tabId=page.id;
  origin=new URL(page.url).origin;
  ws=new WebSocket(page.webSocketDebuggerUrl);
  ws.addEventListener("message",event=>{
    const d=JSON.parse(event.data);
    if(d.id&&waiters.has(d.id)){
      const p=waiters.get(d.id);waiters.delete(d.id);clearTimeout(p.timer);
      d.error?p.reject(Error(d.error.message)):p.resolve(d.result);
    }
    if(d.method==="Runtime.exceptionThrown")exceptions++;
    if(events.has(d.method))events.get(d.method)(d.params);
  });
  await new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>reject(Error("Electron debugger did not open")),8000);
    ws.addEventListener("open",()=>{clearTimeout(timer);resolve();},{once:true});
  });
  await rpc("Runtime.enable");await rpc("Page.enable");
  // These legacy-mode checks retain an explicit Codex preference; the native
  // default has its own qa_native_chat_desktop.cjs acceptance.
  await until('Boolean(document.querySelector(".studio-shell"))',25000);
  await evaluate('sessionStorage.setItem("roagent.studio-chat-provider.v2","codex")');
  const initialOrigin=await evaluate('performance.timeOrigin');
  await rpc("Page.reload",{ignoreCache:true});
  await until('performance.timeOrigin!=='+initialOrigin+'&&Boolean(document.querySelector(".studio-shell"))',25000);
  check(await evaluate('typeof window.require==="undefined"&&typeof window.process==="undefined"'),
    "Native Electron renderer has Node access");
  token=(await localApi("/studio/terminal-access")).token;
  check(token?.length>25,"Electron origin lacks owner access key");
  const git=await localApi("/integrations/local-git");
  console.log("ELECTRON_GIT_INVENTORY",JSON.stringify({available:git.available,root:git.repository_root,reason:git.reason,worktrees:git.worktrees?.length}));
  console.log("ELECTRON_NATIVE_STUDIO_READY",origin);
}
async function observedGate(id,mark,timeout){
  let cursor=0,output="";
  const stop=Date.now()+timeout;
  while(Date.now()<stop){
    const packet=await localApi("/studio/terminals/"+id+"/output?cursor="+cursor);
    cursor=packet.cursor;output+=packet.output;
    if(output.length>155000)output=output.slice(-125000);
    const observed=gateOutcome(output,mark);
    if(observed==="passed")return output.length;
    if(observed==="failed") {
      const plain=output.replace(/\x1b\[[0-?]*[ -/]*[@-~]/g,"");
      fs.writeFileSync(path.join(imageDir,"diagnostic-"+mark+".txt"),plain,"utf8");
      throw Error("Terminal gate failed: "+mark+" plain_excerpt="+JSON.stringify(plain.slice(-2200)));
    }
    if(!packet.running)throw Error("Real WinPTY exited before "+mark);
    await delay(300);
  }
  throw Error("No verified Work gate output for "+mark+", last chars "+output.slice(-170));
}
async function waitForPowerShellReady(id,timeout=24000){
  let cursor=0,output="";
  const untilTime=Date.now()+timeout;
  while(Date.now()<untilTime){
    const report=await localApi("/studio/terminals/"+id+"/output?cursor="+cursor);
    cursor=report.cursor;
    output+=report.output;
    // The shell is launched with -NoProfile. Its startup prompt is a
    // prerequisite for sending complex multiline-sized gate commands.
    if(/PS [^\r\n]{1,240}> ?/.test(output)){
      console.log("WINPTY_SHELL_PROMPT_OBSERVED=true");
      return;
    }
    if(!report.running)throw Error("Owned PowerShell exited during initialization");
    await delay(250);
  }
  throw Error("Owned PowerShell prompt missing; cursor="+cursor+" buffered_chars="+output.length+" last_output="+JSON.stringify(output.slice(-340)));
}
async function runGate(id,command,label,timeout){
  const line=command+"; if ($LASTEXITCODE -eq 0) { Write-Output '"+label+
    "_PASS' } else { Write-Output '"+label+"_FAIL' }\r";
  await localApi("/studio/terminals/"+id+"/input","POST",{data:line});
  const chars=await observedGate(id,label,timeout);
  console.log("WORK_REAL_TERMINAL_GATE",label,"observed_chars",chars);
}
async function verifyDesktopDialogs(){
  await until('Boolean(document.querySelector(".studio-tree-item.active"))',15000);
  await click('button[aria-label="添加本地 Git 仓库"]');
  await until('Boolean(document.querySelector("dialog[open] input[aria-label=\\"Git 仓库绝对路径\\"]"))');
  await screenshot("D01-add-project-native-dialog.png");
  await click('dialog[open] button[type="button"]');
  await until('!document.querySelector("dialog[open]")');
  console.log("ELECTRON_PROJECT_DIALOG_CANCEL=PASS");
  await click(".studio-mode-switch button:last-child");
  await until('Boolean(document.querySelector("button[aria-label=\\"新建终端\\"]"))');
  await click('button[aria-label="新建终端"]');
  await until('Boolean(document.querySelector(".orca-terminal-tab button[role=\\"tab\\"]"))',18000);
  const active=await localApi("/studio/terminals");
  check(active.length===1&&active[0].running,"Dialog smoke did not create real PTY");
  terminal=active[0].terminal_id;
  await doubleClick('.orca-terminal-tab button[role="tab"]');
  await until('Boolean(document.querySelector("dialog[open] input[aria-label=\\"终端标签名称\\"]"))');
  const input='dialog[open] input[aria-label="终端标签名称"]';
  await click(input);
  await evaluate('document.querySelector('+JSON.stringify(input)+').select()');
  await rpc("Input.insertText",{text:"RoAgent Dialog QA"});
  await click('dialog[open] button[type="submit"]');
  await until('!document.querySelector("dialog[open]")');
  const untilRename=Date.now()+8000;
  while(Date.now()<untilRename){
    if((await localApi("/studio/terminals"))[0]?.title==="RoAgent Dialog QA")break;
    await delay(180);
  }
  check((await localApi("/studio/terminals"))[0]?.title==="RoAgent Dialog QA",
    "Terminal was not renamed through Electron dialog");
  await click('button[aria-label="关闭 RoAgent Dialog QA"]');
  await until('Boolean(document.querySelector("dialog[open]"))');
  await screenshot("D02-close-terminal-confirmation.png");
  await click('dialog[open] button[type="button"]');
  await until('!document.querySelector("dialog[open]")');
  check((await localApi("/studio/terminals"))[0]?.running,
    "Cancelling close killed the terminal");
  await click('button[aria-label="关闭 RoAgent Dialog QA"]');
  await until('Boolean(document.querySelector("dialog[open]"))');
  await click('dialog[open] button[type="submit"]');
  await until('!document.querySelector("dialog[open]")');
  const done=Date.now()+10000;
  while(Date.now()<done && (await localApi("/studio/terminals")).length)await delay(200);
  check((await localApi("/studio/terminals")).length===0,
    "Confirmed close did not remove the PTY");
  terminal=null;
  console.log("ELECTRON_NATIVE_DIALOGS_AND_REAL_TERMINAL=PASS");
}
async function verifyRealCodexChat(){
  await click(".studio-mode-switch button:first-child");
  await until('document.querySelector("select[aria-label=\\"Chat 智能体\\"]")?.value==="codex"',20000);
  await until('document.querySelector(".studio-chat-provider-state")?.textContent?.includes("gpt-5.6-luna")',50000);
  const status=await evaluate('document.querySelector(".studio-chat-provider-state")?.textContent?.trim()');
  console.log("NATIVE_ELECTRON_CODEX_READY",status);
  await click('button[aria-label="新对话"]');
  const prompt="Reply with exactly: ROAGENT_ELECTRON_CODEX_OK";
  const marker="ROAGENT_ELECTRON_CODEX_OK";
  await click('textarea[aria-label="对话草稿"]');
  await rpc("Input.insertText",{text:prompt});
  await until('document.querySelector("button[aria-label=\\"发送 Chat 消息\\"]")?.disabled===false',13000);
  await screenshot("C01-native-codex-ready.png");
  const start=Date.now();
  await click('button[aria-label="发送 Chat 消息"]');
  await until('document.querySelector(".studio-chat-user")?.textContent?.includes("ROAGENT_ELECTRON_CODEX_OK")',18000);
  await until('document.querySelector(".studio-chat-reply")?.textContent?.includes("ROAGENT_ELECTRON_CODEX_OK")',105000);
  const chats=await localApi("/studio/chat/conversations");
  check(chats.length===1&&chats[0].provider==="codex","Real Codex send created an invalid conversation");
  const record=await localApi("/studio/chat/conversations/"+encodeURIComponent(chats[0].id));
  const untilCompleted=Date.now()+20000;
  let turn=record.turns[0];
  while(turn?.status!=="completed" && Date.now()<untilCompleted) {
    await delay(250);
    const current=await localApi("/studio/chat/conversations/"+encodeURIComponent(chats[0].id));
    turn=current.turns[0];
    if(turn?.status==="failed"||turn?.status==="unknown")
      throw Error("Real Codex Turn ended without verified answer: "+turn.status+" "+turn.error_code);
  }
  check(turn?.status==="completed","Codex never reported verified terminal completion");
  check(turn.reply.includes(marker),"Codex durable reply did not contain expected text");
  const events=await localApi("/studio/chat/conversations/"+encodeURIComponent(chats[0].id)+"/events");
  check(events.some(e=>e.kind==="delta")&&events.some(e=>e.kind==="completed"),
    "Codex streaming and final event receipts incomplete");
  console.log("REAL_ELECTRON_CODEX_REPLY_CONFIRMED",{
    elapsedSeconds:Math.round((Date.now()-start)/1000),deltaEvents:events.filter(x=>x.kind==="delta").length,
    textLength:turn.reply.length,
  });
  await screenshot("C02-native-codex-live-reply.png");
  const previous=await evaluate("performance.timeOrigin");
  await rpc("Page.reload",{ignoreCache:true});
  await until('performance.timeOrigin!=='+previous+
    ' && document.querySelector(".studio-chat-reply")?.textContent?.includes("ROAGENT_ELECTRON_CODEX_OK")',38000);
  check((await localApi("/events")).length===0,
    "Normal Codex Chat should never mutate Runtime Task ledger");
  console.log("REAL_ELECTRON_CODEX_CHAT_RELOAD=PASS");
  await screenshot("C03-native-codex-after-reload.png");
  check(exceptions===0,"Electron renderer exceptions="+exceptions);
  console.log("REAL_ELECTRON_CODEX_CHAT_SEND=PASS");
}

async function verifyOrcaWorkerLifecyclePanel(){
  // The old worker management panel is intentionally no longer user-facing.
  await click('button[aria-label="打开设置"]');
  await until('document.querySelector("dialog.studio-settings-modal")?.open===true');
  await click('.studio-settings-compact-footer button');
  await until('Boolean(document.querySelector(".observation-console"))',14000);
  check(await evaluate('!document.querySelector(".workbench-worker-lifecycle,.mission-shell")'),
    "Obsolete worker controls must not leak into the three-panel observer");
  check(await evaluate('document.querySelectorAll(".observation-tabs button").length===3'),
    "All three observer panels must be visible");
  console.log("LEGACY_WORKER_PANEL_ABSENT_FROM_OBSERVATION=PASS");
}
async function verifyCalligraphicElectron(){
  await click(".studio-mode-switch button:first-child");
  await until('Boolean(document.querySelector(".studio-chat-greeting .ro-watercolor-mark"))',18000);
  const measured = await evaluate('(()=>{const icon=document.querySelector(".studio-chat-greeting .ro-watercolor-mark");const heading=document.querySelector(".studio-chat-greeting h1");return {strokeStyle:icon?.dataset.strokeStyle,pressureRibbons:icon?.querySelectorAll(".ro-ink-ribbon").length,hairlines:icon?.querySelectorAll(".ro-ink-hairlines path").length,calligraphy:getComputedStyle(heading).fontFamily,body:getComputedStyle(document.querySelector(".studio-shell")).fontFamily,overflow:document.documentElement.scrollWidth>document.documentElement.clientWidth}})()');
  check(measured.strokeStyle==="tapered-calligraphy"&&measured.pressureRibbons===3
    &&measured.hairlines>=3,"Electron is not showing the calligraphic ink mark");
  check(measured.calligraphy.includes("KaiTi")&&measured.body.includes("DM Sans Variable"),
    "Calligraphic Chinese typeface and normal text must remain separate");
  check(!measured.overflow,"Electron welcome UI overflow");
  const ledgerBefore = (await localApi("/events")).length;
  const initialTheme=await evaluate('document.documentElement.dataset.roTheme');
  const initialBackground=await evaluate('getComputedStyle(document.querySelector(".studio-shell")).backgroundColor');
  await screenshot("V01-calligraphic-electron-light.png");
  await click('button[aria-label="切换深色或浅色主题"]');
  await until('document.documentElement.dataset.roTheme!=='+JSON.stringify(initialTheme));
  const darkBackground=await evaluate('getComputedStyle(document.querySelector(".studio-shell")).backgroundColor');
  check(initialBackground!==darkBackground,"Theme switch did not change the Electron background");
  check(!(await evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')),
    "Dark theme increased horizontal overflow");
  await screenshot("V02-calligraphic-electron-dark.png");
  await click('button[aria-label="切换深色或浅色主题"]');
  await until('document.documentElement.dataset.roTheme==='+JSON.stringify(initialTheme));
  check((await localApi("/events")).length===ledgerBefore,
    "Presentation-only visual QA altered Runtime Task events");
  check(exceptions===0,"Electron renderer raised a visual runtime exception");
  console.log("ELECTRON_CALLIGRAPHY_VISUAL=PASS",JSON.stringify(measured));
}

async function verifyWorkTerminalFailureAndRecovery(){
  await click(".studio-mode-switch button:last-child");
  await until('Boolean(document.querySelector(".orca-terminal-workspace"))',18000);
  await until('document.querySelector("button[aria-label=\\"新建终端\\"]")?.disabled===false',9000);
  const started=Date.now();
  const inventory=await localApi("/integrations/local-git");
  const inventoryMs=Date.now()-started;
  check(inventory.available && inventory.worktrees?.length>0,
    "Verified local root missing while Orca is offline");
  check(inventory.reason==="source_root_verified_without_git_cli",
    "Work root still depends on launching external Git");
  check(inventoryMs<2500,"Local workspace inventory still blocks Work");
  const priorEvents=(await localApi("/events")).length;
  check((await localApi("/studio/terminals")).length===0,
    "Disposable Electron backend should start without PTYs");
  // Trigger one synthetic HTTP rejection inside this isolated renderer only.
  const patched=await evaluate('(()=>{const real=window.fetch.bind(window);let once=false;window.fetch=(req,opts={})=>{const url=typeof req==="string"?req:req?.url||"";if(!once&&url==="/studio/terminals"&&opts.method==="POST"){once=true;window.fetch=real;return Promise.resolve(new Response(JSON.stringify({detail:"QA_TERMINAL_CREATE_REJECTED"}),{status:409,headers:{"Content-Type":"application/json"}}));}return real(req,opts);};return true})()');
  check(patched,"Could not inject isolated test failure");
  await click('button[aria-label="新建终端"]');
  await until('document.querySelector(".orca-terminal-error")?.textContent?.includes("QA_TERMINAL_CREATE_REJECTED")',10000);
  const position=await evaluate('(()=>{const e=document.querySelector(".orca-terminal-error");const r=e.getBoundingClientRect();return {top:r.top,bottom:r.bottom,width:r.width,role:e.getAttribute("role"),display:getComputedStyle(e).display}})()');
  const height=await evaluate("innerHeight");
  check(position.width>50&&position.top>=0&&position.bottom<=height
    &&position.role==="alert"&&position.display!=="none",
    "Work failure banner is invisible");
  check((await localApi("/studio/terminals")).length===0,
    "Rejected request created an unexpected PTY");
  await screenshot("W01-new-terminal-error-visible.png");
  // Explicit second click must create a REAL WinPTY, with command evidence.
  await click('button[aria-label="新建终端"]');
  await until('Boolean(document.querySelector(".orca-terminal-tab button[role=\\"tab\\"]"))',18000);
  const actual=await localApi("/studio/terminals");
  check(actual.length===1&&actual[0].running&&actual[0].preset==="powershell",
    "Work button failed to create the owned PowerShell terminal");
  terminal=actual[0].terminal_id;
  await waitForPowerShellReady(terminal,24000);
  await localApi("/studio/terminals/"+terminal+"/input","POST",{
    data:"Write-Output 'ROAGENT_WORK_OPEN_PASS'\r",
  });
  const outputLength=await observedGate(terminal,"ROAGENT_WORK_OPEN",28000);
  check(outputLength>0,"New PowerShell did not execute the requested command");
  check(!(await evaluate('Boolean(document.querySelector(".orca-terminal-error"))')),
    "Error banner remained after successful retry");
  await screenshot("W02-new-terminal-real-pty-works.png");
  await localApi("/studio/terminals/"+terminal,"DELETE");
  terminal=null;
  check((await localApi("/studio/terminals")).length===0,
    "Test terminal was not closed");
  check((await localApi("/events")).length===priorEvents,
    "Work terminal opening changed Runtime Task events");
  console.log("WORK_TERMINAL_OPEN_RECOVER=PASS",JSON.stringify({
    inventoryMilliseconds:inventoryMs,errorVisible:true,ptyOutputCharacters:outputLength,
  }));
}
async function verifySettingsNavigation(){
  const priorEvents=(await localApi("/events")).length;
  const originalConfig=await localApi("/studio/chat/config");
  const relevantConfig=(v)=>({
    model:v.model,base_url:v.base_url,api_protocol:v.api_protocol,
    api_key_configured:v.api_key_configured,api_key_source:v.api_key_source,
  });
  await click(".studio-mode-switch button:last-child");
  await until('document.querySelector("button[aria-label=新建终端]")?.disabled===false',16000);
  await click('button[aria-label="新建终端"]');
  await until('Boolean(document.querySelector(".orca-terminal-tab button[role=tab]"))',17000);
  const beforeSessions=await localApi("/studio/terminals");
  check(beforeSessions.length===1 && beforeSessions[0].running,
    "Settings should be tested while one real owned Work PTY is active");
  terminal=beforeSessions[0].terminal_id;
  const priorTerminals=beforeSessions.length;
  await until('[...document.querySelectorAll(".studio-tree-item")].some(x=>x.title?.toLowerCase().includes("roagent"))',13000);
  const selectedRoot = await evaluate('(()=>{const e=[...document.querySelectorAll(".studio-tree-item")].find(x=>x.title?.toLowerCase().includes("roagent"));if(!e)return false;e.click();return true})()');
  check(selectedRoot,"Could not explicitly select the verified local root before Settings");
  await until('document.querySelector(".studio-tree-item.active")?.title?.toLowerCase().includes("roagent")',10000);
  await click('button[aria-label="打开设置"]');
  await until('document.querySelector("dialog.studio-settings-modal")?.open===true',9000);
  const current = await evaluate('(()=>({items:[...document.querySelectorAll(".studio-settings-compact-body strong, .studio-settings-compact-link span")].map(e=>e.textContent.trim()),visible:document.querySelector(".studio-settings-modal")?.innerText}))()');
  check(JSON.stringify(current.items)===JSON.stringify(["外观","模型与账户"]),
    "Settings should expose only appearance and model/account controls");
  check(!/Orca|Runtime|工作树|权限|沙盒|DPAPI|OMP/.test(current.visible),
    "Technical implementation notes must not appear in normal Settings");
  const compactHeight=await evaluate('document.querySelector(".studio-settings-compact")?.getBoundingClientRect().height');
  check(compactHeight>170&&compactHeight<310,
    "Ordinary Settings must not fill the Electron window with empty space");
  check(await evaluate('(()=>{const e=document.querySelector(".studio-settings-compact-body");return e.scrollHeight<=e.clientHeight})()'),
    "Ordinary Settings must not show an unnecessary body scrollbar");
  check(await evaluate('document.querySelectorAll(".studio-settings-row-label > svg").length===2'),
    "Both ordinary Settings rows must share the same quiet icon alignment");
  await screenshot("S01-settings-minimal.png");
  // Prevent a regression where the global brand button:hover selector paints
  // the entire Models & Accounts row as a solid violet primary action.
  const assertSoftHover=async(selector,tokenName)=>{
    await hover(selector);
    const colors=await evaluate('(()=>{'+
      'const e=document.querySelector('+JSON.stringify(selector)+');'+
      'const raw=getComputedStyle(document.documentElement).getPropertyValue('+JSON.stringify(tokenName)+').trim();'+
      'const expected="rgb("+raw.slice(1).match(/../g).map(s=>parseInt(s,16)).join(", ")+")";'+
      'return {actual:getComputedStyle(e).backgroundColor,expected};})()');
    check(colors.actual===colors.expected,
      "Settings hover must use a neutral semantic surface, not the global brand fill: "+
      selector+" "+JSON.stringify(colors));
  };
  await assertSoftHover(".studio-settings-compact-link","--ro-surface-muted");
  await screenshot("S01b-settings-soft-hover.png");
  await assertSoftHover(".studio-settings-appearance button:not(.selected)","--ro-hover");
  const startingAppearance=await evaluate('document.documentElement.dataset.roTheme');
  const requested=startingAppearance==="dark"?"light":"dark";
  await click('.studio-settings-appearance button:nth-child('+(requested==="light"?1:2)+')');
  await until('document.documentElement.dataset.roTheme==='+JSON.stringify(requested));
  await assertSoftHover(".studio-settings-compact-link","--ro-surface-muted");
  await assertSoftHover(".studio-settings-appearance button:not(.selected)","--ro-hover");
  await screenshot("S01c-settings-alternate-theme.png");
  check(await evaluate('document.querySelector(".studio-settings-appearance button.selected")?.getAttribute("aria-pressed")==="true"'),
    "Appearance selection must keep visual and accessible pressed state aligned");
  await click('.studio-settings-appearance button:nth-child('+(startingAppearance==="light"?1:2)+')');
  await until('document.documentElement.dataset.roTheme==='+JSON.stringify(startingAppearance));
  check(Boolean(await evaluate('document.querySelector(".studio-settings-compact-footer button")?.textContent?.includes("观察台")')),
    "Observation console must remain accessible but not a main Settings category");
  await click('.studio-settings-compact-link');
  await until('document.querySelector("dialog.studio-provider-dialog")?.open===true',13000);
  check(!(await evaluate('Boolean(document.querySelector("dialog.studio-settings-modal"))')),
    "Main settings must close before account management");
  const providerHeight=await evaluate('document.querySelector(".studio-provider-dialog")?.getBoundingClientRect().height');
  check(providerHeight>350&&providerHeight<620,
    "Model Settings must fit the Electron viewport while reserving a scrolling body");
  const tabs=await evaluate('[...document.querySelectorAll(".studio-provider-nav > button")].map(x=>x.textContent?.trim())');
  check(JSON.stringify(tabs)===JSON.stringify(["Codex","API Key"]),
    "Account management must have only Codex and API Key tabs");
  await click('.studio-provider-nav button:first-child');
  await until('document.querySelector(".studio-provider-page-header h2")?.textContent==="Codex"');
  check(Boolean(await evaluate('Boolean(document.querySelector("button[aria-label=\\"刷新 ChatGPT 登录状态\\"]"))')),
    "Codex account refresh missing");
  check(Boolean(await evaluate('Boolean(document.querySelector("select[aria-label=\\"Codex Chat 模型\\"]"))')),
    "Codex model must remain on its account page");
  await screenshot("S02-settings-codex-minimal.png");
  await click('.studio-provider-nav button:nth-child(2)');
  await until('document.querySelector(".studio-provider-page-header h2")?.textContent==="API"');
  const advanced=await evaluate('(()=>({open:document.querySelector(".studio-provider-detail")?.open,secret:document.querySelector("input[aria-label=\\"Chat API Key\\"]")?.type,base:document.querySelector("input[aria-label=\\"Chat API 路由地址\\"]")?.value}))()');
  check(advanced.open===false && advanced.secret==="password" && Boolean(advanced.base),
    "Advanced connection options must be collapsed and API Key masked");
  check(Boolean(await evaluate('document.querySelector(".studio-provider-save")?.getBoundingClientRect().height>30')),
    "Save must be present in the fixed Settings footer");
  const copy=await evaluate('document.querySelector("dialog.studio-provider-dialog")?.innerText||""');
  check(!/OMP|DPAPI|RPC|受控只读沙盒/.test(copy),
    "Internal policies must remain in agent documentation, not Settings");
  await screenshot("S03-settings-api-minimal.png");
  await click('.studio-provider-detail summary');
  await until('document.querySelector(".studio-provider-detail")?.open===true');
  check(Boolean(await evaluate('Boolean(document.querySelector("select[aria-label=\\"Chat API 协议\\"]"))')),
    "Advanced route controls must remain available on explicit request");
  await screenshot("S04-settings-api-expanded.png");
  await click('button[aria-label="关闭模型设置"]');
  await until('Boolean(document.querySelector(".orca-terminal-workspace"))',15000);
  check(!(await evaluate('Boolean(document.querySelector("dialog[open]"))')),
    "Nested Settings dialogs did not close cleanly");
  await click(".studio-mode-switch button:first-child");
  await until('Boolean(document.querySelector(".studio-chat-header"))',11000);
  check(!(await evaluate('Boolean(document.querySelector("dialog.studio-provider-dialog"))')),
    "A dismissed settings request reopened by itself after returning to Chat");
  await click('button[aria-label="模型与账户设置"]');
  await until('document.querySelector("dialog.studio-provider-dialog")?.open===true',10000);
  await rpc("Input.dispatchKeyEvent",{type:"keyDown",key:"Escape",code:"Escape",windowsVirtualKeyCode:27});
  await rpc("Input.dispatchKeyEvent",{type:"keyUp",key:"Escape",code:"Escape",windowsVirtualKeyCode:27});
  await until('!document.querySelector("dialog.studio-provider-dialog")',10000);
  await click(".studio-mode-switch button:last-child");
  await until('Boolean(document.querySelector(".orca-terminal-workspace"))',10000);
  const afterSessions=await localApi("/studio/terminals");
  check(afterSessions.length===priorTerminals &&
    afterSessions[0].terminal_id===terminal && afterSessions[0].running,
    "Settings silently created, replaced, or killed the owned Work PTY");
  const finalConfig=await localApi("/studio/chat/config");
  check(JSON.stringify(relevantConfig(originalConfig))===JSON.stringify(relevantConfig(finalConfig)),
    "Settings navigation changed saved API configuration without Save");
  check((await localApi("/events")).length===priorEvents,
    "Settings navigation mutated Runtime Task history");
  await click('.studio-sidebar-foot button');
  await until('document.querySelector("dialog.studio-settings-modal")?.open===true',9000);
  await rpc("Emulation.setDeviceMetricsOverride",{
    width:320,height:420,deviceScaleFactor:1,mobile:false,
  });
  const compactMobile=await evaluate('(()=>{const q=s=>document.querySelector(s)?.getBoundingClientRect();'+
    'const d=q(".studio-settings-compact");const appearance=q(".studio-settings-appearance");'+
    'const footer=q(".studio-settings-compact-footer");const body=document.querySelector(".studio-settings-compact-body");'+
    'return {left:d.left,right:d.right,footerBottom:footer.bottom,'+
    'appearanceRight:appearance.right,phantomScroll:body.scrollHeight>body.clientHeight,'+
    'overflow:document.documentElement.scrollWidth>innerWidth}})()');
  check(compactMobile.left>=0&&compactMobile.right<=320&&
    compactMobile.appearanceRight<=compactMobile.right&&compactMobile.footerBottom<=420&&
    !compactMobile.overflow&&!compactMobile.phantomScroll,
    "320px Settings must fit without phantom scroll "+JSON.stringify(compactMobile));
  await screenshot("S05-settings-mobile-refined.png");
  await click('button[aria-label="关闭设置"]');
  await rpc("Emulation.clearDeviceMetricsOverride");
  await until('!document.querySelector("dialog.studio-settings-modal")',9000);
  await localApi("/studio/terminals/"+terminal,"DELETE");
  terminal=null;
  check((await localApi("/studio/terminals")).length===0,
    "Test PTY did not release after Settings lifecycle acceptance");
  check(exceptions===0,"Electron Settings renderer exceptions="+exceptions);
  console.log("SETTINGS_HIERARCHY_AND_SAFE_NAVIGATION=PASS",JSON.stringify({
    groups:tabs.length,appearanceRestored:true,apiKeyMasked:true,
    advancedInitiallyCollapsed:true,returnedToWork:true,
  }));
}


async function verifySettingsScrollGeometry(){
  const beforeEvents=(await localApi("/events")).length;
  const beforeConfig=await localApi("/studio/chat/config");
  await rpc("Emulation.setDeviceMetricsOverride",{
    width:990,height:540,deviceScaleFactor:1,mobile:false,
  });
  await click('button[aria-label="打开设置"]');
  await until('document.querySelector("dialog.studio-settings-modal")?.open===true',10000);
  await click('.studio-settings-compact-link');
  await until('document.querySelector("dialog.studio-provider-dialog")?.open===true',10000);
  await click('.studio-provider-nav button:nth-child(2)');
  await click('.studio-provider-detail summary');
  await until('document.querySelector(".studio-provider-detail")?.open===true',9000);
  const metricsExpr=[
    '(()=>{',
    'const q=s=>document.querySelector(s);',
    'const dialog=q("dialog.studio-provider-dialog");',
    'const body=q("[data-settings-scroll-viewport]");',
    'const header=q(".studio-provider-page-header");',
    'const footer=q(".studio-provider-footer");',
    'const save=q(".studio-provider-save");',
    'const last=q("select[aria-label=\\\"Chat API 协议\\\"]");',
    'const rect=e=>{const r=e?.getBoundingClientRect();return r?{top:r.top,bottom:r.bottom,height:r.height}:null};',
    'return {viewport:innerHeight,dialog:rect(dialog),body:rect(body),header:rect(header),footer:rect(footer),save:rect(save),last:rect(last),',
    'scrollHeight:body?.scrollHeight,clientHeight:body?.clientHeight,scrollTop:body?.scrollTop,',
    'overflowY:getComputedStyle(body).overflowY,gutter:getComputedStyle(body).scrollbarGutter,',
    'visibleScrollbar:getComputedStyle(body,"::-webkit-scrollbar").width};',
    '})()',
  ].join('');
  const before=await evaluate(metricsExpr);
  console.log("SETTINGS_SCROLL_AFTER_REBUILD",JSON.stringify(before));
  check(before.scrollHeight>before.clientHeight+60,
    "Advanced connection content must actually overflow the viewport at 540px");
  check(before.overflowY==="scroll" && before.gutter.includes("stable"),
    "A dedicated native scroll viewport with reserved scrollbar width is required");
  check(before.visibleScrollbar!=="0px" && before.visibleScrollbar!=="none",
    "The model settings scrollbar must be visible, not just programmatically scrollable");
  check(before.header.bottom<=before.body.top+1 && before.footer.top>=before.body.bottom-1,
    "Header, body and footer must be distinct non-overlapping rows");
  check(before.save.bottom<=before.dialog.bottom-7 && before.save.top>=before.footer.top,
    "Save must be visible before scrolling");
  await screenshot("U02-settings-540-top.png");
  const scrolled=await evaluate('(()=>{const v=document.querySelector("[data-settings-scroll-viewport]");v.scrollTop=v.scrollHeight;return {top:v.scrollTop,max:v.scrollHeight-v.clientHeight}})()');
  check(scrolled.top>50 && scrolled.top>=scrolled.max-2,
    "Scroll viewport does not reach the end of advanced settings");
  const after=await evaluate(metricsExpr);
  check(after.last.top>=after.body.top && after.last.bottom<=after.body.bottom+2,
    "Bottom protocol selector is still clipped after reaching the scroll end");
  check(Math.abs(after.save.top-before.save.top)<2 && Math.abs(after.header.top-before.header.top)<2,
    "Header or Save button moved while scrolling the middle region");
  await screenshot("U03-settings-540-bottom.png");

  // Keyboard: focus native viewport and PageDown instead of relying on a mouse.
  await evaluate('(()=>{const v=document.querySelector("[data-settings-scroll-viewport]");v.scrollTop=0;v.focus();return true})()');
  await rpc("Input.dispatchKeyEvent",{type:"keyDown",key:"PageDown",code:"PageDown",windowsVirtualKeyCode:34});
  await rpc("Input.dispatchKeyEvent",{type:"keyUp",key:"PageDown",code:"PageDown",windowsVirtualKeyCode:34});
  await delay(380);
  const keyboardTop=await evaluate('document.querySelector("[data-settings-scroll-viewport]").scrollTop');
  check(keyboardTop>5,"Keyboard PageDown did not scroll advanced fields");

  // Narrow/short screen: footer remains available and the bottom form stays reachable.
  await rpc("Emulation.setDeviceMetricsOverride",{
    width:390,height:480,deviceScaleFactor:1,mobile:true,
  });
  await delay(280);
  const small=await evaluate(metricsExpr);
  check(small.scrollHeight>small.clientHeight+60 &&
    small.save.bottom<=small.dialog.bottom-5 && small.header.top>=small.dialog.top,
    "A short 390x480 viewport hides controls or disables scrolling");
  const narrowOverflow=await evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth');
  check(!narrowOverflow,"Settings causes horizontal page overflow at 390px");
  await screenshot("U04-settings-mobile-top.png");
  await evaluate('(()=>{const v=document.querySelector("[data-settings-scroll-viewport]");v.scrollTop=v.scrollHeight;return true})()');
  const mobileBottom=await evaluate(metricsExpr);
  check(mobileBottom.last.bottom<=mobileBottom.body.bottom+2 &&
    mobileBottom.last.top>=mobileBottom.body.top,
    "The last protocol control is not reachable on a short mobile screen");
  check(Math.abs(mobileBottom.save.top-small.save.top)<2,
    "Save must stay fixed on mobile while the form scrolls");
  await screenshot("U05-settings-mobile-bottom.png");
  // The controls must stay reachable at the shortest supported compact size.
  await rpc("Emulation.setDeviceMetricsOverride",{
    width:320,height:420,deviceScaleFactor:1,mobile:true,
  });
  await delay(230);
  await evaluate('(()=>{const v=document.querySelector("[data-settings-scroll-viewport]");v.scrollTop=v.scrollHeight;return true})()');
  const compact=await evaluate(metricsExpr);
  check(compact.last.top>=compact.body.top &&
    compact.last.bottom<=compact.body.bottom+2 &&
    compact.save.bottom<=compact.dialog.bottom-3 &&
    !(await evaluate('document.documentElement.scrollWidth>document.documentElement.clientWidth')),
    "At 320x420 the last connection field and Save button must be reachable");
  await screenshot("U06-settings-320-bottom.png");

  const beforeSave=await localApi("/studio/chat/config");
  check(JSON.stringify(beforeConfig)===JSON.stringify(beforeSave),
    "Browsing advanced settings must not write the saved API configuration");
  // Explicit Save is a real API PATCH in this disposable test profile; the
  // fixed footer must keep the success response and button in view.
  await click(".studio-provider-save");
  await until('document.querySelector(".studio-provider-footer-status")?.textContent?.includes("已保存在本机")',13000);
  const afterSave=await evaluate(metricsExpr);
  check(afterSave.save.bottom<=afterSave.dialog.bottom-3,
    "Save result pushed the footer out of view");
  const configAfter=await localApi("/studio/chat/config");
  check(JSON.stringify(beforeConfig)===JSON.stringify(configAfter),
    "Saving unchanged fields must not alter the API configuration");
  await screenshot("U07-settings-save-visible.png");
  await click('button[aria-label="关闭模型设置"]');
  check((await localApi("/events")).length===beforeEvents,
    "Settings and explicit Save must not mutate Runtime Tasks");
  check(exceptions===0,"Settings scroll renderer errors="+exceptions);
  console.log("SETTINGS_SCROLL_VISIBLE_AND_ALL_FIELDS_REACHABLE=PASS",JSON.stringify({
    scrollbarWidth:before.visibleScrollbar,scrollDistance:scrolled.top,keyboardTop,
    shortViewport:small.viewport,fixedSave:true,configUnchanged:true,
  }));
}

async function verifyAdvancedConsoleLayout(){
  // Isolated disposable database: no paid model calls or real user task.
  const beforeEvents=(await localApi("/events")).length;
  const beforeConfig=await localApi("/studio/chat/config");
  const beforeTerminals=await localApi("/studio/terminals");
  await click('button[aria-label="打开设置"]');
  await until('document.querySelector("dialog.studio-settings-modal")?.open===true');
  check(await evaluate('document.querySelector(".studio-settings-compact-footer button")?.textContent?.includes("观察台")'),
    "Settings must call the observation surface by its user-facing name");
  await click('.studio-settings-compact-footer button');
  await until('Boolean(document.querySelector(".observation-console"))',13000);
  await until('document.querySelector(".observation-updated")?.textContent?.includes("上次检查")',14000);
  const tabs=await evaluate('[...document.querySelectorAll(".observation-tabs button")].map(e=>e.querySelector("span")?.firstChild?.textContent)');
  check(JSON.stringify(tabs)===JSON.stringify(["时间线","事实","图谱"]),
    "Observation UI must contain exactly three understandable sections: "+JSON.stringify(tabs));
  check(await evaluate('!document.querySelector(".mission-nav,.console-inspector-dialog,.workbench-workspace")'),
    "Seven legacy operations and developer inspectors must not appear");
  check(await evaluate('document.querySelector(".observation-empty")?.textContent.includes("没有观察到")'),
    "Empty history must not pretend a task was executed");
  await screenshot("O00-observation-empty.png");

  for(const name of ["事实","图谱"]){
    await click('.observation-tabs button:nth-child('+(name==="事实"?2:3)+')');
    check(await evaluate('Boolean(document.querySelector(".observation-empty"))'),
      "Empty "+name+" should stay honest");
  }

  // The goal mutation below is ONLY a disposable Runtime fixture, not the
  // user-requested real task execution.
  const created=await localApi("/goals","POST",{
    title:"Disposable observation UI fixture",
    acceptance_criteria:"One recorded goal event, no task execution",
  });
  check(created?.result?.goal_id,"Could not create test-only Runtime goal event");
  check((await localApi("/events")).length===beforeEvents+1,
    "Isolated goal must produce exactly one new Runtime event");
  await click('.observation-tabs button:first-child');
  // Automatic read-only polling should make a new recorded event visible.
  await until('document.querySelector(".observation-timeline")?.textContent?.includes("创建了目标")',20000);
  await screenshot("O01-observation-timeline.png");
  await click('.observation-timeline-row');
  await until('document.querySelector(".observation-fact-detail")?.textContent?.includes("Runtime Core")');
  check(await evaluate('document.querySelector(".observation-fact-detail")?.textContent?.includes("任务成功")'),
    "Facts must explain that a recorded event is not a task-success claim");
  await screenshot("O02-observation-facts.png");

  const git=await localApi("/integrations/local-git");
  check(git.available&&git.repository_root,"Test Work handoff requires verified Git target");
  const handoff=await localApi("/studio/work/handoffs","POST",{
    worktree:git.repository_root,
    task_text:"Only a disposable work handoff; no terminal or model execution",
    request_id:"ui-observation-disposable-0001",
  });
  check(handoff.status==="prepared","Disposable handoff must not be executed");
  await until('document.querySelector(".observation-count")?.textContent?.includes("2 条记录")',20000);
  await until('document.querySelector("button[aria-label=\\\"刷新观察\\\"]")?.disabled===false');
  await click('button[aria-label="刷新观察"]');
  await until('document.querySelector("button[aria-label=\\\"刷新观察\\\"]")?.disabled===false');
  await click('.observation-tabs button:nth-child(3)');
  await until('document.querySelectorAll(".observation-graph-group").length===2');
  check(await evaluate('Boolean(document.querySelector(".observation-chain-nodes button.snapshot"))'),
    "Work handoff must be labeled as snapshot, not a completed execution");
  await screenshot("O03-observation-graph.png");

  await rpc("Emulation.setDeviceMetricsOverride",{
    width:390,height:640,deviceScaleFactor:1,mobile:false,
  });
  const mobile=await evaluate('(()=>({width:innerWidth,scrollWidth:document.documentElement.scrollWidth,'+
    'tabs:document.querySelectorAll(".observation-tabs button").length}))()');
  check(mobile.scrollWidth<=mobile.width&&mobile.tabs===3,
    "Observation mobile three-panel UI must fit "+JSON.stringify(mobile));
  await screenshot("O04-observation-mobile.png");
  await click('button[aria-label="返回 Studio"]');
  await until('Boolean(document.querySelector(".studio-shell"))',13000);
  await rpc("Emulation.clearDeviceMetricsOverride");
  check((await localApi("/events")).length===beforeEvents+1,
    "Only the explicit disposable goal action may write Core events");
  check((await localApi("/studio/terminals")).length===beforeTerminals.length,
    "Observation silently created or closed a terminal");
  check(JSON.stringify(await localApi("/studio/chat/config"))===JSON.stringify(beforeConfig),
    "Observation modified API settings");
  check(exceptions===0,"Observation renderer exceptions="+exceptions);
  console.log("OBSERVATION_THREE_PANELS_READ_ONLY=PASS",JSON.stringify(mobile));
}

async function verifyManualCodexContinuation(){
  // This is an isolated synthetic UNKNOWN turn. Never call a paid Provider.
  const baseline=await localApi("/events");
  const git=await localApi("/integrations/local-git");
  check(git.available && git.repository_root,"Verified test checkout required");
  const conv=await localApi("/studio/chat/conversations","POST",{
    provider:"codex",worktree:git.repository_root,
    model_provider:"codex",model_id:"gpt-5.6-luna",
    request_id:"qa-unknown-continue-test-0001",
  });
  const sqlite=new DatabaseSync(path.join(temp,"runtime-chat.sqlite3"));
  try{
    const now=new Date().toISOString();
    sqlite.prepare("INSERT INTO chat_turns "+ 
      "(id,conversation_id,request_id,text,reply,status,error_code,created_at,updated_at) "+
      "VALUES(?,?,?,?,?,?,?,?,?)").run(
        "qa-unknown-turn",conv.id,"qa-unknown-send-0001",
        "Explain safe long-turn execution","Partial answer, checkpoint one.",
        "unknown","outcome_unknown",now,now,
      );
  } finally{sqlite.close();}
  await until('[...document.querySelectorAll(".studio-tree-item")].some(x=>x.title?.toLowerCase().includes("roagent"))',13000);
  const selected=await evaluate('(()=>{const e=[...document.querySelectorAll(".studio-tree-item")].find(x=>x.title?.toLowerCase().includes("roagent"));if(!e)return false;e.click();return true})()');
  check(selected,"Could not select the verified disposable Chat root");
  await click(".studio-mode-switch button:first-child");
  await until('Boolean(document.querySelector(".studio-chat-continue"))',20000);
  check(await evaluate('document.querySelector(".studio-chat-turn-error")?.textContent?.includes("不会自动重发")'),
    "An UNKNOWN turn must still explain there is no automatic retry");
  const before=await localApi("/studio/chat/conversations/"+encodeURIComponent(conv.id));
  check(before.turns.length===1&&before.turns[0].status==="unknown",
    "Synthetic turn must remain unknown before draft action");
  check(await evaluate('document.querySelector(".studio-chat-continue")?.disabled===false'),
    "Manual continuation must be available for an unknown partial answer");
  await click(".studio-chat-continue");
  await until('document.querySelector("textarea[aria-label=\\\"对话草稿\\\"]")?.value?.includes("Partial answer, checkpoint one.")');
  const draft=await evaluate('document.querySelector("textarea[aria-label=\\\"对话草稿\\\"]")?.value');
  check(draft.includes("新请求，不是自动重试") && draft.length<12000,
    "Continuation draft must state new-request boundary and fit input limits");
  await screenshot("R01-codex-unknown-continuation-draft.png");
  const after=await localApi("/studio/chat/conversations/"+encodeURIComponent(conv.id));
  check(after.turns.length===1&&after.turns[0].status==="unknown",
    "Draft-only action must not submit or change model outcome");
  check(JSON.stringify(await localApi("/events"))===JSON.stringify(baseline),
    "Draft action mutated Runtime Task evidence");
  console.log("UNKNOWN_PARTIAL_CONTINUATION_DRAFT_ONLY=PASS");
}

async function verifyOmpNativeNoPaidUi(){
  // Isolated desktop UI, real installed OMP read-only auth/model inspection.
  // Never click Send or perform model inference.
  const beforeEvents=JSON.stringify(await localApi("/events"));
  const beforeConvs=JSON.stringify(await localApi("/studio/chat/conversations"));
  await until('[...document.querySelectorAll(".studio-tree-item")].some(x=>x.title?.toLowerCase().includes("roagent"))',18000);
  const selected=await evaluate('(()=>{const e=[...document.querySelectorAll(".studio-tree-item")].find(x=>x.title?.toLowerCase().includes("roagent"));if(!e)return false;e.click();return true})()');
  check(selected,"Verified RoAgent checkout missing from project selector");
  await click(".studio-mode-switch button:first-child");
  const selector='select[aria-label="Chat 智能体"]';
  await until('Boolean(document.querySelector('+JSON.stringify(selector)+'))');
  const hasNative=await evaluate('Boolean(document.querySelector("option[value=omp_native]"))');
  check(hasNative,"OMP Native must require explicit Chat Provider selection");
  check(await evaluate('document.querySelectorAll(".studio-chat-engine-switch > button").length===4'),
    "Native RoAgent and preserved OMP / Codex / API choices must remain reachable");
  check(await evaluate('document.querySelector(".studio-chat-engine-surface")?.dataset.chatEngine==="codex"'),
    "Existing Codex user preference must remain selected until explicit action");
  await screenshot("N03-chat-codex-engine-before-switch.png");
  await click('.studio-chat-engine-switch > button:nth-child(2)');
  await until('document.querySelector(".studio-chat-engine-surface")?.dataset.chatEngine==="omp_native"');
  await until('document.querySelector(".studio-chat-engine-copy h2")?.textContent==="OMP 原生对话"');
  await until('document.querySelector(".studio-chat-provider-state")?.textContent?.includes("OMP")',12000);
  await until('document.querySelector("select[aria-label=\\\"OMP 快速选择模型\\\"]")?.value?.length>0',52000);
  const body=await evaluate('(()=>{const e=document.querySelector(".studio-chat-engine-surface");const b=e.getBoundingClientRect();return {height:b.height,width:b.width,bg:getComputedStyle(e).backgroundColor,model:document.querySelector("select[aria-label=\\\"OMP 快速选择模型\\\"]")?.value}})()');
  check(body.height>110&&body.width>300&&Boolean(body.model),
    "Native engine must be a distinct visible surface, with a real model choice "+JSON.stringify(body));
  await screenshot("N01-omp-native-selected-no-send.png");
  await until('Boolean(document.querySelector(".studio-chat-engine-settings"))');
  await click(".studio-chat-engine-settings");
  await until('document.querySelector("dialog.studio-provider-dialog")?.open===true',16000);
  await until('Boolean(document.querySelector("select[aria-label=\\\"OMP Chat 模型\\\"]"))',18000);
  await until('document.querySelector("select[aria-label=\\\"OMP Chat 模型\\\"]")?.options.length>0',50000);
  check(await evaluate('document.querySelector(".studio-provider-page-header h2")?.textContent==="OMP Native"'),
    "OMP settings should open its own provider, not Codex or API Key");
  await screenshot("N02-omp-native-models-no-inference.png");
  await click('button[aria-label="关闭模型设置"]');
  await until('!document.querySelector("dialog.studio-provider-dialog[open]")');
  await rpc("Emulation.setDeviceMetricsOverride",{width:390,height:640,deviceScaleFactor:1,mobile:false});
  const mobile=await evaluate('(()=>({viewport:innerWidth,scrollWidth:document.documentElement.scrollWidth,cardWidth:document.querySelector(".studio-chat-engine-surface").getBoundingClientRect().width}))()');
  check(mobile.scrollWidth<=mobile.viewport,
    "OMP Chat must fit narrow window without horizontal overflow: "+JSON.stringify(mobile));
  await screenshot("N04-omp-native-chat-mobile.png");
  await rpc("Emulation.clearDeviceMetricsOverride");
  check(JSON.stringify(await localApi("/events"))===beforeEvents,
    "Opening OMP Native settings may not write Runtime events");
  check(JSON.stringify(await localApi("/studio/chat/conversations"))===beforeConvs,
    "Selecting OMP Native must not dispatch a prompt or create a conversation");

  // Inject an evidence-only FAILED receipt in the disposable Chat database.
  // This is not a real or paid OMP inference; it verifies honest UI states.
  const git=await localApi("/integrations/local-git");
  check(git.available&&git.repository_root,"Read-only verified checkout required");
  const slash=body.model.indexOf("/");
  const created=await localApi("/studio/chat/conversations","POST",{
    provider:"omp_native",worktree:git.repository_root,
    model_provider:body.model.slice(0,slash),model_id:body.model.slice(slash+1),
    request_id:"qa-native-frontend-error-0001",
  });
  const sqlite=new DatabaseSync(path.join(temp,"runtime-chat.sqlite3"));
  try{
    const now=new Date().toISOString();
    sqlite.prepare("INSERT INTO chat_turns "+
      "(id,conversation_id,request_id,text,reply,status,error_code,created_at,updated_at) "+
      "VALUES(?,?,?,?,?,?,?,?,?)").run(
        "qa-native-failed-turn",created.id,"qa-native-failed-request",
        "Synthetic UI-only failure","",
        "failed","provider_failed",now,now,
      );
  }finally{sqlite.close();}
  const previous=await evaluate("performance.timeOrigin");
  await rpc("Page.reload",{ignoreCache:true});
  await until('performance.timeOrigin!=='+previous+
    ' && Boolean(document.querySelector(".studio-shell"))',19000);
  await until('Boolean(document.querySelector(".studio-tree-item"))',20000);
  await click(".studio-tree-item");
  await click(".studio-mode-switch button:first-child");
  await until('document.querySelector(".studio-chat-engine-surface")?.dataset.chatEngine==="omp_native"',16000);
  await until('Boolean(document.querySelector('+
    JSON.stringify('select[aria-label="历史对话"] option[value="'+created.id+'"]')+'))',27000);
  await until('Boolean(document.querySelector(".studio-chat-turn-error"))',17000);
  await until('Boolean(document.querySelector(".studio-chat-engine-connection.failed"))',16000);
  check(await evaluate('document.querySelector(".studio-chat-engine-connection.failed")?.textContent?.includes("上一次模型请求失败")'),
    "Failed model inference must override previously observed credentials");
  check(await evaluate('document.querySelector(".studio-chat-turn-error")?.textContent?.includes("账户凭据")'),
    "The failure must explain that credential discovery is not inference");
  await screenshot("N05-omp-native-realistic-failed-state.png");
  const stored=await localApi("/studio/chat/conversations/"+encodeURIComponent(created.id));
  check(stored.turns.length===1&&stored.turns[0].status==="failed",
    "UI status check must not re-execute failed model turn");
  check(JSON.stringify(await localApi("/events"))===beforeEvents,
    "Viewing a model failure must never modify Core event ledger");
  console.log("OMP_NATIVE_VISIBLE_ENGINE_STATUS=PASS",JSON.stringify(body));
}

async function doTest(){
  await boot();
  if(process.env.ROAGENT_QA_OMP_NATIVE_UI==="1"){
    await verifyOmpNativeNoPaidUi();
    return;
  }
  if(process.env.ROAGENT_QA_CONTINUE_DRAFT==="1"){
    await verifyManualCodexContinuation();
    return;
  }
  if(process.env.ROAGENT_QA_ADVANCED_CONSOLE==="1"){
    await verifyAdvancedConsoleLayout();
    return;
  }
  if(process.env.ROAGENT_QA_SETTINGS_SCROLL==="1"){
    await verifySettingsScrollGeometry();
    return;
  }
  if(process.env.ROAGENT_QA_SETTINGS_CENTER==="1"){
    await verifySettingsNavigation();
    return;
  }
  if(process.env.ROAGENT_QA_WORK_TERMINAL==="1"){
    await verifyWorkTerminalFailureAndRecovery();
    return;
  }
  if(process.env.ROAGENT_QA_CALLIGRAPHY==="1"){
    await verifyCalligraphicElectron();
    return;
  }
  if(process.env.ROAGENT_QA_WORKER_PANEL==="1"){
    await verifyOrcaWorkerLifecyclePanel();
    return;
  }
  if(process.env.ROAGENT_QA_LIVE_CODEX==="1"){
    await verifyRealCodexChat();
    return;
  }
  if(process.env.ROAGENT_QA_DIALOGS_ONLY==="1"){
    await verifyDesktopDialogs();
    return;
  }
  // An earlier Runtime-only tree may render before local Git finishes.
  // This QA runs relative Python/npm gates, so explicitly select and prove
  // the source root instead of assuming the initial project matches cwd.
  const git = await localApi("/integrations/local-git");
  check(git.available && git.worktrees?.length, "Verified source Git root missing");
  const sourceRoot = git.repository_root;
  const normal = (value) => value.replace(/[\\/]+/g,"/").toLowerCase();
  await until('[...document.querySelectorAll(".studio-tree-item")].some(e=>e.title && e.title.replace(/[\\\\/]+/g,"/").toLowerCase()==='+JSON.stringify(normal(sourceRoot))+')',18000);
  const changed = await evaluate('(()=>{const e=[...document.querySelectorAll(".studio-tree-item")].find(x=>x.title && x.title.replace(/[\\\\/]+/g,"/").toLowerCase()==='+JSON.stringify(normal(sourceRoot))+');if(!e)return false;e.click();return true})()');
  check(changed,"Could not select verified source checkout in Electron sidebar");
  await until('document.querySelector(".studio-tree-item.active")?.title.replace(/[\\\\/]+/g,"/").toLowerCase()==='+JSON.stringify(normal(sourceRoot)),9000);
  console.log("WORK_GATE_SOURCE_CHECKOUT_SELECTED", sourceRoot);
  const oldEvents=(await localApi("/events")).length;
  check((await localApi("/studio/terminals")).length===0,"Disposable backend already has terminals");
  await screenshot("01-electron-native-initial.png");
  await click(".studio-mode-switch button:first-child");
  await until('Boolean(document.querySelector("textarea[aria-label=\\"对话草稿\\"]"))');
  const text="RoAgent 真实复杂任务：审计本次 Electron Chat→Work 交接生命周期；"+
    "运行 Python 多模块回归、React 生产构建、Ruff 和 git diff --check，"+
    "校验 SQLite 来源/终端身份，全部通过后在 Work 中记录人工验收。";
  await click('textarea[aria-label="对话草稿"]');
  await rpc("Input.insertText",{text});
  await delay(350);
  const chatInputState=await evaluate('(()=>({draft:document.querySelector("textarea[aria-label=\\"对话草稿\\"]")?.value?.length,disabled:document.querySelector("button[aria-label=\\"交接到 Work\\"]")?.disabled,selected:document.querySelector(".studio-tree-item.active")?.textContent,notice:document.querySelector(".studio-chat-notice")?.textContent,tokenStatus:document.querySelector(".studio-chat-provider-state")?.textContent}))()');
  console.log("CHAT_HANDOFF_INPUT_STATE",JSON.stringify(chatInputState));
  await screenshot("01b-chat-handoff-input.png");
  await until('document.querySelector("button[aria-label=\\"交接到 Work\\"]")?.disabled===false');
  await click('button[aria-label="交接到 Work"]');
  await until('document.querySelector(".studio-work-handoff-state")?.textContent?.includes("待启动")',18000);
  check((await localApi("/studio/terminals")).length===0,"Chat draft silently launched a terminal");
  const worktree=await evaluate('document.querySelector(".orca-terminal-worktree-heading small")?.textContent');
  check(normal(worktree)===normal(sourceRoot),"Chat→Work silently changed the verified target checkout");
  const list=await localApi("/studio/work/handoffs?worktree="+encodeURIComponent(worktree));
  check(list.length===1&&list[0].status==="prepared","No persisted handoff proposal");
  console.log("CHAT_WORK_HANDOFF_PREPARED",list[0].id);
  await screenshot("02-chat-work-handoff-prepared.png");
  await click('button[aria-label="创建交接终端"]');
  await until('document.querySelector(".studio-work-handoff-state")?.textContent?.includes("已关联")',22000);
  const active=await localApi("/studio/terminals");
  check(active.length===1&&active[0].running&&active[0].preset==="powershell",
    "No unique real Windows PowerShell PTY");
  terminal=active[0].terminal_id;
  check(normal(active[0].worktree)===normal(sourceRoot),"Native PTY belongs to a different worktree");
  const associated=(await localApi("/studio/work/handoffs?worktree="+encodeURIComponent(worktree)))[0];
  check(associated.terminal_id===terminal&&associated.status==="attached","Terminal identity not bound");
  console.log("REAL_WORK_WINPTY_ID",terminal,"PID",active[0].process_id);
  await screenshot("03-work-terminal-attached.png");
  await waitForPowerShellReady(terminal);
  const gates=[
    ["ROAGENT_PY","uv run pytest -q tests/test_work_handoff.py tests/test_chat_lifecycle.py tests/test_local_terminal.py",90000],
    ["ROAGENT_FRONT","npm --prefix frontend run build",90000],
    ["ROAGENT_RUFF","uv run ruff check src/roagent/work_handoffs.py src/roagent/api.py tests/test_work_handoff.py frontend/desktop/backend_host.py",65000],
    ["ROAGENT_GIT","git diff --check",30000],
  ];
  const selectedGates=process.env.ROAGENT_QA_ONLY_FIRST_GATE==="1" ? gates.slice(0,1) : gates;
  for(const [label,cmd,timeout] of selectedGates){
    console.log("WORK_GATE_BEGIN",label);
    await runGate(terminal,cmd,label,timeout);
  }
  if(process.env.ROAGENT_QA_ONLY_FIRST_GATE==="1"){
    console.log("REAL_FIRST_GATE_DIAG=PASS");
    return;
  }
  await screenshot("04-real-multistep-verification.png");
  const note="已在 Electron Work 的真实 Windows PowerShell 终端验证：Python 交接与生命周期回归、React 构建、Ruff 和 Git diff 四个检查均正常完成，且本次 Chat 交接没有产生 Runtime Task 执行；这是人工审查记录，不是 Task SUCCEEDED。";
  await click('button[aria-label="记录 Work 验收"]');
  await until('Boolean(document.querySelector("textarea[aria-label=\\"Work 验收说明\\"]"))',9000);
  await click('textarea[aria-label="Work 验收说明"]');
  await rpc("Input.insertText",{text:note});
  await until('document.querySelector("button[aria-label=\\"提交 Work 验收\\"]")?.disabled===false',9000);
  await screenshot("04b-work-review-editor.png");
  await click('button[aria-label="提交 Work 验收"]');
  await until('document.querySelector(".studio-work-handoff")?.textContent?.includes("已记录人工验收")',12000);
  const final=(await localApi("/studio/work/handoffs?worktree="+encodeURIComponent(worktree)))[0];
  check(final.status==="reviewed"&&final.terminal_id===terminal&&final.review_note===note
    &&final.output_sha256?.length===64,"Incomplete durable review receipt");
  console.log("WORK_TERMINAL_REVIEW_RECEIPT",final.output_sha256.slice(0,18));
  await screenshot("05-work-reviewed.png");
  const previous=await evaluate("performance.timeOrigin");
  await rpc("Page.reload",{ignoreCache:true});
  await until('performance.timeOrigin!=='+previous+
    '&&document.querySelector(".studio-work-handoff")?.textContent?.includes("已记录人工验收")',30000);
  check((await localApi("/studio/terminals")).some(x=>x.terminal_id===terminal),
    "Electron reload killed its own ongoing PTY");
  check((await localApi("/events")).length===oldEvents,"Chat->Work illegally touched Runtime Task ledger");
  console.log("RELOAD_RESTORES_REVIEWED_WORK_AND_SAME_PTY=true");
  await screenshot("06-review-restored.png");
  await localApi("/studio/terminals/"+terminal,"DELETE");
  terminal=null;
  check((await localApi("/studio/terminals")).length===0,"Owned PowerShell close unverified");
  console.log("OWNED_PTY_CLOSED=true");
  check(exceptions===0,"Electron renderer uncaught exceptions="+exceptions);
  console.log("ELECTRON_CHAT_WORK_REAL_TASK=PASS");
}
async function cleanup(){
  if(terminal&&token&&origin){
    await localApi("/studio/terminals/"+terminal,"DELETE").catch(()=>{});
  }
  try{if(ws){await rpc("Browser.close",{},4000).catch(()=>{});ws.close();}}catch{}
  if(appProc&&appProc.exitCode===null){
    await Promise.race([new Promise(r=>appProc.once("exit",r)),delay(10000)]);
    if(appProc.exitCode===null)appProc.kill();
  }
  await delay(900);
  const closed=origin?!await query(origin+"/health"):true;
  console.log("ELECTRON_UI_ORIGIN_CLOSED",closed);
  try{fs.rmSync(temp,{recursive:true,force:true,maxRetries:6,retryDelay:160});}catch{}
}
doTest().catch(e=>{
  console.error("ELECTRON_CHAT_WORK_REAL_TASK=FAIL",String(e.stack||e).slice(0,2500));
  process.exitCode=1;
}).finally(cleanup);
