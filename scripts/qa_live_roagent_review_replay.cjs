"use strict";
/** Probe a completed formal Chat→Work review without the closed PTY.
 * Uses Node's UTF-8 fetch parser. Windows PowerShell 5 Invoke-RestMethod may
 * decode application/json without charset using a legacy code page, changing
 * Chinese review_note and producing a false "review cannot be overwritten".
 * This probe must never create a terminal, send a model request or mutate
 * the accepted review; POST retries must be exactly idempotent.
 */
const fs=require("node:fs");
const path=require("node:path");
const assert=require("node:assert/strict");
const port=Number(process.env.ROAGENT_LIVE_API_PORT);
const receiptFile=process.env.ROAGENT_LIVE_WORK_REVIEW_RECEIPT;
const dir=process.env.ROAGENT_LIVE_EVIDENCE_DIR;
assert(Number.isInteger(port)&&port>=1024&&port<=65535,"Exact localhost API port required");
assert(receiptFile&&dir,"Expected review receipt and evidence directory required");
const expected=JSON.parse(fs.readFileSync(receiptFile,"utf8"));
assert.equal(expected.kind,"real_production_chat_work_reviewed");
assert.equal(expected.reviewStatus,"reviewed");
assert.equal(expected.terminalsAfterCleanup,0);
const base="http://127.0.0.1:"+port;
async function read(url,token){
  const response=await fetch(base+url,{headers:token?{"X-RoAgent-Terminal-Key":token}:{},
    signal:AbortSignal.timeout(8000)});
  assert.equal(response.status,200,"Expected authorized GET: "+url);
  return response.json();
}
async function review(id,token,payload){
  const response=await fetch(base+"/studio/work/handoffs/"+encodeURIComponent(id)+"/review",{
    method:"POST",headers:{"X-RoAgent-Terminal-Key":token,"Content-Type":"application/json; charset=utf-8"},
    body:JSON.stringify(payload),signal:AbortSignal.timeout(8000)});
  return {status:response.status,result:await response.json()};
}
async function main(){
  const {token}=await read("/studio/terminal-access");
  assert.equal(typeof token,"string");
  const config=await read("/studio/chat/config",token);
  assert.equal(config.work_handoff_protocol_version,1);
  const param="?worktree="+encodeURIComponent("E:/roagent");
  const [original]=await read("/studio/work/handoffs"+param,token);
  assert.equal(original.id,expected.handoffId);
  assert.equal(original.source_turn_id,expected.sourceTurnId);
  assert.equal(original.terminal_id,expected.terminalId);
  assert.equal(original.status,"reviewed");
  assert.equal(original.output_sha256,expected.outputSha256);
  assert.equal((await read("/studio/terminals",token)).length,0);
  const beforeEvents=JSON.stringify(await read("/events",token));
  const payload={terminal_id:original.terminal_id,note:original.review_note};
  const replay=await review(original.id,token,payload);
  assert.equal(replay.status,200,"Exact replay must return original receipt without live PTY");
  assert.deepEqual(replay.result,original,"Identical replay must preserve the entire durable record");
  const mismatch=await review(original.id,token,{...payload,note:payload.note+" TEST_MISMATCH"});
  assert.equal(mismatch.status,409,"A changed review note must be rejected");
  const [after]=await read("/studio/work/handoffs"+param,token);
  assert.deepEqual(after,original,"Replay and conflict must leave the SQLite row unchanged");
  assert.equal((await read("/studio/terminals",token)).length,0);
  assert.equal(JSON.stringify(await read("/events",token)),beforeEvents);
  const result={kind:"formal_review_replay_after_pty_closed",handoffId:original.id,
    stableTerminalId:original.terminal_id,sourceTurnId:original.source_turn_id,
    originalReviewNoteCharacters:original.review_note.length,
    replayStatus:replay.status,conflictStatus:mismatch.status,
    digestUnchanged:true,terminalCount:0,runtimeEventsUnchanged:true,
    observedAt:new Date().toISOString()};
  fs.mkdirSync(dir,{recursive:true});
  fs.writeFileSync(path.join(dir,"P11-review-replay-receipt.json"),JSON.stringify(result,null,2));
  console.log("LIVE_REVIEW_REPLAY_AFTER_PTY_CLOSED=PASS",JSON.stringify(result));
}
main().catch(error=>{
  console.error("LIVE_REVIEW_REPLAY_GATE_FAILED",error.message);
  process.exitCode=1;
});
