import type { ChatEvent } from './native-chat-stream';
export type ActivityState='running'|'completed'|'partial'|'failed'|'cancelled'|'unknown';
export type AgentActivity={id:string;parent:string|null;name:string;model:string;state:ActivityState;summary:string};
export type ToolActivity={id:string;agent:string;name:string;state:ActivityState;arguments:Record<string,unknown>;result:Record<string,unknown>|null};
const text=(v:unknown)=>typeof v==='string'?v:'';
export function projectNativeActivity(events:ChatEvent[],turn:string,status:string):{agents:AgentActivity[];tools:ToolActivity[]}{
  const agents=new Map<string,AgentActivity>();const tools=new Map<string,ToolActivity>();
  for(const event of events){
    if(event.turn_id!==turn||!event.data)continue;
    const d=event.data;const agent=text(d.agent_id);if(!agent)continue;
    if(['agent.started','agent.completed','agent.failed','agent.cancelled','agent.unknown'].includes(event.kind)){
      const prior=agents.get(agent);
      const state:ActivityState=event.kind==='agent.started'?'running':
        event.kind==='agent.completed'?(d.partial===true?'partial':'completed'):
          event.kind==='agent.cancelled'?'cancelled':event.kind==='agent.failed'?'failed':'unknown';
      agents.set(agent,{id:agent,parent:text(d.parent_agent_id)||null,name:text(d.name)||prior?.name||agent,
        model:text(d.model)||prior?.model||'',state,summary:text(d.summary)||prior?.summary||''});
    }
    if(['tool.started','tool.completed','tool.failed','tool.cancelled','tool.unknown'].includes(event.kind)){
      const call=text(d.call_id);if(!call)continue;const id=agent+':'+call;const prior=tools.get(id);
      const result=d.result&&typeof d.result==='object'?d.result as Record<string,unknown>:prior?.result??null;
      tools.set(id,{id,agent,name:text(d.name)||prior?.name||'工具',
        arguments:d.arguments&&typeof d.arguments==='object'?d.arguments as Record<string,unknown>:prior?.arguments??{},result,
        state:event.kind==='tool.started'?'running':event.kind==='tool.failed'?'failed':
          event.kind==='tool.cancelled'?'cancelled':event.kind==='tool.unknown'?'unknown':
          result?.complete===false||result?.partial===true?'partial':'completed'});
    }
  }
  if(['completed','failed','unknown','cancelled'].includes(status)){
    const residual:ActivityState=status==='cancelled'?'cancelled':'unknown';
    for(const row of [...agents.values(),...tools.values()])if(row.state==='running')row.state=residual;
  }
  return {agents:[...agents.values()],tools:[...tools.values()]};
}
