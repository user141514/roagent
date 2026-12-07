import { useMemo } from 'react';
import { Check, Clock3, Wrench, Users, CircleAlert } from 'lucide-react';
import type { ChatEvent } from '../native-chat-stream';
import { projectNativeActivity, type ActivityState } from '../native-chat-activity';
const labels:Record<ActivityState,string>={running:'执行中',completed:'已确认',partial:'部分证据',failed:'失败',cancelled:'已停止',unknown:'结果未确认'};
const names:Record<string,string>={list_drives:'读取盘符容量',inspect_directory:'扫描目录构成',read_workspace_file:'读取工作区文件',delegate:'委派子智能体'};
const gib=(value:unknown)=>typeof value==='number'?(value/1073741824).toFixed(2):'—';
function Result({value}:{value:Record<string,unknown>}){
  if(Array.isArray(value.volumes))return <div className="native-evidence-table"><table><thead><tr><th>盘符</th><th>总容量 GiB</th><th>已用 GiB</th><th>剩余 GiB</th></tr></thead>
    <tbody>{value.volumes.map((v,i)=>{const row=v as Record<string,unknown>;return <tr key={i}><td>{String(row.root)}</td><td>{gib(row.total_bytes)}</td><td>{gib(row.used_bytes)}</td><td>{gib(row.free_bytes)}</td></tr>;})}</tbody></table></div>;
  if(Array.isArray(value.top_directories))return <><p className="native-evidence-note">{value.complete===true?'范围内扫描完成':'有限扫描，不能视为整个磁盘占用'} · {String(value.entries_scanned??0)} 项 · {String(value.elapsed_seconds??0)} 秒</p>
    <div className="native-evidence-table"><table><thead><tr><th>目录</th><th>已观察逻辑大小 GiB</th></tr></thead><tbody>{value.top_directories.map((v,i)=>{const row=v as Record<string,unknown>;return <tr key={i}><td>{String(row.name)}</td><td>{gib(row.logical_bytes)}</td></tr>;})}</tbody></table></div>
    <p className="native-evidence-note">跳过链接 {String(value.skipped_links??0)}；不可访问 {String(value.inaccessible_entries??0)}。逻辑文件大小不等于卷实际分配空间。</p></>;
  return <pre>{JSON.stringify(value,null,2).slice(0,18000)}</pre>;
}
export function NativeChatActivity({events,turnId,status}:{events:ChatEvent[];turnId:string;status:string}){
  const {agents,tools}=useMemo(()=>projectNativeActivity(events,turnId,status),[events,turnId,status]);
  if(!agents.length&&!tools.length)return null;
  const children=agents.filter(a=>a.parent);const partial=agents.some(a=>a.state==='partial');
  return <section className="native-chat-activity" aria-label="本轮真实执行记录">
    <header><Wrench size={15} aria-hidden="true"/><strong>执行记录</strong><span>{tools.length} 次工具 · {children.length} 个子智能体{partial?' · 包含部分结果':''}</span></header>
    {children.length?<div className="native-child-grid">{children.map(agent=><details key={agent.id} className={'native-child '+agent.state} data-agent-id={agent.id}>
      <summary><Users size={14} aria-hidden="true"/><strong>{agent.name}</strong><span>{labels[agent.state]}</span></summary>
      <small>{agent.model}</small><p>{agent.summary||'等待本子智能体的结果；不从主智能体文字推断完成。'}</p>
    </details>)}</div>:null}
    <div className="native-tool-list">{tools.map(tool=><details key={tool.id} className={'native-tool '+tool.state} data-tool-name={tool.name} data-tool-state={tool.state}>
      <summary>{tool.state==='completed'?<Check size={14} aria-hidden="true"/>:tool.state==='running'?<Clock3 size={14} aria-hidden="true"/>:<CircleAlert size={14} aria-hidden="true"/>}
        <strong>{names[tool.name]||tool.name}</strong><span className="native-tool-target">{typeof tool.arguments.path==='string'?tool.arguments.path:''}</span><span>{labels[tool.state]}</span></summary>
      <div className="native-tool-detail"><p>执行者：{agents.find(a=>a.id===tool.agent)?.name||tool.agent}</p>
        {tool.result?<Result value={tool.result}/>:<p>已记录调用；尚未取得工具返回。</p>}
        {tool.result?.evidence_id?<small>证据：{String(tool.result.evidence_id)} · {String(tool.result.observed_at??'')}</small>:null}
      </div>
    </details>)}</div>
  </section>;
}
