import {useCallback,useEffect,useRef,useState} from 'react';
import {MessageSquarePlus,Send,Settings2,Square,Users,ChevronDown} from 'lucide-react';
import type {StudioWorktree} from '../studio-projection';
import type {WorkHandoff} from '../work-handoff';
import {chatSendScope,draftAfterAcceptedSend,pendingChatSend,type PendingChatSend} from '../chat-send-identity';
import {applyChatEvent,preferChatSnapshot,followChatEvents,type StreamTurn,type ChatEvent,type StreamStatus} from '../native-chat-stream';
import {ApiConnectionDialog,type ApiChatConfig} from './api-connection-dialog';
import {effectiveApiModel,modelOptionLabels,catalogModelUnavailable} from '../api-model-choice';
import {ChatMarkdown} from './chat-markdown';
import {NativeChatActivity} from './native-chat-activity';
import {WatercolorMark} from './watercolor-mark';
import {buildChatWorkIntent} from "../work-handoff-plan";
import {ChatWorkHandoffDialog} from "./chat-work-handoff-dialog";
import '../native-chat.css';
import '../api-chat.css';

type Conversation={id:string;provider:string;worktree:string;title:string;model_id:string|null;
  api_base_url?:string|null;api_protocol?:string|null};
type History={conversation:Conversation;turns:StreamTurn[];event_cursor?:number;activity?:ChatEvent[]};
const terminal=new Set(['completed','failed','unknown','cancelled']);
async function checked<T>(response:Response):Promise<T>{
  const body=await response.json().catch(()=>({}));
  if(!response.ok)throw Error(typeof body.detail==='string'?body.detail:'本机请求失败（HTTP '+response.status+'）');
  return body as T;
}
function errorText(turn:StreamTurn):string{
  if(turn.status==='unknown')return '执行结果未确认。已保存的输出和工具记录仍在，不会自动重发。';
  if(turn.error_code==='authentication_failed')return 'API Key 或模型权限未通过。请检查 API 设置；无需登录外部 CLI。';
  if(turn.error_code==='rate_limited')return 'API 请求频率受限；本轮没有自动重试。';
  if(turn.error_code==='quota_exceeded')return '官方 API 项目可能没有可用额度或余额。请检查平台账单。';
  if(turn.error_code==='protocol_mismatch')return 'API 地址与协议不匹配。DeepSeek /anthropic 应使用 Anthropic Messages，请进入 API 设置保存正确协议。';
  if(turn.error_code==='provider_unavailable')return '模型 ID、请求协议或服务路由不可用。请进入 API 设置检查服务地址与协议是否匹配。';
  if(turn.error_code==='network_unavailable')return 'API 连接失败。请检查服务地址和网络，已有工具证据保留。';
  if(turn.error_code==='budget_exceeded')return '本轮达到执行预算，已取得的结果保留。';
  return '模型服务未确认本轮完成。可在 API 设置中验证密钥与模型可见性；不会自动重发。';
}

export function StudioChat({selectedTree,onHandoff,settingsRequestId=0,onSettingsClosed}:{
  selectedTree:StudioWorktree|null;onHandoff:(item:WorkHandoff)=>void;
  settingsRequestId?:number;onSettingsClosed?:()=>void;
}){
  const [token,setToken]=useState('');const [config,setConfig]=useState<ApiChatConfig|null>(null);
  const [settings,setSettings]=useState(false);const [list,setList]=useState<Conversation[]>([]);
  const [id,setId]=useState<string|null>(null);const [history,setHistory]=useState<History|null>(null);
  const [draft,setDraft]=useState('');const [sub,setSub]=useState(false);const [disk,setDisk]=useState(false);
  const [modelChoice,setModelChoice]=useState('');
  const [availableModels,setAvailableModels]=useState<string[]>([]);
  const [catalogState,setCatalogState]=useState('checking');
  const [verifiedSavedModel,setVerifiedSavedModel]=useState<{scope:string;recognized:boolean}|null>(null);
  const [busy,setBusy]=useState(false);const [stopping,setStopping]=useState(false);
  const [handoffIntent,setHandoffIntent]=useState<ReturnType<typeof buildChatWorkIntent>>(null);
  const [handoffBusy,setHandoffBusy]=useState(false);
  const handoffGuard=useRef(false);
  const [notice,setNotice]=useState('');const [streamStatus,setStreamStatus]=useState<StreamStatus>('connecting');
  const activeId=useRef<string|null>(null);const revision=useRef(0);const live=useRef(true);
  const sending=useRef(false);const pending=useRef<PendingChatSend|null>(null);
  const viewport=useRef<HTMLDivElement>(null);const follow=useRef(true);
  const current=history?.conversation.id===id?history.conversation:list.find(c=>c.id===id);
  const oldHistory=Boolean(current&&current.provider!=='api_agent');
  const turn=history?.conversation.id===id?[...history.turns].reverse().find(t=>!terminal.has(t.status)):undefined;
  const running=Boolean(turn);const compatible=config?.api_chat_protocol_version===2;
  const workHandoffCompatible=config?.work_handoff_protocol_version===1;
  const routeChanged=Boolean(current?.provider==='api_agent'&&config&&(
    current.api_base_url!==config.base_url||current.api_protocol!==config.api_protocol));
  const resolvedModel=effectiveApiModel({
    choice:modelChoice,defaultModel:config?.model??'',
    available:availableModels,text:draft,sub,
  });
  const catalogScope=JSON.stringify([config?.base_url,config?.api_protocol,config?.model]);
  const savedModelRecognized=Boolean(verifiedSavedModel?.scope===catalogScope&&
    verifiedSavedModel.recognized);
  const catalogExcludesModel=catalogModelUnavailable({
    selectedModel:resolvedModel,savedModel:config?.model??'',available:availableModels,
    catalogConnected:catalogState==='connected',savedModelRecognized,
  });
  const modelLocked=busy||running||Boolean(pending.current);
  const configured=Boolean(config?.api_key_configured&&config?.model&&compatible);
  useEffect(()=>{if(settingsRequestId>0)setSettings(true);},[settingsRequestId]);
  useEffect(()=>{
    if(!token||!config?.api_key_configured){setVerifiedSavedModel(null);return;}
    const controller=new AbortController();
    setCatalogState('checking');setAvailableModels([]);setVerifiedSavedModel(null);
    void fetch('/studio/chat/connection-check',{
      signal:controller.signal,cache:'no-store',
      headers:{'X-RoAgent-Terminal-Key':token},
    }).then(checked<{
      status:string;available_models?:string[];key_accepted:boolean;model_listed:boolean;
    }>).then(result=>{
      if(controller.signal.aborted)return;
      setAvailableModels(Array.isArray(result.available_models)
        ?result.available_models:[]);
      setVerifiedSavedModel({scope:catalogScope,recognized:result.key_accepted&&result.model_listed});
      setCatalogState(result.key_accepted
        ?(result.available_models?.length?'connected':'empty'):result.status);
    }).catch(()=>{
      if(!controller.signal.aborted)setCatalogState('network_unavailable');
    });
    return ()=>controller.abort();
  },[token,config,catalogScope]);
  useEffect(()=>{
    if(!id||!history||history.conversation.id!==id)return;
    const recorded=[...history.turns].reverse().find(t=>Boolean(t.model_id))?.model_id;
    setModelChoice(prior=>prior||recorded||'');
  },[id,history?.conversation.id]);

  const loadHistory=useCallback(async(auth:string,identity:string)=>{
    const version=++revision.current;
    const snapshot=await checked<History>(await fetch('/studio/chat/conversations/'+encodeURIComponent(identity),{
      headers:{'X-RoAgent-Terminal-Key':auth},cache:'no-store'}));
    if(live.current&&activeId.current===identity&&revision.current===version){
      setHistory(previous=>preferChatSnapshot(previous,snapshot));
    }
    return snapshot;
  },[]);
  useEffect(()=>{
    live.current=true;const abort=new AbortController();
    void (async()=>{
      try{
        const access=await checked<{token:string}>(await fetch('/studio/terminal-access',{signal:abort.signal}));
        if(abort.signal.aborted)return;setToken(access.token);
        const c=await checked<ApiChatConfig>(await fetch('/studio/chat/config',{signal:abort.signal,
          headers:{'X-RoAgent-Terminal-Key':access.token}}));
        if(!abort.signal.aborted)setConfig(c);
      }catch{if(!abort.signal.aborted)setNotice('无法连接本机后端，当前没有发送任务。');}
    })();
    return ()=>{live.current=false;abort.abort();};
  },[]);
  useEffect(()=>{
    let cancelled=false;activeId.current=null;revision.current++;setId(null);setHistory(null);
    setModelChoice('');setList([]);
    if(!token||!selectedTree?.path)return;
    const query=new URLSearchParams({worktree:selectedTree.path});
    void fetch('/studio/chat/conversations?'+query,{headers:{'X-RoAgent-Terminal-Key':token}})
      .then(checked<Conversation[]>).then(items=>{
        if(cancelled)return;setList(items);const latest=items.find(c=>c.provider==='api_agent');
        if(latest){activeId.current=latest.id;setId(latest.id);}
      }).catch(()=>{if(!cancelled)setNotice('历史暂时无法读取；未重新发起任何任务。');});
    return ()=>{cancelled=true;};
  },[token,selectedTree?.path]);
  useEffect(()=>{
    if(!token||!id)return;const abort=new AbortController();const identity=id;follow.current=true;
    void (async()=>{
      try{
        const snapshot=await loadHistory(token,identity);
        if(abort.signal.aborted||activeId.current!==identity)return;
        await followChatEvents({conversationId:identity,token,after:snapshot.event_cursor??0,signal:abort.signal,
          onEvent:event=>{if(!abort.signal.aborted&&activeId.current===identity)setHistory(previous=>previous?applyChatEvent(previous,event):previous);},
          onStatus:status=>{if(!abort.signal.aborted)setStreamStatus(status);}});
      }catch{if(!abort.signal.aborted)setNotice('历史或事件流暂时不可用，重新选择该对话可补读；不会重发任务。');}
    })();
    return ()=>abort.abort();
  },[token,id,loadHistory]);
  useEffect(()=>{if(viewport.current&&follow.current)viewport.current.scrollTop=viewport.current.scrollHeight;},
    [history?.turns.at(-1)?.reply,history?.activity?.length]);

  function newChat(){
    activeId.current=null;revision.current++;setId(null);setHistory(null);pending.current=null;setNotice('');
    follow.current=true;
  }
  async function send(){
    const text=draft.trim();if(!text||!token||!selectedTree||busy||sending.current||running)return;
    if(!configured){setSettings(true);setNotice(compatible?'请先填写 API Key、服务地址和模型。':'前后端版本尚未对齐，请更新应用后再发送。');return;}
    if(oldHistory||routeChanged){setNotice('这是旧版或不同 API 路由的对话，请新建；已有历史不会被覆盖。');return;}
    if(catalogExcludesModel){setNotice('所选模型不在当前 Key 返回的目录中，请更换模型。');return;}
    const selectedForTurn=resolvedModel;
    sending.current=true;setBusy(true);setNotice('');follow.current=true;
    const scope=chatSendScope('api_agent',selectedTree.path,id,
      config!.base_url+':'+config!.api_protocol+':'+selectedForTurn+':'+disk+':'+sub);
    const request=pendingChatSend(pending.current,scope,text,()=>crypto.randomUUID());pending.current=request;
    try{
      let target=id;
      const headers={'Content-Type':'application/json','X-RoAgent-Terminal-Key':token};
      if(!target){
        const created=await checked<Conversation>(await fetch('/studio/chat/conversations',{method:'POST',headers,
          body:JSON.stringify({provider:'api_agent',worktree:selectedTree.path,request_id:request.createRequestId})}));
        target=created.id;activeId.current=target;setId(target);setList(items=>[created,...items.filter(i=>i.id!==target)]);
        request.scope=chatSendScope('api_agent',selectedTree.path,target,
          config!.base_url+':'+config!.api_protocol+':'+selectedForTurn+':'+disk+':'+sub);
      }
      await checked<StreamTurn>(await fetch('/studio/chat/conversations/'+encodeURIComponent(target)+'/turns',{
        method:'POST',headers,body:JSON.stringify({text,request_id:request.turnRequestId,
          execution_scope:disk?'local_storage':'workspace',allow_delegation:sub,
          model_id:selectedForTurn})}));
      pending.current=null;setDraft(previous=>draftAfterAcceptedSend(previous,text));
      await loadHistory(token,target).catch(()=>setNotice('任务已接收，事件流正在恢复；不要重复提交。'));
    }catch(e){setNotice((e instanceof Error?e.message:'请求未确认')+'。不会自动重发；保持原文再次发送会复用原请求身份。');}
    finally{sending.current=false;setBusy(false);}
  }
  function openWorkHandoff(turnId:string){
    if(!history||!selectedTree||!token||handoffGuard.current)return;
    if(!workHandoffCompatible){
      setNotice("当前后端尚未加载 Work 交接协议；请先安全重启 RoAgent。");
      return;
    }
    if(draft.trim()){
      setNotice("请先保存未发送的 Chat 草稿，再切换到 Work；不会自动丢弃草稿。");
      return;
    }
    const proposal=buildChatWorkIntent(history,turnId,selectedTree.path);
    if(!proposal){
      setNotice("此回合尚未结束、已取消，或来源工作区不一致；无法创建交接。");
      return;
    }
    setHandoffIntent(proposal);
    setNotice("");
  }
  async function confirmWorkHandoff(){
    const proposal=handoffIntent;
    if(!proposal||!token||handoffGuard.current)return;
    handoffGuard.current=true;setHandoffBusy(true);
    const headers={"X-RoAgent-Terminal-Key":token,"Content-Type":"application/json"};
    try{
      // Recover first: a lost POST response must not be converted into a
      // second logical Work request or a second terminal.
      const search=new URLSearchParams({worktree:proposal.worktree});
      const prior=await checked<WorkHandoff[]>(await fetch(
        "/studio/work/handoffs?"+search,{headers:{'X-RoAgent-Terminal-Key':token}},
      ));
      let matching=prior.find(item=>item.request_id===proposal.request_id);
      if(matching){
        if(matching.source_conversation_id!==proposal.source_conversation_id||
          matching.source_turn_id!==proposal.source_turn_id||
          matching.task_text!==proposal.task_text){
          throw Error("交接请求身份冲突；不能把同一来源回合改绑到其他工作。");
        }
      }else{
        matching=await checked<WorkHandoff>(await fetch("/studio/work/handoffs",{
          method:"POST",headers,body:JSON.stringify({
            request_id:proposal.request_id,worktree:proposal.worktree,
            source_conversation_id:proposal.source_conversation_id,
            source_turn_id:proposal.source_turn_id,task_text:proposal.task_text,
          }),
        }));
      }
      setHandoffIntent(null);
      onHandoff(matching);
    }catch(e){
      setNotice((e instanceof Error?e.message:"交接结果未确认")+
        "。不会自动重新创建；再次确认将检查同一交接请求身份。");
    }finally{
      handoffGuard.current=false;setHandoffBusy(false);
    }
  }
  async function stop(){
    if(!token||!id||!turn||stopping)return;setStopping(true);
    try{
      await checked(await fetch('/studio/chat/conversations/'+encodeURIComponent(id)+'/turns/'+encodeURIComponent(turn.id)+'/stop',{
        method:'POST',headers:{'X-RoAgent-Terminal-Key':token}}));
      await loadHistory(token,id);setNotice('已请求停止，已有内容保留；以执行记录中的最终状态为准。');
    }catch(e){setNotice(e instanceof Error?e.message:'停止未确认');}
    finally{setStopping(false);}
  }

  return <section className="studio-chat studio-chat-live api-chat" aria-label="工作区 Chat">
    {handoffIntent?<ChatWorkHandoffDialog intent={handoffIntent} busy={handoffBusy}
      onCancel={()=>{if(!handoffBusy)setHandoffIntent(null);}}
      onConfirm={()=>void confirmWorkHandoff()}/>:null}
    <div className="studio-chat-content">
      <header className="api-chat-header"><div><WatercolorMark size={26}/><strong>Chat</strong>
        <span>{config?.api_key_configured?config.model:'未配置 API'}</span></div>
        <nav aria-label="聊天操作"><select aria-label="历史对话" value={id??''} disabled={busy} onChange={e=>{
          activeId.current=e.target.value||null;revision.current++;setId(activeId.current);
          setHistory(null);setModelChoice('');pending.current=null;}}>
          <option value="">新对话</option>{list.map(c=><option key={c.id} value={c.id}>{c.provider==='api_agent'?'':'[旧记录] '}{c.title.slice(0,32)}</option>)}
        </select><button type="button" aria-label="新对话" title="新对话，保留当前草稿" onClick={newChat} disabled={busy}><MessageSquarePlus size={17}/></button>
        <button type="button" aria-label="API 设置" onClick={()=>setSettings(true)}><Settings2 size={16}/><span>API 设置</span></button></nav>
      </header>
      {settings?<ApiConnectionDialog token={token} config={config} onSaved={c=>{
          setConfig(c);newChat();setModelChoice('');
        }}
        onClose={()=>{setSettings(false);onSettingsClosed?.();}}/>:null}
      {oldHistory||routeChanged?<div className="api-history-notice">{oldHistory?'旧版对话仅供查看。':'API 设置与此对话不一致。'}
        <button type="button" onClick={newChat}>新建 API 对话</button></div>:null}
      <div className="studio-chat-messages" ref={viewport} onScroll={()=>{const v=viewport.current;if(v)follow.current=v.scrollHeight-v.scrollTop-v.clientHeight<72;}}>
        {!history?.turns.length?<div className="api-chat-empty"><WatercolorMark size={48}/><h1>{configured?'在工作区中开始一项任务':'先连接你的模型 API'}</h1>
          <p>{configured?'直接提问或调用只读工具。需要分工时打开 Sub，子任务与结果就在当前对话中。':'填写服务地址、模型和 Key。Chat 与 Sub 共用这一个连接，不再切换多个智能体引擎。'}</p>
          {!configured?<button type="button" className="api-setup-button" onClick={()=>setSettings(true)}>配置 API</button>:
            <button type="button" className="api-starter" onClick={()=>setDraft('查看本机各盘符的总容量、已用和剩余空间。调用真实工具并输出中文表格，标注 GiB。')}>检查本机盘符容量</button>}
        </div>:history.turns.map(t=><article className="studio-chat-turn" key={t.id} data-turn-id={t.id} data-turn-state={t.status}>
          <div className="studio-chat-user">{t.text}</div><div className="studio-chat-assistant"><div className="studio-chat-assistant-mark"><WatercolorMark size={25} active={!terminal.has(t.status)}/></div>
            <div><small className="api-turn-label">
              {t.model_id||history.conversation.model_id||config?.model||'未知模型'}
              {' · '}{t.allow_delegation?'Sub 已授权 · ':''}{t.execution_scope==='local_storage'?'本机存储元数据＋工作区，只读':'所选工作区，只读'}</small>
              <NativeChatActivity events={history.activity??[]} turnId={t.id} status={t.status}/>
              <div className="studio-chat-reply"><ChatMarkdown source={t.reply||(!terminal.has(t.status)?'正在处理…':t.status==='cancelled'?'本轮已停止':'本轮没有生成有效回复')}/></div>
              {t.status==='failed'||t.status==='unknown'?<p className="api-chat-error" role="status">{errorText(t)}</p>:null}
              {["completed","failed","unknown"].includes(t.status)?
                <div className="chat-work-turn-actions">
                  <button type="button" aria-label="将这轮 Chat 交接给 Work"
                    disabled={handoffBusy||running||busy||!selectedTree||
                      !workHandoffCompatible||Boolean(draft.trim())}
                    title={!workHandoffCompatible?"后端需要安全重启以启用 Chat → Work 交接":
                      draft.trim()?"先保存未发送的草稿，避免切换 Work 时丢失":
                      "只创建有来源身份的交接单，不启动或执行终端"}
                    onClick={()=>openWorkHandoff(t.id)}>
                    交给 Work <span aria-hidden="true">↗</span>
                  </button>
                  {t.status!=="completed"?<small>此回合未成功，交接仅供排查，不能宣称完成。</small>:null}
                </div>:null}
            </div></div>
        </article>)}
      </div>
      <div className="studio-chat-input-area"><div className="studio-chat-composer">
        <textarea aria-label="对话草稿" rows={3} value={draft} maxLength={12000} onChange={e=>{setDraft(e.target.value);if(pending.current?.text!==e.target.value.trim())pending.current=null;}}
          placeholder="在当前工作区提出任务…" onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void send();}}}/>
        <div className="api-composer-actions"><span className="api-workspace-label" title={selectedTree?.path}>{selectedTree?.label??'未选择工作区'}</span>
          <label className="api-model-control">
            <span className="api-visually-hidden">模型</span>
            <select aria-label="选择本轮 API 模型" value={modelChoice||config?.model||''}
              disabled={!configured||modelLocked}
              onChange={e=>{setModelChoice(e.target.value);pending.current=null;setNotice('');}}>
              {!config?.model?<option value="">等待 API 配置</option>:null}
              <option value="auto">自动（按任务选择）</option>
              {modelOptionLabels(config?.model||'',availableModels,savedModelRecognized).map(option=>
                <option key={option.id} value={option.id}>{option.label}</option>)}
            </select>
          </label>
          <button type="button" className={'api-sub-toggle'+((running?turn?.allow_delegation:sub)?' selected':'')} aria-label="启用 Sub 子智能体" aria-pressed={running?Boolean(turn?.allow_delegation):sub} disabled={busy||running} onClick={()=>setSub(v=>!v)} title="最多两个子智能体，共用当前 API；不会自动发送任务"><Users size={15}/>Sub</button>
          <details className="api-scope"><summary>只读范围<ChevronDown size={12}/></summary><div><label><input type="checkbox" checked={running?turn?.execution_scope==='local_storage':disk} disabled={busy||running} onChange={e=>setDisk(e.target.checked)}/>
            允许读取本机盘符容量与目录大小</label><small>不读取工作区外文件正文，不写入或删除。子任务继承相同权限。</small></div></details>
          {running?<button type="button" className="api-stop" aria-label="停止当前任务" disabled={stopping||turn?.status==='cancelling'} onClick={()=>void stop()}><Square size={13}/>{turn?.status==='cancelling'?'停止中':'停止'}</button>:null}
          <button type="button" className="studio-send" aria-label="发送 Chat 消息" disabled={busy||running||!draft.trim()||!token||!selectedTree||oldHistory||routeChanged||catalogExcludesModel} onClick={()=>void send()}><Send size={15}/>{busy?'提交中':'发送'}</button>
        </div></div>
        <div className="api-chat-footer"><span>{id?(streamStatus==='connected'?'实时输出已连接':'输出连接正在恢复；不会重发任务'):(config?.api_key_configured?'API 配置已保存，实际调用尚未验证':'需要配置 API Key')}</span>
          <span data-effective-model={resolvedModel} className={catalogExcludesModel?'api-model-warning':''}>
            {catalogExcludesModel?'所选模型不在当前目录':modelChoice==='auto'?'自动选择：'+resolvedModel:'本轮模型：'+resolvedModel}
            {' · '}{sub?'Sub 最多 2 个子任务':'只读执行'}
          </span></div>
        {notice?<p className="studio-chat-notice" role="status">{notice}</p>:null}
      </div>
    </div>
  </section>;
}
