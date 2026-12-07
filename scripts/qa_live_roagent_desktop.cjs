"use strict";
/**
 * RoAgent production-window observation. Attaches to one explicitly selected,
 * already-running Electron CDP endpoint; never creates a backend or replays Chat.
 * Only localhost and the observed owner ports are admitted.
 *
 * Example:
 * ROAGENT_LIVE_DEBUG_PORT=38745 ROAGENT_LIVE_UI_PORT=52697
 * ROAGENT_LIVE_API_PORT=52691 node scripts/qa_live_roagent_desktop.cjs
 */
const fs = require("node:fs");
const path = require("node:path");
const {gateOutcome} = require("../frontend/desktop/terminal-gate.cjs");

const debugPort = Number(process.env.ROAGENT_LIVE_DEBUG_PORT);
const uiPort = Number(process.env.ROAGENT_LIVE_UI_PORT);
const apiPort = Number(process.env.ROAGENT_LIVE_API_PORT);
const mode = process.env.ROAGENT_LIVE_MODE || "inspect";
const evidence = process.env.ROAGENT_LIVE_EVIDENCE_DIR ||
  "D:/Tools/roagent-ui-preview/roagent-live-acceptance-20261017";
const check = (value, message) => { if (!value) throw Error(message); };
const port = (value) => Number.isInteger(value) && value >= 1024 && value <= 65535;
function livePrompt(){
  return [
    "本轮是正式 RoAgent Chat→Sub→Work 用户流程的只读验收。请只调用一次 delegate，",
    "恰好派出两个独立子智能体。子任务 A 只调用一次 read_workspace_file，",
    "读取 frontend/src/work-handoff-plan.ts；子任务 B 只调用一次 read_workspace_file，",
    "读取 frontend/src/components/chat-work-handoff-dialog.tsx。",
    "每个子任务从真实工具结果用不超过两句话说明用户交接时需要确认的内容，",
    "不得额外扫描文件。主智能体等待两个子任务完成后，简短汇总并说明",
    "模型输出不会被自动执行。不调用终端、不写文件；若子任务失败必须如实报告。",
  ].join("");
}

async function main() {
  check([debugPort, uiPort, apiPort].every(port), "Exact live ports are required");
  check(["inspect", "send-sub", "resume-sub", "handoff", "terminal"].includes(mode), "Unsupported production test mode");
  if (mode !== "inspect") check(
    process.env.ROAGENT_LIVE_USER_AUTHORIZED === "formal-user-journey-20261017",
    "An explicit formal-flow authorization gate is required",
  );
  const endpoint = "http://127.0.0.1:" + debugPort;
  const response = await fetch(endpoint + "/json/list", {signal: AbortSignal.timeout(5000)});
  check(response.ok, "Local Electron debugging endpoint unavailable");
  const pages = (await response.json()).filter((item) => {
    if (item.type !== "page") return false;
    try {
      const url = new URL(item.url);
      return url.hostname === "127.0.0.1" && Number(url.port) === uiPort;
    } catch { return false; }
  });
  check(pages.length === 1 && pages[0].webSocketDebuggerUrl,
    "Exactly one expected production Electron page required");
  const apiBase = "http://127.0.0.1:" + apiPort;
  const ticket = await fetch(apiBase + "/studio/terminal-access", {
    signal: AbortSignal.timeout(6000),
  });
  check(ticket.ok, "Unable to obtain the current local read-only API token");
  const {token} = await ticket.json();
  const cfgResp = await fetch(apiBase + "/studio/chat/config", {
    headers: {"X-RoAgent-Terminal-Key": token},
    signal: AbortSignal.timeout(6000),
  });
  check(cfgResp.ok, "Live chat configuration unavailable");
  const config = await cfgResp.json();
  check(config.api_chat_protocol_version === 2 &&
    config.work_handoff_protocol_version === 1,
  "Running backend does not own the expected Chat + Work protocols");

  const ws = new WebSocket(pages[0].webSocketDebuggerUrl);
  const pending = new Map();
  let next = 0, rendererErrors = 0;
  const ready = new Promise((resolve, reject) => {
    ws.addEventListener("open", resolve, {once: true});
    ws.addEventListener("error", reject, {once: true});
  });
  await ready;
  ws.addEventListener("message", (event) => {
    const data = JSON.parse(event.data);
    if (data.method === "Runtime.exceptionThrown") rendererErrors++;
    if (!data.id || !pending.has(data.id)) return;
    const {resolve, reject, timer} = pending.get(data.id);
    pending.delete(data.id);
    clearTimeout(timer);
    if (data.error) reject(Error(data.error.message));
    else resolve(data.result);
  });
  function cdp(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++next;
      const timer = setTimeout(() => {
        pending.delete(id); reject(Error("CDP timeout " + method));
      }, method==="Page.captureScreenshot"?5500:12000);
      pending.set(id, {resolve, reject, timer});
      ws.send(JSON.stringify({id, method, params}));
    });
  }
  async function evaluate(expression) {
    const data = await cdp("Runtime.evaluate", {
      expression, returnByValue: true, awaitPromise: true,
    });
    check(!data.exceptionDetails, "Renderer inspection threw an exception");
    return data.result?.value;
  }
  async function until(expression, timeout = 16000) {
    const deadline = Date.now() + timeout;
    while (Date.now() < deadline) {
      if (await evaluate(expression)) return;
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw Error("UI condition timed out: " + expression.slice(0,140));
  }
  async function click(selector) {
    const position = await evaluate(`(async()=>{
      const node = document.querySelector(${JSON.stringify(selector)});
      if (!node || node.disabled) return null;
      node.scrollIntoView({block:"center",behavior:"instant"});
      await new Promise(resolve=>setTimeout(resolve,70));
      const rect=node.getBoundingClientRect(), x=rect.x+rect.width/2, y=rect.y+rect.height/2;
      const hit=document.elementFromPoint(x,y);
      if (!hit || !(hit===node || node.contains(hit))) throw Error("Target obscured");
      return {x,y};
    })()`);
    check(position, "Expected enabled user control: " + selector);
    await cdp("Input.dispatchMouseEvent", {type:"mouseMoved",button:"none",...position});
    await cdp("Input.dispatchMouseEvent", {type:"mousePressed",button:"left",clickCount:1,...position});
    await cdp("Input.dispatchMouseEvent", {type:"mouseReleased",button:"left",clickCount:1,...position});
    await new Promise(resolve=>setTimeout(resolve,120));
  }
  async function api(route) {
    const response = await fetch(apiBase + route, {
      headers: {"X-RoAgent-Terminal-Key": token},
      signal: AbortSignal.timeout(9000),
    });
    check(response.ok, "Live API read failed (" + response.status + "): " + route);
    return response.json();
  }
  async function mutate(method,route,payload) {
    const response = await fetch(apiBase+route, {
      method,
      headers:{"Content-Type":"application/json","X-RoAgent-Terminal-Key":token},
      body:payload===undefined?undefined:JSON.stringify(payload),
      signal:AbortSignal.timeout(9000),
    });
    check(response.ok,"Owned test operation failed HTTP "+response.status+" "+method+" "+route);
    return response.status===204?null:response.json();
  }
  async function screenshot(name) {
    // Screenshot paint may stall on a backgrounded production Electron host.
    // Never confuse a visual evidence timeout with an authorization failure.
    try {
      await cdp("Page.bringToFront");
      const shot = await cdp("Page.captureScreenshot", {format:"png",captureBeyondViewport:false});
      const target = path.join(evidence,name);
      fs.writeFileSync(target, Buffer.from(shot.data,"base64"));
      return target;
    } catch (error) {
      console.log("LIVE_SCREENSHOT_UNAVAILABLE",name,error.message);
      return null;
    }
  }
  try {
    await cdp("Runtime.enable");
    await cdp("Page.enable");
    if(mode==="resume-sub"){
      // Last preflight stopped BEFORE sending. It left only our known QA draft.
      // Never discard an arbitrary user's text to load a new frontend bundle.
      const ours=await evaluate('document.querySelector("textarea[aria-label=\\\"对话草稿\\\"]")?.value==='+JSON.stringify(livePrompt()));
      check(ours, "Visible draft differs from the known QA draft; refusing reload");
      const previous=await evaluate("performance.timeOrigin");
      await cdp("Page.reload",{ignoreCache:true});
      await until("performance.timeOrigin!=="+previous+
        '&&Boolean(document.querySelector(".studio-shell"))',15000);
      console.log("LIVE_QA_DRAFT_SAFELY_REPLACED_BY_NEW_BUILD=true");
    }
    let snap;
    for (let i = 0; i < 60; i++) {
      snap = await evaluate(`(() => {
        const selected = document.querySelector(".studio-tree-item.active");
        const selectedMode = [...document.querySelectorAll(".studio-mode-switch button")]
          .find(button => button.getAttribute("aria-pressed") === "true");
        const compose = document.querySelector('textarea[aria-label="对话草稿"]');
        return {
          ready: Boolean(document.querySelector(".studio-shell")),
          location: location.origin, title: document.title,
          selectedWorkspace: selected?.title || "",
          mode: selectedMode?.textContent?.trim() || "",
          draftLength: compose?.value?.length || 0,
          turnCount: document.querySelectorAll(".studio-chat-turn").length,
          turnStates: [...document.querySelectorAll(".studio-chat-turn")]
            .map(turn => turn.getAttribute("data-turn-state")),
          handoffButtons: document.querySelectorAll('[aria-label="将这轮 Chat 交接给 Work"]').length,
          enabledHandoffButtons: [...document.querySelectorAll('[aria-label="将这轮 Chat 交接给 Work"]')]
            .filter(button => !button.disabled).length,
          alerts: document.querySelectorAll('[role="alert"]').length,
          viewportWidth: innerWidth, viewportHeight: innerHeight,
          horizontalOverflow: document.documentElement.scrollWidth > innerWidth,
        };
      })()`);
      if (snap?.ready && snap.selectedWorkspace) break;
      await new Promise((resolve) => setTimeout(resolve, 200));
    }
    check(snap?.ready, "The production frontend failed to mount");
    check(snap.location === "http://127.0.0.1:" + uiPort,
      "Production document origin changed");
    check(!snap.horizontalOverflow, "Production page exceeds viewport width");
    fs.mkdirSync(evidence, {recursive: true});
    const target = await screenshot("P00-live-desktop-before-actions.png");
    console.log("LIVE_ROAGENT_DESKTOP_READ_ONLY=PASS", JSON.stringify({
      frontend: snap, backendProtocol: config.api_chat_protocol_version,
      handoffProtocol: config.work_handoff_protocol_version,
      keyConfigured: config.api_key_configured,
      screenshot: target, rendererErrors,
    }));
    if (mode === "send-sub" || mode === "resume-sub") {
      const existing = await api("/studio/chat/conversations");
      const before = new Set(existing.map(item=>item.id));
      const beforeRuntime = JSON.stringify(await api("/events"));
      const beforeTerminals = await api("/studio/terminals");
      check(beforeTerminals.length===0 && snap.draftLength===0 && snap.mode==="Chat",
        "Live user state is not idle and ready for a new Chat");
      const marker=path.join(evidence,"P01-send-attempt-once.marker");
      fs.writeFileSync(marker,"formal production user flow", {flag:"wx"});
      await click('button[aria-label="新对话"]');
      await until('document.querySelector("select[aria-label=\\\"历史对话\\\"]")?.value===""');
      const sub='button[aria-label="启用 Sub 子智能体"]';
      check(await evaluate('document.querySelector('+JSON.stringify(sub)+')?.getAttribute("aria-pressed")') === "false",
        "Sub was not in its off state");
      await click(sub);
      await until('document.querySelector('+JSON.stringify(sub)+')?.getAttribute("aria-pressed")==="true"');
      const prompt=livePrompt();
      await click('textarea[aria-label="对话草稿"]');
      await cdp("Input.insertText",{text:prompt});
      await until('document.querySelector("textarea[aria-label=\\\"对话草稿\\\"]")?.value.length>'+ (prompt.length-2));
      await until('Boolean(document.querySelector(\'button[aria-label="发送 Chat 消息"]\')&&!document.querySelector(\'button[aria-label="发送 Chat 消息"]\').disabled)',20000);
      const preflight = await evaluate(`(()=>{
        const send=document.querySelector('button[aria-label="发送 Chat 消息"]');
        return {enabled:Boolean(send&&!send.disabled),model:document.querySelector("[data-effective-model]")?.dataset.effectiveModel,
          sub:document.querySelector('button[aria-label="启用 Sub 子智能体"]')?.getAttribute("aria-pressed")};
      })()`);
      check(preflight.enabled && preflight.sub==="true", "Real Chat send preflight rejected: "+JSON.stringify(preflight));
      console.log("LIVE_SUB_SINGLE_SEND_COMMITTING",JSON.stringify(preflight));
      await click('button[aria-label="发送 Chat 消息"]');
      let newConversations=[];
      const acceptedDeadline=Date.now()+24000;
      while(Date.now()<acceptedDeadline){
        const latest=await api("/studio/chat/conversations");
        newConversations=latest.filter(item=>!before.has(item.id));
        if(newConversations.length>0)break;
        await new Promise(resolve=>setTimeout(resolve,250));
      }
      check(newConversations.length===1, "Accepted Chat conversation identity is UNKNOWN; do not retry");
      const conversationId=newConversations[0].id;
      let history, turn;
      const deadline=Date.now()+240000;
      let previous="";
      while(Date.now()<deadline){
        history=await api("/studio/chat/conversations/"+encodeURIComponent(conversationId));
        turn=history.turns.at(-1);
        if(turn && turn.status!==previous){
          console.log("LIVE_SUB_OBSERVED",JSON.stringify({conversationId,status:turn.status,turnId:turn.id}));
          previous=turn.status;
        }
        if(turn && ["completed","failed","cancelled","unknown"].includes(turn.status))break;
        await new Promise(resolve=>setTimeout(resolve,850));
      }
      check(turn,"Chat was accepted but no durable turn appeared; do not resend");
      const childStart=history.activity.filter(e=>e.turn_id===turn.id&&e.kind==="agent.started"&&e.data?.parent_agent_id);
      const childDone=history.activity.filter(e=>e.turn_id===turn.id&&e.kind==="agent.completed"&&e.data?.parent_agent_id);
      const childFailures=history.activity.filter(e=>e.turn_id===turn.id&&e.kind==="agent.failed"&&e.data?.parent_agent_id);
      const tools=history.activity.filter(e=>e.turn_id===turn.id&&e.kind==="tool.completed"&&e.data?.name==="read_workspace_file");
      const receipt={kind:"real_production_deepseek_sub_chat",conversationId,turnId:turn.id,
        model:turn.model_id,status:turn.status,errorCode:turn.error_code||null,
        delegateAuthorized:turn.allow_delegation===true,executionScope:turn.execution_scope,
        childStarted:childStart.length,childCompleted:childDone.length,
        childFailed:childFailures.length,fileToolsCompleted:tools.length,
        runtimeEventsUnchanged:JSON.stringify(await api("/events"))===beforeRuntime,
        terminalCount:(await api("/studio/terminals")).length,
        observedAt:new Date().toISOString(),rendererErrors};
      fs.writeFileSync(path.join(evidence,"P02-real-sub-receipt.json"),JSON.stringify(receipt,null,2));
      await screenshot("P02-live-deepseek-sub-result.png");
      console.log("LIVE_SUB_FINAL_RECEIPT",JSON.stringify(receipt));
      check(turn.status==="completed" && childStart.length===2 && childDone.length===2 &&
        tools.length===2 && childFailures.length===0 && receipt.runtimeEventsUnchanged &&
        receipt.terminalCount===0, "Production DeepSeek Chat/Sub has not met the success gate; do not retry");
      console.log("LIVE_PRODUCTION_CHAT_TWO_REAL_SUB=PASS");
    }
    if(mode==="handoff"){
      const sourcePath=process.env.ROAGENT_LIVE_SOURCE_RECEIPT;
      check(sourcePath&&fs.existsSync(sourcePath), "Exact successful real-Sub receipt required");
      const source=JSON.parse(fs.readFileSync(sourcePath,"utf8"));
      check(source.kind==="real_production_deepseek_sub_chat"&&
        source.status==="completed"&&source.childCompleted===2&&source.fileToolsCompleted===2&&
        source.runtimeEventsUnchanged===true&&source.terminalCount===0,
        "Source receipt is not an accepted two-Sub production result");
      const history=await api("/studio/chat/conversations/"+encodeURIComponent(source.conversationId));
      check(history.conversation.worktree.replace(/[\\\\/]+/g,"/").toLowerCase()==="e:/roagent",
        "Source worktree is not the expected real checkout");
      const turn=history.turns.find(item=>item.id===source.turnId);
      const done=history.activity.filter(item=>item.turn_id===source.turnId&&
        item.kind==="agent.completed"&&item.data?.parent_agent_id);
      check(turn?.status==="completed"&&done.length===2,
        "Production source history does not match the stored Sub receipt");
      const beforeRuntime=JSON.stringify(await api("/events"));
      const worktreeQuery="?worktree="+encodeURIComponent("E:/roagent");
      const before=await api("/studio/work/handoffs"+worktreeQuery);
      check(before.length===0&&(await api("/studio/terminals")).length===0,
        "Existing user Work proposal/terminal present; refuse creation");
      check(snap.mode==="Chat"&&snap.draftLength===0,
        "Chat user input is not in a safe confirmed state");
      const selected=await evaluate('document.querySelector("select[aria-label=\\\"历史对话\\\"]")?.value');
      if(selected!==source.conversationId){
        await evaluate(`(()=>{
          const sel=document.querySelector('select[aria-label="历史对话"]');
          Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,"value").set.call(
            sel,${JSON.stringify(source.conversationId)});
          sel.dispatchEvent(new Event("change",{bubbles:true}));
          return true;
        })()`);
      }
      const action='.studio-chat-turn[data-turn-id="'+source.turnId+'"] [aria-label="将这轮 Chat 交接给 Work"]';
      await until('Boolean(document.querySelector('+JSON.stringify(action)+'))',18000);
      await click(action);
      const dialog='dialog[aria-label="确认 Chat 到 Work 交接"]';
      await until('document.querySelector('+JSON.stringify(dialog)+')?.open===true');
      check(await evaluate('document.querySelector(".chat-work-confirm")?.textContent?.includes("2 个完成")'),
        "Real two-Sub result is missing from the operator confirmation");
      check(await evaluate('document.querySelector(".chat-work-confirm-goal")?.textContent?.includes("正式 RoAgent")'),
        "Real original user task is absent from confirmation");
      await screenshot("P03-live-sub-confirmation-before-cancel.png");
      await click(dialog+' button[type="button"]');
      await until('!document.querySelector('+JSON.stringify(dialog)+')');
      check((await api("/studio/work/handoffs"+worktreeQuery)).length===0&&
        (await api("/studio/terminals")).length===0,
        "Cancelling the production Chat handoff caused a real side effect");
      await click(action);
      await until('document.querySelector('+JSON.stringify(dialog)+')?.open===true');
      await click(dialog+' button[type="submit"]');
      await until('document.querySelector(".studio-mode-switch button:nth-child(2)")?.getAttribute("aria-pressed")==="true"',16000);
      await until('Boolean(document.querySelector(".studio-work-handoff-toggle"))',16000);
      check(await evaluate('!document.querySelector(".studio-work-handoff-panel")'),
        "Production Work should start with the source inspector collapsed");
      await click('[aria-label="查看交接详情"]');
      await until('document.querySelector(".studio-work-source-evidence")?.textContent?.includes("2 个完成")',16000);
      const after=await api("/studio/work/handoffs"+worktreeQuery);
      const record=after.find(item=>item.source_turn_id===source.turnId);
      check(after.length===1&&record?.status==="prepared"&&record.terminal_id===null&&
        record.source_conversation_id===source.conversationId,
        "Production Work proposal did not bind the exact real Chat source");
      check((await api("/studio/terminals")).length===0&&
        JSON.stringify(await api("/events"))===beforeRuntime,
        "Preparing Work unexpectedly created a terminal or changed Runtime Task");
      check(await evaluate('document.querySelector(".studio-work-handoff-goal")?.textContent?.includes("正式 RoAgent")'),
        "Work did not render the real saved user goal");
      const receipt={kind:"production_chat_work_prepared",
        sourceConversationId:source.conversationId,sourceTurnId:source.turnId,
        handoffId:record.id,status:record.status,sourceBound:true,
        twoSubEvidenceVisible:true,terminalCount:0,runtimeEventsUnchanged:true,
        screenshot:await screenshot("P04-live-work-prepared.png"),
        rendererErrors,observedAt:new Date().toISOString()};
      fs.writeFileSync(path.join(evidence,"P04-handoff-receipt.json"),JSON.stringify(receipt,null,2));
      console.log("LIVE_PRODUCTION_CHAT_WORK_PREPARED=PASS",JSON.stringify(receipt));
    }
    if(mode==="terminal"){
      const receiptPath=process.env.ROAGENT_LIVE_HANDOFF_RECEIPT;
      check(receiptPath&&fs.existsSync(receiptPath), "Exact prepared production handoff receipt required");
      const source=JSON.parse(fs.readFileSync(receiptPath,"utf8"));
      check(source.kind==="production_chat_work_prepared"&&source.status==="prepared"&&
        source.sourceBound&&source.twoSubEvidenceVisible&&source.terminalCount===0,
        "Source handoff receipt is not an authorized prepared state");
      const worktreeQuery="?worktree="+encodeURIComponent("E:/roagent");
      const list=await api("/studio/work/handoffs"+worktreeQuery);
      const record=list.find(item=>item.id===source.handoffId);
      check(list.length===1&&record?.status==="prepared"&&
        record.source_conversation_id===source.sourceConversationId&&
        record.source_turn_id===source.sourceTurnId&&
        (await api("/studio/terminals")).length===0,
        "Expected exact pending handoff and zero real terminals");
      const beforeRuntime=JSON.stringify(await api("/events"));
      if(snap.mode!=="Work"){
        check(snap.mode==="Chat"&&snap.draftLength===0,
          "Unexpected active desktop mode or unsaved draft; not switching");
        await click(".studio-mode-switch button:nth-child(2)");
        await until('document.querySelector(".studio-mode-switch button:nth-child(2)")?.getAttribute("aria-pressed")==="true"',12000);
      }
      await until('Boolean(document.querySelector(".studio-work-handoff-toggle"))',16000);
      if(!await evaluate('Boolean(document.querySelector(".studio-work-source-evidence"))')){
        await click('[aria-label="查看交接详情"]');
      }
      await until('document.querySelector(".studio-work-source-evidence")?.textContent?.includes("2 个完成")',16000);
      await click('[aria-label="收起交接详情"]');
      console.log("LIVE_TERMINAL_STEP=SOURCE_CONFIRMED");
      await click('[aria-label="创建交接终端"]');
      const dialog='dialog[aria-label="确认启动 Work 终端"]';
      await until('document.querySelector('+JSON.stringify(dialog)+')?.open===true');
      check((await api("/studio/terminals")).length===0,"Opening terminal confirmation created an unintended PTY");
      await screenshot("P05-terminal-confirmation-before-cancel.png");
      await click(dialog+' button[type="button"]');
      await until('!document.querySelector('+JSON.stringify(dialog)+')');
      check((await api("/studio/terminals")).length===0,
        "Cancelling terminal confirmation created a real PTY");
      console.log("LIVE_TERMINAL_STEP=CANCEL_SAFE");
      await click('[aria-label="创建交接终端"]');
      await until('document.querySelector('+JSON.stringify(dialog)+')?.open===true');
      await click(dialog+' button[type="submit"]');
      await until('document.querySelector(".studio-work-handoff-state")?.textContent?.includes("已关联")',22000);
      const terminals=await api("/studio/terminals");
      const attached=(await api("/studio/work/handoffs"+worktreeQuery))[0];
      check(terminals.length===1&&terminals[0].running&&terminals[0].preset==="powershell"&&
        attached.id===record.id&&attached.status==="attached"&&
        attached.terminal_id===terminals[0].terminal_id,
        "Exactly one running, source-bound PowerShell must be attached");
      const ownedTerminal=terminals[0].terminal_id;
      console.log("LIVE_TERMINAL_STEP=EXACTLY_ONE_ATTACHED",ownedTerminal);
      await screenshot("P06-real-owned-pty-attached.png");
      const outputRoute="/studio/terminals/"+encodeURIComponent(ownedTerminal)+"/output";
      let shellBuffer="",cursor=0,ready=false;
      const readyLimit=Date.now()+25000;
      while(Date.now()<readyLimit){
        const packet=await api(outputRoute+"?cursor="+cursor);
        cursor=packet.cursor;shellBuffer+=packet.output;
        if(/PS [^\r\n]{1,240}> ?/.test(shellBuffer)){ready=true;break;}
        check(packet.running,"Real Work PTY exited before its prompt");
        await new Promise(resolve=>setTimeout(resolve,350));
      }
      check(ready,"Real Work PowerShell did not reach a ready prompt");
      // This operator-selected constant is NOT copied from Chat/model text.
      // It writes only to the owned PowerShell output stream.
      const mark="ROAGENT_PRODUCTION_WORK_20261017";
      await mutate("POST","/studio/terminals/"+encodeURIComponent(ownedTerminal)+"/input",{
        data:"Write-Output '"+mark+"_PASS'\r",
      });
      let outcome="pending";
      const outputLimit=Date.now()+18000;
      while(Date.now()<outputLimit){
        const packet=await api(outputRoute+"?cursor="+cursor);
        cursor=packet.cursor;shellBuffer+=packet.output;
        outcome=gateOutcome(shellBuffer,mark);
        if(outcome!=="pending")break;
        check(packet.running,"Real Work PTY died during harmless verification command");
        await new Promise(resolve=>setTimeout(resolve,300));
      }
      check(outcome==="passed","PowerShell execution output was not independently observed");
      console.log("LIVE_TERMINAL_STEP=OUTPUT_VERIFIED");
      await screenshot("P07-real-pty-output-verified.png");
      await click('[aria-label="记录 Work 验收"]');
      await until(`Boolean(document.querySelector('textarea[aria-label="Work 验收说明"]'))`);
      const note="经用户授权的代理正式 UI 验收：已确认唯一 PowerShell 启动、两个真实 Sub 来源、终端只读输出标记；未执行模型指令，也未改写 Runtime Task。";
      await click('textarea[aria-label="Work 验收说明"]');
      await cdp("Input.insertText",{text:note});
      await until(`document.querySelector('button[aria-label="提交 Work 验收"]')?.disabled===false`);
      await click('button[aria-label="提交 Work 验收"]');
      await until('document.querySelector(".studio-work-handoff")?.textContent?.includes("已记录人工验收")',14000);
      const reviewed=(await api("/studio/work/handoffs"+worktreeQuery))[0];
      check(reviewed.id===record.id&&reviewed.status==="reviewed"&&
        reviewed.terminal_id===ownedTerminal&&reviewed.output_sha256?.length===64,
        "Durable reviewed state is missing its terminal output SHA256");
      console.log("LIVE_TERMINAL_STEP=DURABLE_REVIEWED");
      await screenshot("P08-live-reviewed-work.png");
      // Observe across a real frontend reload, with no new Chat or terminal commands.
      const previous=await evaluate("performance.timeOrigin");
      await cdp("Page.reload",{ignoreCache:true});
      await until("performance.timeOrigin!=="+previous+
        '&&document.querySelector(".studio-work-handoff")?.textContent?.includes("已记录人工验收")',18000);
      check((await api("/studio/terminals")).length===1,
        "Frontend reload lost or restarted the verified owned PowerShell");
      await screenshot("P09-reviewed-after-reload.png");
      // Cleanup is strictly limited to the exact test-owned terminal created above.
      await mutate("DELETE","/studio/terminals/"+encodeURIComponent(ownedTerminal));
      const endTerminals=await api("/studio/terminals");
      const lasting=(await api("/studio/work/handoffs"+worktreeQuery))[0];
      check(endTerminals.length===0&&lasting.id===record.id&&lasting.status==="reviewed"&&
        JSON.stringify(await api("/events"))===beforeRuntime,
        "Test cleanup altered the durable review, leaked a PTY or mutated Runtime Core");
      const receipt={kind:"real_production_chat_work_reviewed",
        sourceConversationId:source.sourceConversationId,sourceTurnId:source.sourceTurnId,
        handoffId:record.id,terminalId:ownedTerminal,ptyReadiness:true,
        terminalOutputGate:"passed",reviewStatus:lasting.status,
        outputSha256:lasting.output_sha256,terminalsAfterCleanup:0,
        runtimeEventsUnchanged:true,rendererErrors,observedAt:new Date().toISOString()};
      fs.writeFileSync(path.join(evidence,"P10-live-work-reviewed-receipt.json"),JSON.stringify(receipt,null,2));
      console.log("LIVE_PRODUCTION_CHAT_WORK_REVIEWED=PASS",JSON.stringify(receipt));
    }
  } finally {
    ws.close();
  }
}
main().catch(error => {
  console.error("LIVE_ROAGENT_INSPECTION_FAILED", error.message);
  process.exitCode = 1;
});
