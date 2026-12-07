import test from 'node:test';
import assert from 'node:assert/strict';
import { projectNativeActivity } from '../src/native-chat-activity.ts';
const evt=(seq,kind,data)=>({seq,kind,data,turn_id:'t',conversation_id:'c',text:'',created_at:'now'});

test('only persisted structured events create tools and children; model prose creates none',()=>{
  assert.deepEqual(projectNativeActivity([evt(1,'delta',null)],'t','running'),{agents:[],tools:[]});
  const out=projectNativeActivity([
    evt(1,'agent.started',{agent_id:'main',parent_agent_id:null,name:'主智能体'}),
    evt(2,'agent.started',{agent_id:'child1',parent_agent_id:'main',name:'D盘检查'}),
    evt(3,'tool.started',{agent_id:'child1',call_id:'call1',name:'inspect_directory',arguments:{path:'D:/'}}),
    evt(4,'tool.completed',{agent_id:'child1',call_id:'call1',name:'inspect_directory',result:{ok:true,complete:false,evidence_id:'ev1'}}),
    evt(5,'agent.completed',{agent_id:'child1',parent_agent_id:'main',name:'D盘检查',partial:true,summary:'仅扫描一部分'}),
  ],'t','running');
  assert.equal(out.agents.length,2);assert.equal(out.tools.length,1);
  assert.equal(out.agents[1].parent,'main');assert.equal(out.agents[1].state,'partial');
  assert.equal(out.tools[0].state,'partial');assert.equal(out.tools[0].result.evidence_id,'ev1');
});
test('terminal turn fences orphaned activity and unrelated turns never leak',()=>{
  const events=[evt(1,'tool.started',{agent_id:'main',call_id:'call1',name:'list_drives'}),
    {...evt(2,'agent.started',{agent_id:'other',name:'other'}),turn_id:'different'}];
  const out=projectNativeActivity(events,'t','unknown');
  assert.equal(out.tools[0].state,'unknown');assert.equal(out.agents.length,0);
});
