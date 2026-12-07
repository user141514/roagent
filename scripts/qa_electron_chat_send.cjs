"use strict";

/**
 * Real Electron renderer -> FastAPI -> local SSE model -> SQLite -> React.
 * Absolutely no Codex account change, paid model request, or Runtime Task.
 */
const fs = require("node:fs");
const path = require("node:path");
const os = require("node:os");
const http = require("node:http");
const {spawn} = require("node:child_process");
const {findUnusedPort} = require("../frontend/desktop/runtime-service.cjs");

const root = path.resolve(__dirname, "..");
const temp = fs.mkdtempSync(path.join(os.tmpdir(), "roagent-chat-send-qa-"));
const evidence = "D:\\Tools\\roagent-ui-preview\\roagent-electron-chat-send-evidence";
fs.mkdirSync(evidence, {recursive: true});
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const assert = (condition, message) => { if (!condition) throw Error(message); };
let child, socket, origin, token, gateway, n = 0, uncaught = 0;
const pending = new Map(), seen = [];
let gatewayPort = 0, currentConversation = null;

async function jsonFetch(address, options = {}) {
  const response = await fetch(address, {
    signal: AbortSignal.timeout(10000), ...options,
  });
  const body = await response.text();
  let parsed;
  try { parsed = JSON.parse(body); } catch { parsed = body; }
  return {status:response.status, data:parsed};
}
async function backend(route, method = "GET", body) {
  const result = await jsonFetch(origin + route, {
    method,
    headers:{
      "Content-Type":"application/json",
      ...(token?{"X-RoAgent-Terminal-Key":token}:{}),
    },
    ...(body === undefined ? {} : {body:JSON.stringify(body)}),
  });
  if(result.status < 200 || result.status >= 300) {
    throw Error(method + " " + route + " => " + result.status +
      " " + JSON.stringify(result.data).slice(0,240));
  }
  return result.data;
}
async function cdp(method, params = {}, timeout = 20000) {
  const id = ++n;
  return new Promise((resolve,reject)=>{
    const timer = setTimeout(()=>{pending.delete(id);reject(Error("CDP timeout "+method));},timeout);
    pending.set(id,{timer,resolve,reject});
    socket.send(JSON.stringify({id,method,params}));
  });
}
async function js(code){
  const result=await cdp("Runtime.evaluate",{
    expression:code,returnByValue:true,awaitPromise:true,
  });
  if(result.exceptionDetails) throw Error("Browser evaluation error");
  return result.result?.value;
}
async function wait(code, ms = 25000) {
  const deadline=Date.now()+ms;
  while(Date.now()<deadline) {
    if(await js(code))return;
    await sleep(170);
  }
  throw Error("Electron Chat UI timed out: "+code.slice(0,165));
}
async function click(selector) {
  const rect=await js('(()=>{const e=document.querySelector('+JSON.stringify(selector)+');'+
    'if(!e||e.disabled)return null;e.scrollIntoView({block:"center"});const r=e.getBoundingClientRect();'+
    'return {x:r.x+r.width/2,y:r.y+r.height/2,w:r.width,h:r.height}})()');
  assert(rect?.w > 0 && rect?.h > 0,"Cannot click "+selector);
  for(const type of ["mouseMoved","mousePressed","mouseReleased"]){
    await cdp("Input.dispatchMouseEvent",{
      type,x:rect.x,y:rect.y,button:type==="mouseMoved"?"none":"left",clickCount:1,
    });
  }
  await sleep(125);
}
async function input(selector, value) {
  await click(selector);
  await cdp("Input.insertText",{text:value});
  await sleep(120);
}
async function choose(selector, value) {
  const changed=await js('(()=>{const e=document.querySelector('+JSON.stringify(selector)+');'+
    'if(!e||![...e.options].some(o=>o.value==='+JSON.stringify(value)+'))return false;'+
    'e.value='+JSON.stringify(value)+';e.dispatchEvent(new Event("change",{bubbles:true}));return true})()');
  assert(changed,"Could not select "+value);
}
async function image(name) {
  await sleep(220);
  const response=await cdp("Page.captureScreenshot",{format:"png"},26000);
  const file=path.join(evidence,name);
  fs.writeFileSync(file,Buffer.from(response.data,"base64"));
  console.log("SCREENSHOT",file,fs.statSync(file).size);
}
async function launchGateway() {
  gateway=http.createServer(async(req,res)=>{
    try {
      assert(req.method==="POST"&&req.url==="/v1/responses","Unexpected gateway route");
      assert(req.headers.authorization==="Bearer LOCAL_SYNTHETIC_KEY_2026",
        "Gateway did not receive expected dedicated synthetic key");
      const buffers=[];
      for await(const chunk of req)buffers.push(chunk);
      const payload=JSON.parse(Buffer.concat(buffers).toString("utf8"));
      seen.push(payload);
      assert(payload.model==="roagent-send-e2e"&&payload.store===false&&payload.stream===true,
        "Provider payload mismatch");
      const prompt=payload.input.at(-1)?.content;
      assert(typeof prompt==="string","User message missing from provider payload");
      const result=prompt.startsWith("MESSAGE_ONE")
        ? "REAL_ELECTRON_REPLY_ONE" :
        prompt.startsWith("MESSAGE_TWO") ? "REAL_ELECTRON_REPLY_TWO" : "UNKNOWN";
      const chunks=[result.slice(0,13),result.slice(13)];
      res.writeHead(200,{
        "Content-Type":"text/event-stream","Cache-Control":"no-cache",
        "Connection":"close",
      });
      for(const [index,chunk] of chunks.entries()) {
        res.write("data: "+JSON.stringify({
          type:"response.output_text.delta",delta:chunk,
        })+"\n\n");
        if(index===0)await sleep(1300);
      }
      res.write('data: {"type":"response.completed"}\n\n');
      res.write("data: [DONE]\n\n");
      res.end();
    }catch(error){
      console.log("GATEWAY_FAILURE",String(error).slice(0,230));
      if(!res.headersSent){
        res.writeHead(400,{"Content-Type":"application/json"});
        res.end('{"error":"synthetic_request_rejected"}');
      }else res.end();
    }
  });
  await new Promise(resolve=>gateway.listen(0,"127.0.0.1",resolve));
  gatewayPort=gateway.address().port;
  console.log("SYNTHETIC_SSE_GATEWAY_READY",gatewayPort);
}
async function startElectron() {
  const bin=path.join(root,"frontend","node_modules","electron","dist","electron.exe");
  assert(fs.existsSync(bin),"Electron binary missing");
  const debug=await findUnusedPort();
  child=spawn(bin,[
    "--remote-debugging-port="+debug,
    path.join(root,"frontend","desktop","main.cjs"),
    "--roagent-qa-size=1360x900",
  ],{
    cwd:root,stdio:["ignore","pipe","pipe"],windowsHide:true,
    env:{
      ...process.env,
      ROAGENT_DESKTOP_TEST_PROFILE:path.join(temp,"profile"),
      ROAGENT_DESKTOP_DB:path.join(temp,"runtime.sqlite3"),
      ROAGENT_PRIVATE_STATE_DIR:path.join(temp,"private"),
    },
  });
  child.stdout.on("data",()=>{});
  let stderr="";
  child.stderr.on("data",x=>{stderr=(stderr+x.toString()).slice(-3500);});
  let page;
  const deadline=Date.now()+34000;
  while(Date.now()<deadline){
    if(child.exitCode!==null)throw Error("Electron exited: "+stderr.slice(-350));
    try {
      const pages=await jsonFetch("http://127.0.0.1:"+debug+"/json/list");
      page=pages.data.find(x=>x.type==="page"&&x.url.startsWith("http://127.0.0.1:"));
      if(page?.webSocketDebuggerUrl)break;
    }catch{}
    await sleep(230);
  }
  assert(page?.webSocketDebuggerUrl,"No Electron native UI page");
  origin=new URL(page.url).origin;
  socket=new WebSocket(page.webSocketDebuggerUrl);
  socket.addEventListener("message",event=>{
    const packet=JSON.parse(event.data);
    if(packet.id&&pending.has(packet.id)){
      const p=pending.get(packet.id);pending.delete(packet.id);clearTimeout(p.timer);
      packet.error?p.reject(Error(packet.error.message)):p.resolve(packet.result);
    }
    if(packet.method==="Runtime.exceptionThrown")uncaught++;
  });
  await new Promise((resolve,reject)=>{
    const deadline=setTimeout(()=>reject(Error("CDP connection failed")),8500);
    socket.addEventListener("open",()=>{clearTimeout(deadline);resolve();},{once:true});
  });
  await cdp("Page.enable");await cdp("Runtime.enable");
  await wait('Boolean(document.querySelector(".studio-chat-header")) || Boolean(document.querySelector(".studio-shell"))');
  token=(await backend("/studio/terminal-access")).token;
  assert(token?.length>25,"Missing local desktop access");
  console.log("ELECTRON_NATIVE_CHAT_READY",origin);
}
async function refreshPage() {
  const previous=await js("performance.timeOrigin");
  await cdp("Page.reload",{ignoreCache:true});
  await wait("performance.timeOrigin!=="+previous+
    ' && document.readyState==="complete" && Boolean(document.querySelector(".studio-shell"))',26000);
}
async function sendMessage(text,expected,index) {
  await input('textarea[aria-label="对话草稿"]',text);
  await wait('document.querySelector("button[aria-label=\\"发送 Chat 消息\\"]")?.disabled === false');
  await click('button[aria-label="发送 Chat 消息"]');
  await wait('[...document.querySelectorAll(".studio-chat-user")].some(e=>e.textContent.includes('+JSON.stringify(text)+'))',14000);
  // A streamed response is not complete until the exact reply arrives.
  await wait('[...document.querySelectorAll(".studio-chat-reply")].some(e=>e.textContent.includes('+JSON.stringify(expected)+'))',22000);
  console.log("REAL_ELECTRON_SEND_RECEIVE",index,expected);
}
async function verify() {
  await launchGateway();
  await startElectron();
  await click(".studio-mode-switch button:first-child");
  await wait('Boolean(document.querySelector(\'select[aria-label="Chat 智能体"]\'))');
  const selected=await js('document.querySelector(\'select[aria-label="Chat 智能体"]\')?.value');
  assert(selected==="codex","Codex login should be preferred on fresh Electron profile");
  console.log("FRESH_CHAT_DEFAULT",selected);
  // A synthetic gateway is configured only in this disposable application.
  const cfg=await backend("/studio/chat/config","PATCH",{
    base_url:"http://127.0.0.1:"+gatewayPort+"/v1",
    api_protocol:"responses",model:"roagent-send-e2e",
    api_key:"LOCAL_SYNTHETIC_KEY_2026",
  });
  assert(cfg.api_key_configured && cfg.model==="roagent-send-e2e",
    "Synthetic test API route not configured");
  await refreshPage();
  await choose('select[aria-label="Chat 智能体"]',"openai_api");
  await wait('document.querySelector(".studio-chat-provider-state")?.textContent?.includes("Key 已保存")',20000);
  await image("01-chat-send-ready.png");
  await sendMessage("MESSAGE_ONE", "REAL_ELECTRON_REPLY_ONE", 1);
  assert(seen.length===1,"One click unexpectedly created duplicate provider request");
  const list=await backend("/studio/chat/conversations");
  assert(list.length===1&&list[0].provider==="openai_api","Chat did not create one durable conversation");
  currentConversation=list[0].id;
  await image("02-first-chat-reply.png");
  await sendMessage("MESSAGE_TWO", "REAL_ELECTRON_REPLY_TWO", 2);
  assert(seen.length===2,"Exactly two provider requests expected");
  const payload=seen[1];
  assert(payload.input.length>=3,"Second request has no bounded conversation history");
  assert(payload.input.some(x=>x.role==="assistant"&&x.content==="REAL_ELECTRON_REPLY_ONE"),
    "Context did not contain prior completed assistant reply");
  const data=await backend("/studio/chat/conversations/"+currentConversation);
  assert(data.turns.length===2 &&
    data.turns.every(t=>t.status==="completed") &&
    data.turns[0].reply==="REAL_ELECTRON_REPLY_ONE" &&
    data.turns[1].reply==="REAL_ELECTRON_REPLY_TWO",
    "Durable Chat transcript differs from actual streaming responses");
  await image("03-two-complete-replies.png");
  await refreshPage();
  await wait('[...document.querySelectorAll(".studio-chat-reply")].some(e=>e.textContent.includes("REAL_ELECTRON_REPLY_TWO"))',22000);
  assert((await js('document.querySelectorAll(".studio-chat-turn").length'))===2,
    "Page reload did not restore both real Chat Turns");
  await image("04-chat-replies-reloaded.png");
  assert((await backend("/events")).length===0,
    "Ordinary Chat must not mutate Runtime ActionTask event ledger");
  assert(uncaught===0,"Electron renderer exceptions: "+uncaught);
  console.log("REAL_ELECTRON_CHAT_SEND_RECEIVE=PASS",
    "providerCalls="+seen.length,"conversation="+currentConversation);
}
async function cleanup() {
  try {
    if(socket){await cdp("Browser.close",{},3500).catch(()=>{});socket.close();}
  }catch{}
  if(child && child.exitCode===null) {
    await Promise.race([new Promise(r=>child.once("exit",r)),sleep(10000)]);
    if(child.exitCode===null)child.kill();
  }
  if(gateway)await new Promise(resolve=>gateway.close(resolve));
  try{fs.rmSync(temp,{recursive:true,force:true,maxRetries:6,retryDelay:150});}catch{}
  console.log("ELECTRON_CHAT_SEND_TEST_CLEANUP=COMPLETE");
}
verify().catch(error=>{
  console.error("REAL_ELECTRON_CHAT_SEND_RECEIVE=FAIL",String(error.stack||error).slice(0,2300));
  process.exitCode=1;
}).finally(cleanup);
