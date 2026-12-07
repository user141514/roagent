import test from 'node:test';
import assert from 'node:assert/strict';
import {projectObservation} from '../src/observation-projection.ts';

test('native tool receipts and actual child lifecycles are visible without leaking raw tool text',()=>{
  const event=(seq,kind,data)=>({seq,kind,data,conversation_id:'c',turn_id:'t',text:'',created_at:'2026-10-17T00:00:00Z'});
  const out=projectObservation({runtimeEvents:[],chatTurns:[],handoffs:[],terminals:[],chatEvents:[
    event(1,'agent.delta',{agent_id:'child1',text:'not a milestone'}),
    event(2,'agent.started',{agent_id:'child1',parent_agent_id:'main',name:'D盘检查'}),
    event(3,'tool.completed',{agent_id:'child1',name:'inspect_directory',result:{ok:true,complete:false,evidence_id:'ev_real',text:'PRIVATE_TOOL_CONTENT'}}),
  ]});
  assert.equal(out.length,2);
  assert.ok(out.some(r=>r.title.includes('子智能体')));
  assert.ok(out.some(r=>r.title.includes('部分')));
  assert.ok(out.some(r=>r.reference.includes('ev_real')));
  assert.equal(JSON.stringify(out).includes('PRIVATE_TOOL_CONTENT'),false);
});
