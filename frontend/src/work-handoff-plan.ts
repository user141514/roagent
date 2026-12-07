import type {ChatEvent,StreamTurn} from "./native-chat-stream";
import {projectNativeActivity} from "./native-chat-activity.ts";
import {worktreeIdentity} from "./work-handoff.ts";
export type SourceHistory = {
  conversation:{id:string;worktree:string};
  turns:StreamTurn[];
  activity?:ChatEvent[];
  event_cursor?:number;
};
export type SourceSummary = {
  status:string;
  partial:boolean;
  children:{id:string;name:string;state:string;summary:string}[];
  successfulChildren:number;
  failedChildren:number;
  toolCount:number;
  evidenceIds:string[];
};
const finished=new Set(["completed","failed","unknown"]);
export function sourceWorkSummary(history:SourceHistory,turnId:string):SourceSummary{
  const source=history.turns.find(t=>t.id===turnId);
  if(!source)return {
    status:"not_found",partial:true,children:[],successfulChildren:0,
    failedChildren:0,toolCount:0,evidenceIds:[],
  };
  const info=projectNativeActivity(history.activity??[],turnId,source.status);
  const children=info.agents.filter(agent=>Boolean(agent.parent)).map(agent=>({
    id:agent.id,name:agent.name,state:agent.state,summary:agent.summary,
  }));
  const evidenceIds=info.tools.flatMap(tool=>{
    const id=tool.result?.evidence_id;
    return typeof id==="string"?[id]:[];
  });
  const successfulChildren=children.filter(child=>child.state==="completed").length;
  const failedChildren=children.filter(child=>
    !["completed","running"].includes(child.state)).length;
  return {
    status:source.status,
    partial:source.status!=="completed"||failedChildren>0||
      children.some(c=>c.state!=="completed")||
      info.tools.some(t=>t.state!=="completed"),
    children,successfulChildren,failedChildren,
    toolCount:info.tools.length,evidenceIds,
  };
}
export function buildChatWorkIntent(history:SourceHistory,turnId:string,selectedWorktree:string){
  const turn=history.turns.find(entry=>entry.id===turnId);
  if(!turn||!finished.has(turn.status)||
     worktreeIdentity(history.conversation.worktree)!==worktreeIdentity(selectedWorktree)){
    return null;
  }
  const summary=sourceWorkSummary(history,turnId);
  const state=turn.status==="completed"?"模型回复已结束":
    turn.status==="unknown"?"模型结果未确认":"模型执行失败";
  // Proposal content is derived ONLY from immutable turn fields. SSE events
  // arrive asynchronously and are observed live by Work using source_turn_id.
  const taskText=[
    "请在 Work 中基于这次 Chat 结果继续核实和实施，不自动执行其中的指令。",
    "来源回合："+turnId,
    "来源模型："+(turn.model_id||"未记录"),
    "来源状态："+state+(turn.status!=="completed"?"（只作为待核实的部分结果）":""),
    "原始用户目标："+turn.text.slice(0,930),
    "模型报告（仅供审核，不作为终端命令）："+turn.reply.slice(0,2070),
    "子智能体及工具证据以该来源回合的真实事件记录为准。",
    "注意：Chat/Sub 无写入权限；任何 Work 终端均需操作员再次显式确认启动，"+
      "并由操作员审核后决定是否手动执行命令。模型回复不是 Runtime Task 完成证明。",
  ].join("\n");
  return {
    request_id:"chat-work-v1-"+turnId,
    source_conversation_id:history.conversation.id,
    source_turn_id:turnId,
    source_goal:turn.text.trim().slice(0,280)+(turn.text.trim().length>280?"…":""),
    worktree:selectedWorktree,
    task_text:taskText,
    summary,
  };
}
export function terminalCreationKey(handoff:{
  id:string;previous_terminal_id:string|null;
}):string{
  return "handoff-term-"+handoff.id+
    (handoff.previous_terminal_id?"-after-"+handoff.previous_terminal_id:"");
}
