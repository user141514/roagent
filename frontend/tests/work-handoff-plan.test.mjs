import assert from "node:assert/strict";
import test from "node:test";
import {buildChatWorkIntent,terminalCreationKey,sourceWorkSummary} from "../src/work-handoff-plan.ts";

const now="2026-10-17T00:00:00Z";
const action=(seq,kind,agent_id,data={})=>({
  seq,kind,text:"",conversation_id:"conv1",turn_id:"turn_ok",
  created_at:now,data:{agent_id,...data},
});
const turns=[{id:"turn_ok",text:"Produce a feature description",
  reply:"The feature description is supported by read-only evidence.",
  status:"completed",error_code:null,model_id:"deepseek-flash",
  created_at:now,execution_scope:"workspace",allow_delegation:true}];
const activity=[
  action(1,"agent.started","main",{name:"Main"}),
  action(2,"agent.started","child1",{name:"Code",parent_agent_id:"main"}),
  action(3,"agent.started","child2",{name:"Work",parent_agent_id:"main"}),
  action(4,"tool.completed","child1",{call_id:"a",name:"read_workspace_file",
    result:{ok:true,evidence_id:"ev_1"}}),
  action(5,"agent.completed","child1",{name:"Code",parent_agent_id:"main",
    evidence_ids:["ev_1"],partial:false}),
  action(6,"agent.failed","child2",{name:"Work",parent_agent_id:"main",
    error_code:"budget_exceeded"}),
];
function hist(){return {conversation:{id:"conv1",worktree:"E:\\roagent"},turns,activity,event_cursor:6};}

test("immutable Chat turn produces stable idempotent proposal with scoped provenance",()=>{
  const a=buildChatWorkIntent(hist(),"turn_ok","E:/roagent");
  assert.ok(a);
  const b=buildChatWorkIntent(hist(),"turn_ok","E:/roagent");
  assert.deepEqual(a,b);
  assert.equal(a.request_id,"chat-work-v1-turn_ok");
  assert.equal(a.source_conversation_id,"conv1");
  assert.equal(a.source_turn_id,"turn_ok");
  assert.equal(a.source_goal,"Produce a feature description");
  assert.ok(a.task_text.includes("Produce a feature description"));
  assert.ok(a.task_text.includes("手动"));
  assert.ok(a.summary.partial);
  assert.equal(a.summary.children.length,2);
  assert.equal(a.summary.successfulChildren,1);
  assert.equal(a.summary.failedChildren,1);
  assert.equal(a.summary.toolCount,1);
});

test("cancelling, mismatched worktree, and nonexistent turn cannot be handed off",()=>{
  assert.equal(buildChatWorkIntent(hist(),"turn_ok","D:/roagent"),null);
  assert.equal(buildChatWorkIntent(hist(),"wrong","E:/roagent"),null);
  for(const status of ["queued","running","cancelling","cancelled"]){
    const h=hist();h.turns=[{...turns[0],status}];
    assert.equal(buildChatWorkIntent(h,"turn_ok","E:/roagent"),null);
  }
});

test("failure and uncertainty are explicitly indicated rather than called completed",()=>{
  const h=hist();h.turns=[{...turns[0],status:"unknown",reply:"partial text"}];
  const p=buildChatWorkIntent(h,"turn_ok","E:/roagent");
  assert.ok(p.summary.partial);
  assert.match(p.task_text,/未确认/);
  assert.match(p.task_text,/只作为待核实/);
});

test("workspace proposal is bounded and independent of random runtime state",()=>{
  const h=hist();h.turns=[{...turns[0],text:"Q".repeat(6000),reply:"R".repeat(30000)}];
  const p=buildChatWorkIntent(h,"turn_ok","E:/roagent");
  assert.ok(p.task_text.length<4000);
  assert.equal(p.source_goal.length,281);
  assert.ok(p.source_goal.endsWith("…"));
  assert.equal(buildChatWorkIntent(h,"turn_ok","E:/roagent").task_text,p.task_text);
});

test("Work terminal uses one key per handoff incarnation; lost one is separately confirmed",()=>{
  const base={id:"handoff_123",previous_terminal_id:null};
  assert.equal(terminalCreationKey(base),"handoff-term-handoff_123");
  assert.equal(terminalCreationKey(base),terminalCreationKey({...base}));
  assert.notEqual(terminalCreationKey(base),
    terminalCreationKey({...base,previous_terminal_id:"term_old"}));
});

test("Work source projection separates model-reported content from durable tool events",()=>{
  const summary=sourceWorkSummary(hist(),"turn_ok");
  assert.equal(summary.children.length,2);
  assert.ok(summary.partial);
  assert.equal(summary.toolCount,1);
  assert.equal(summary.status,"completed");
});
