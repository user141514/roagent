/* Isolated RoAgent Studio browser acceptance.
 * No login writes. Tests the Codex App Server with an isolated mock.
 */
const fs=require("node:fs"), path=require("node:path"), os=require("node:os");
const {spawn}=require("node:child_process");
const root=path.resolve(__dirname,"..");
const sending=process.env.ROAGENT_QA_SYNTHETIC_CODEX_SEND==="1";
const synthetic=process.env.ROAGENT_QA_SYNTHETIC_CODEX_STOP==="1" || sending;
const screenshots=process.env.ROAGENT_QA_EVIDENCE_DIR||path.join(os.tmpdir(),"roagent-codex-qa");
const chromeExe="C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe";
const profile=fs.mkdtempSync(path.join(os.tmpdir(),"roagent-codex-browser-"));
fs.mkdirSync(screenshots,{recursive:true});
let browser,socket,seq=0,exceptions=0;
const children=[],pending=new Map(),sleep=ms=>new Promise(r=>setTimeout(r,ms));
const assert=(ok,msg)=>{if(!ok)throw new Error(msg)};
async function ready(url){
 try {return (await fetch(url,{signal:AbortSignal.timeout(1500)})).ok;} catch{return false;}
}
async function waitReady(url){
 for(let i=0;i<150;i++){if(await ready(url))return;await sleep(200);}
 throw new Error("Local server not ready: "+url);
}
function start(file,args,env={}){
 const p=spawn(file,args,{cwd:root,stdio:"ignore",windowsHide:true,
   env:{...process.env,...env}});
 children.push(p);
}
async function cdp(method,params={}){
 const id=++seq; return new Promise((resolve,reject)=>{
   const timer=setTimeout(()=>{pending.delete(id);reject(new Error("CDP timeout: "+method));},method==="Page.captureScreenshot"?30000:15000);
   pending.set(id,{resolve,reject,timer});
   socket.send(JSON.stringify({id,method,params}));
 });
}
async function js(expr){
 const r=await cdp("Runtime.evaluate",{expression:expr,returnByValue:true,awaitPromise:true});
 if(r.exceptionDetails)throw new Error("Browser JS failed: "+expr.slice(0,65));
 return r.result?.value;
}
async function wait(expr,maxMs=28000){
 const end=Date.now()+maxMs;
 while(Date.now()<end){if(await js(expr))return;await sleep(180);}
 throw new Error("UI condition timed out: "+expr.slice(0,140));
}
async function click(selector){
 const r=await js('(()=>{const e=document.querySelector('+JSON.stringify(selector)+');if(!e)return null;e.scrollIntoView({block:"center"});const b=e.getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2,w:b.width,h:b.height}})()');
 assert(r?.w>0&&r?.h>0,"Cannot click "+selector);
 for(const kind of ["mouseMoved","mousePressed","mouseReleased"]){
   await cdp("Input.dispatchMouseEvent",{type:kind,x:r.x,y:r.y,button:kind==="mouseMoved"?"none":"left",clickCount:1});
 }
 await sleep(130);
}
async function choose(selector,value){
 const changed=await js('(()=>{const e=document.querySelector('+JSON.stringify(selector)+');if(!e||![...e.options].some(o=>o.value==='+JSON.stringify(value)+'))return false;e.value='+JSON.stringify(value)+';e.dispatchEvent(new Event("change",{bubbles:true}));return true})()');
 assert(changed,"Missing option "+selector+" -> "+value);await sleep(110);
}
async function capture(file){
 await sleep(200);
 const pic=await cdp("Page.captureScreenshot",{format:"png",captureBeyondViewport:false});
 const output=path.join(screenshots,file);
 fs.writeFileSync(output,Buffer.from(pic.data,"base64"));
 console.log("SCREENSHOT="+output+" bytes="+fs.statSync(output).size);
}
async function browserStart(){
 browser=spawn(chromeExe,["--headless=new","--disable-gpu","--disable-extensions",
   "--no-first-run","--no-default-browser-check","--no-proxy-server",
   "--remote-debugging-port=0","--user-data-dir="+profile,
   "--window-size=1440,900","about:blank"],{stdio:"ignore",windowsHide:true});
 const portFile=path.join(profile,"DevToolsActivePort");let port;
 for(let i=0;i<100;i++){
   if(fs.existsSync(portFile)){port=Number(fs.readFileSync(portFile,"utf8").trim().split(/\r?\n/)[0]);if(port)break;}
   await sleep(150);
 }
 assert(port,"Chrome CDP not ready");
 const pages=await(await fetch("http://127.0.0.1:"+port+"/json/list")).json();
 const tab=pages.find(x=>x.type==="page");assert(tab?.webSocketDebuggerUrl,"CDP tab missing");
 socket=new WebSocket(tab.webSocketDebuggerUrl);
 socket.addEventListener("message",ev=>{
   const msg=JSON.parse(ev.data);
   if(msg.id&&pending.has(msg.id)){
     const p=pending.get(msg.id);pending.delete(msg.id);clearTimeout(p.timer);
     msg.error?p.reject(new Error(msg.error.message)):p.resolve(msg.result);
   }
   if(msg.method==="Runtime.exceptionThrown") exceptions++;
 });
 await new Promise((resolve,reject)=>{
   const t=setTimeout(()=>reject(new Error("CDP socket not open")),8000);
   socket.addEventListener("open",()=>{clearTimeout(t);resolve();},{once:true});
 });
 await cdp("Page.enable");await cdp("Runtime.enable");
}
async function main(){
 const python=path.join(root,".venv","Scripts","python.exe");
 const preview=synthetic?path.join(root,"scripts","preview_codex_lifecycle.py"):"D:\\Tools\\roagent-ui-preview\\preview_api.py";
 assert(fs.existsSync(python)&&fs.existsSync(preview),"Isolated preview prerequisites absent");
 assert(!(await ready("http://127.0.0.1:8000/health")),"Existing API on 8000: stop, do not use it");
 assert(!(await ready("http://127.0.0.1:5178/")),"Existing Vite on 5178: stop, do not use it");
 start(python,[preview],sending?{ROAGENT_QA_SYNTHETIC_CODEX_SEND:"1"}:{});
 start(process.execPath,[path.join(root,"frontend","node_modules","vite","bin","vite.js"),"frontend","--host","127.0.0.1","--port","5178","--strictPort"]);
 await Promise.all([waitReady("http://127.0.0.1:8000/health"),waitReady("http://127.0.0.1:5178/")]);
 console.log("LOCAL_SERVERS=READY");
 await browserStart();
 await cdp("Page.navigate",{url:"http://127.0.0.1:5178/"});
 await wait('Boolean(document.querySelector(".studio-shell"))');
 if(!await js('Boolean(document.querySelector(".studio-chat-header"))'))await click(".studio-mode-switch button:first-child");
 await wait('Boolean(document.querySelector(".studio-chat-header"))');
 await click('button[aria-label="新对话"]');
 await wait('Boolean(document.querySelector(".studio-chat-greeting"))');
 const visual=await js('(()=>{const b=document.querySelector(".studio-shell"),g=document.querySelector(".studio-chat-greeting"),i=document.querySelector(".studio-chat-emblem");return {heading:g?.querySelector("h1")?.textContent,bot:!!i?.querySelector(".ro-watercolor-mark svg"),font:getComputedStyle(b).fontFamily,headingFont:getComputedStyle(g.querySelector("h1")).fontFamily,overflow:document.documentElement.scrollWidth>document.documentElement.clientWidth}})()');
 assert(visual.heading==="有什么想法？"&&visual.bot&&!visual.overflow,"Desktop bot/greeting/layout incorrect");
 assert(visual.font.includes("DM Sans Variable")&&visual.headingFont.includes("KaiTi"),
   "Calligraphic Chinese display face and readable body font must be separate");
 const ink=await js('(()=>{const e=document.querySelector(".studio-chat-emblem .ro-watercolor-mark");return {style:e?.dataset.strokeStyle,ribbons:e?.querySelectorAll(".ro-ink-ribbon").length,hairlines:e?.querySelectorAll(".ro-ink-hairlines path").length,grain:e?.querySelectorAll("feTurbulence").length}})()');
 assert(ink.style==="tapered-calligraphy"&&ink.ribbons===3&&ink.hairlines>=3&&ink.grain===1,
   "Welcome logo must use tapered ink ribbons, fine finishing strokes and one bounded wash texture");
 console.log("CALLIGRAPHIC_PRESSURE_STROKES="+JSON.stringify(ink));
 console.log("DESKTOP="+JSON.stringify(visual));await capture("roagent-codex-bot-desktop.png");
 const starters=await js('document.querySelectorAll(".studio-chat-starters > button").length');
 assert(starters===4,"Watercolor welcome must have four functional idea starters");
 await click(".studio-chat-starters > button:first-child");
 await wait('document.querySelector("textarea[aria-label=\\"对话草稿\\"]")?.value.includes("最小因果模型")',6000);
 assert((await js('document.querySelectorAll(".studio-chat-turn").length'))===0,
   "Idea starter must never send a model Turn");
 await click('button[aria-label="新对话"]');
 await wait('document.querySelector("textarea[aria-label=\\"对话草稿\\"]")?.value===""',7000);
 console.log("IDEA_STARTERS_FILL_DRAFT_WITHOUT_SEND=PASS");
 await choose('select[aria-label="Chat 智能体"]',"codex");
 await wait('document.querySelector("select[aria-label=\\\"Chat 智能体\\\"]")?.value === "codex"',12000);
 await click('button[aria-label="模型与账户设置"]');
 await wait('document.querySelector("dialog.studio-provider-dialog")?.open===true',9000);
 await click('.studio-provider-nav button:first-child');
 await wait('document.querySelector(".studio-auth-status strong")?.textContent?.includes("已通过 ChatGPT 登录")',40000);
 const login=await js('document.querySelector(".studio-auth-status strong")?.textContent');

 await wait('document.querySelector("select[aria-label=\\"Codex Chat 模型\\"]")?.options.length>1',40000);
 await wait('document.querySelector("select[aria-label=\\"Codex Chat 模型\\"]")?.value === "gpt-5.6-luna"',22000);
 const auth=await js('(()=>{const ms=document.querySelector("select[aria-label=\\"Codex Chat 模型\\"]");return {modelCount:ms.options.length,selected:ms.value}})()');
 auth.login=login;
 console.log("AUTH_UI="+JSON.stringify(auth));
 assert(auth.modelCount>1&&auth.login?.includes("ChatGPT"),"Codex login or models not displayed");await capture("roagent-codex-models.png");
 await cdp("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
 await sleep(250);
 const settingsMobile=await js('(()=>{const e=document.querySelector("dialog.studio-provider-dialog");if(!e)return null;const r=e.getBoundingClientRect();return {width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,left:r.left,right:r.right,height:r.height,navItems:document.querySelectorAll(".studio-provider-nav button").length}})()');
 assert(settingsMobile?.scroll<=settingsMobile.width && settingsMobile.left>=0 &&
   settingsMobile.right<=settingsMobile.width && settingsMobile.height<=565 && settingsMobile.navItems===2,
   "Model Settings must remain accessible and without horizontal page overflow at 390px");
 console.log("PROVIDER_SETTINGS_MOBILE=PASS",JSON.stringify(settingsMobile));
 await capture("roagent-model-settings-mobile.png");
 await cdp("Emulation.clearDeviceMetricsOverride");
 await sleep(300);
 if(sending){
   await click('button[aria-label="关闭模型设置"]');
   await wait('!document.querySelector(".studio-chat-settings")');
   await click('button[aria-label="新对话"]');
   await wait('Boolean(document.querySelector(".studio-chat-greeting"))');
   const ticket=await(await fetch("http://127.0.0.1:8000/studio/terminal-access")).json();
   const tokenHeaders={"X-RoAgent-Terminal-Key":ticket.token};
   const sendOnce=async(text,expected)=>{
     await click('textarea[aria-label="对话草稿"]');
     await cdp("Input.insertText",{text});
     await wait('document.querySelector(".studio-send")?.disabled===false',14000);
     await click('button[aria-label="发送 Chat 消息"]');
     await wait('[...document.querySelectorAll(".studio-chat-user")].some(e=>e.textContent==='+JSON.stringify(text)+')',15000);
     await wait('[...document.querySelectorAll(".studio-chat-reply")].some(e=>e.textContent==='+JSON.stringify(expected)+')',20000);
     console.log("REAL_UI_SEND_RESPONSE",text,expected);
   };
   await sendOnce("SEND_ONE","LOCAL_CODEX_SEND_REPLY_ONE");
   await capture("roagent-send-first-response.png");
   await sendOnce("SEND_TWO","LOCAL_CODEX_SEND_REPLY_TWO");
   const convs=await(await fetch("http://127.0.0.1:8000/studio/chat/conversations",{
     headers:tokenHeaders
   })).json();
   assert(convs.length===1,"One chat should create one durable conversation");
   const transcript=await(await fetch("http://127.0.0.1:8000/studio/chat/conversations/"+
     encodeURIComponent(convs[0].id),{headers:tokenHeaders})).json();
   assert(transcript.turns.length===2 &&
     transcript.turns.every(x=>x.status==="completed") &&
     transcript.turns[0].reply==="LOCAL_CODEX_SEND_REPLY_ONE" &&
     transcript.turns[1].reply==="LOCAL_CODEX_SEND_REPLY_TWO",
     "Durable transcript does not match provider model replies");
   console.log("TWO_TURNS_SQLITE_PERSISTED=true");
   await capture("roagent-send-two-responses.png");
   const beforeDocument=await js("performance.timeOrigin");
   await cdp("Page.reload",{ignoreCache:true});
   await wait('performance.timeOrigin!=='+beforeDocument+
     ' && [...document.querySelectorAll(".studio-chat-reply")].some(e=>e.textContent==="LOCAL_CODEX_SEND_REPLY_TWO")',30000);
   assert((await js('document.querySelectorAll(".studio-chat-turn").length'))===2,
      "Reload did not restore both real model responses");
   console.log("SEND_RESPONSES_RESTORED_AFTER_RELOAD=true");
   await capture("roagent-send-reloaded.png");
 } else if(synthetic){
   await choose('select[aria-label="Codex Chat 模型"]',"gpt-5.6-luna");
   await click('button[aria-label="关闭模型设置"]');
   await wait('!document.querySelector(".studio-chat-settings")');
   await click('button[aria-label="新对话"]');
   await wait('Boolean(document.querySelector(".studio-chat-greeting"))');
   const runtimeEventsBefore=(await(await fetch("http://127.0.0.1:8000/events")).json()).length;
   await click('textarea[aria-label="对话草稿"]');
   await cdp("Input.insertText",{text:"SYNTHETIC_CODEX_STOP_CASE_NO_NETWORK"});
   await wait('document.querySelector(".studio-send")?.disabled===false',10000);
   await click('button[aria-label="发送 Chat 消息"]');
   await wait('Boolean(document.querySelector("button[aria-label=\\"停止 Chat 模型生成\\"]"))',15000);
   await wait('Boolean(document.querySelector(".ro-watercolor-mark.active svg"))',9000);
   const animated=await js('getComputedStyle(document.querySelector(".ro-watercolor-mark.active svg")).animationName');
   assert(animated.includes("ro-bloom-breathe"),"Generating mark did not animate");
   const heavyFilters=await js('document.querySelectorAll(".ro-watercolor-mark.active feTurbulence").length');
   assert(heavyFilters===0,"Repeated animated avatars must not use expensive SVG turbulence");
   await cdp("Emulation.setEmulatedMedia",{features:[{name:"prefers-reduced-motion",value:"reduce"}]});
   const reduced=await js('getComputedStyle(document.querySelector(".ro-watercolor-mark.active svg")).animationName');
   assert(reduced==="none","Reduced-motion preference did not disable the mark animation");
   await cdp("Emulation.setEmulatedMedia",{features:[{name:"prefers-reduced-motion",value:"no-preference"}]});
   console.log("WATERCOLOR_ANIMATION_AND_REDUCED_MOTION=PASS");
   await click('button[aria-label="停止 Chat 模型生成"]');
   await wait('document.querySelector(".studio-chat-turn-stop")?.textContent?.includes("已停止")',16000);
   await wait('document.querySelector(".studio-chat-reply")?.textContent?.includes("本轮已停止")',8000);
   await wait('document.querySelector(".studio-chat-notice")?.textContent?.includes("已确认停止")',8000);
   assert((await js('document.querySelectorAll(".studio-chat-turn").length'))===1,
     "Cancellation duplicated chat turns");
   console.log("SYNTHETIC_STOP_CONFIRMATION=PASS");
   await capture("roagent-codex-stop-confirmed.png");
   const previousDocument = await js("performance.timeOrigin");
   await cdp("Page.reload",{ignoreCache:true});
   await wait('performance.timeOrigin!=='+previousDocument+
     ' && document.readyState==="complete" && document.querySelector(".studio-chat-turn-stop")?.textContent?.includes("已停止")',35000);
   await sleep(400);
   const displayed=await js('Boolean(document.querySelector(".studio-shell") && document.querySelector(".studio-chat-user") && document.body.getBoundingClientRect().height>500)');
   assert(displayed,"Codex restored DOM is not paintable");
   console.log("CANCELLED_HISTORY_RESTORED=PASS");
   await capture("roagent-codex-stop-reloaded.png");
   const runtimeEventsAfter=(await(await fetch("http://127.0.0.1:8000/events")).json()).length;
   assert(runtimeEventsBefore===runtimeEventsAfter,"Chat stop incorrectly modified Runtime Task event ledger");
   console.log("RUNTIME_TASK_EVENTS_UNCHANGED=true");
 } else {
   await click('button[aria-label="关闭模型设置"]');
   await wait('!document.querySelector(".studio-chat-settings")');
   await sleep(1600);
   const before=await js('(()=>({provider:document.querySelector("select[aria-label=\\\"Chat 智能体\\\"]")?.value, turns:document.querySelectorAll(".studio-chat-turn").length, options:document.querySelector("select[aria-label=\\\"历史对话\\\"]")?.options.length}))()');
   const oldDocument=await js("performance.timeOrigin");
   await cdp("Page.reload",{ignoreCache:true});
   await wait('performance.timeOrigin!=='+oldDocument+
      ' && document.querySelector("select[aria-label=\\"Chat 智能体\\"]")?.value === "codex"',30000);
   await sleep(2200);
   const after=await js('(()=>({provider:document.querySelector("select[aria-label=\\\"Chat 智能体\\\"]")?.value, turns:document.querySelectorAll(".studio-chat-turn").length, options:document.querySelector("select[aria-label=\\\"历史对话\\\"]")?.options.length}))()');
   assert(after.provider==="codex","Chat Provider changed during page reload");
   if(before.turns>0) assert(after.turns===before.turns,"Codex conversation history lost during reload");
   console.log("PRESENTATION_AND_HISTORY_RELOAD="+JSON.stringify({before,after}));
   await capture("roagent-codex-reloaded.png");
 }
 await cdp("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:1,mobile:true});
 await sleep(350);
 const mobile=await js('(()=>({width:document.documentElement.clientWidth,scroll:document.documentElement.scrollWidth,bot:!!document.querySelector(".studio-chat-emblem .ro-watercolor-mark svg")||!!document.querySelector(".studio-chat-assistant-mark .ro-watercolor-mark svg")}))()');
 assert(mobile.scroll<=mobile.width,"Mobile page horizontal overflow");
 console.log("MOBILE="+JSON.stringify(mobile));await capture("roagent-codex-bot-mobile.png");
 assert(exceptions===0,"Browser exceptions: "+exceptions);
 console.log("BROWSER_ACCEPTANCE=PASS synthetic_codex="+synthetic);
}
async function cleanup(){
 try{socket?.close()}catch{}
 try{browser?.kill()}catch{}
 for(const p of children.reverse()){
   try{
     if(process.platform==="win32"&&p.pid){
       const kill=spawn("taskkill",["/PID",String(p.pid),"/T","/F"],{stdio:"ignore",windowsHide:true});
       await new Promise(resolve=>kill.once("exit",resolve));
     }else p.kill();
   }catch{}
 }
}
main().catch(e=>{console.error("BROWSER_ACCEPTANCE=FAIL "+(e.stack||e));process.exitCode=1;})
 .finally(cleanup);
