import {useEffect,useRef,useState} from 'react';
import {X} from 'lucide-react';
import {protocolMismatch,recommendedProtocol} from '../api-route-protocol';

export type ApiChatConfig={
  api_chat_protocol_version?:number;work_handoff_protocol_version?:number;
  model:string;base_url:string;
  api_protocol:'responses'|'chat_completions'|'anthropic_messages';
  api_key_configured:boolean;api_key_source:string;
};
export function ApiConnectionDialog({token,config,onSaved,onClose}:{
  token:string;config:ApiChatConfig|null;onSaved:(config:ApiChatConfig)=>void;onClose:()=>void;
}){
  const dialog=useRef<HTMLDialogElement>(null);
  const [url,setUrl]=useState(config?.base_url??'https://api.openai.com/v1');
  const [model,setModel]=useState(config?.model??'');
  const [protocol,setProtocol]=useState<ApiChatConfig['api_protocol']>(()=>
    recommendedProtocol(config?.base_url??'https://api.openai.com/v1',
      config?.api_protocol??'responses'));
  const [key,setKey]=useState('');const [busy,setBusy]=useState(false);const [error,setError]=useState('');
  const [checking,setChecking]=useState(false);
  const [checkResult,setCheckResult]=useState<{
    status:string;key_accepted:boolean;model_listed:boolean;suggested_models:string[];
  }|null>(null);
  const abortProbe=useRef<AbortController|null>(null);
  useEffect(()=>{
    const d=dialog.current;d?.showModal();
    return ()=>{abortProbe.current?.abort();d?.close();};
  },[]);
  const incompatible=protocolMismatch(url,protocol);
  const deepseekAnthropic=url.trim().replace(/\/$/,'').endsWith('api.deepseek.com/anthropic');
  const sameSavedConfig=Boolean(config &&
    url.trim()===config.base_url&&model.trim()===config.model&&
    protocol===config.api_protocol&&!key.trim());
  const probeStatus:Record<string,string>={
    connected:'官方 API 可访问，密钥有效，模型存在；尚未验证推理和额度。',
    model_not_listed:'密钥有效，但当前模型 ID 不在该 Key 返回的模型目录中。',
    authentication_failed:'Key 无法通过官方 API 授权，请核对项目与密钥。',
    quota_exceeded:'API 项目余额或额度不足，请检查平台账单。',
    rate_limited:'API 请求频率暂受限，请稍后再检查。',
    network_unavailable:'RoAgent 后端目前无法通过网络/系统代理连接 API。',
    provider_unavailable:'API 没有返回预期的模型目录，请检查接口配置。',
    unsupported_route:'此测试仅验证 OpenAI 官方接口，其他服务商仍需实测。',
    not_configured:'尚未保存 API Key。',
    provider_failed:'API 返回无法确认的错误，未执行模型请求。',
  };
  async function checkConnection(){
    if(!token||checking||busy)return;
    setError('');
    if(!sameSavedConfig){
      setError('请先保存当前 API 设置，再检查保存后的连接。');
      return;
    }
    const controller=new AbortController();abortProbe.current=controller;
    setChecking(true);setCheckResult(null);
    try{
      const response=await fetch('/studio/chat/connection-check',{
        method:'GET',signal:controller.signal,
        headers:{'X-RoAgent-Terminal-Key':token},cache:'no-store',
      });
      if(!response.ok)throw Error('检查本机 API 配置失败（HTTP '+response.status+'）');
      const result=await response.json();
      if(!controller.signal.aborted)setCheckResult(result);
    }catch(e){
      if(!controller.signal.aborted)setError(e instanceof Error?e.message:'连接检查失败');
    }finally{
      if(abortProbe.current===controller)abortProbe.current=null;
      if(!controller.signal.aborted)setChecking(false);
    }
  }
  async function save(){
    if(busy||!token||checking)return;setBusy(true);setError('');
    try{
      const response=await fetch('/studio/chat/config',{method:'PATCH',
        headers:{'Content-Type':'application/json','X-RoAgent-Terminal-Key':token},
        body:JSON.stringify({base_url:url.trim(),model:model.trim(),api_protocol:protocol,
          ...(key.trim()?{api_key:key.trim()}:{} )})});
      const body=await response.json();
      if(!response.ok)throw Error(typeof body.detail==='string'?body.detail:'保存 API 设置失败');
      setKey('');onSaved(body);onClose();
    }catch(e){setError(e instanceof Error?e.message:'无法保存设置');}
    finally{setBusy(false);}
  }
  return <dialog ref={dialog} className="api-connection-dialog" aria-label="API 连接设置"
    onCancel={e=>{e.preventDefault();if(!busy)onClose();}}>
    <form onSubmit={e=>{e.preventDefault();void save();}}>
      <header><div><h2>API 设置</h2><p>一个连接用于 Chat、工具调用和 Sub。</p></div>
        <button type="button" aria-label="关闭 API 设置" disabled={busy} onClick={onClose}><X size={18}/></button></header>
      <label>服务地址<input aria-label="API 服务地址" value={url} onChange={e=>{
          const next=e.target.value;
          setUrl(next);setProtocol(old=>recommendedProtocol(next,old));
          setCheckResult(null);
        }}
        placeholder="https://api.example.com/v1" autoComplete="off" required disabled={busy}/></label>
      <label>模型名称<input aria-label="API 模型名称" value={model} onChange={e=>setModel(e.target.value)}
        placeholder="填写服务商提供的模型 ID" autoComplete="off" required disabled={busy}/></label>
      {deepseekAnthropic?<p className="api-settings-route-hint">
        已识别 DeepSeek Anthropic 接口，将使用 Anthropic Messages 协议。
        {model==='deepseek-v4-flash'?' 当前旧模型名仍兼容，官方推荐 deepseek-flash。':''}
      </p>:null}
      <label>API Key<input aria-label="API Key" type="password" value={key} onChange={e=>setKey(e.target.value)}
        placeholder={config?.api_key_configured?'已保存；留空不修改':'填写当前地址对应的 Key'}
        autoComplete="new-password" spellCheck={false} disabled={busy}/></label>
      <details><summary>接口协议</summary><label>与服务商接口保持一致
        <select aria-label="API 协议" value={protocol} onChange={e=>setProtocol(e.target.value as ApiChatConfig['api_protocol'])} disabled={busy}>
          <option value="responses">OpenAI Responses</option>
          <option value="chat_completions">OpenAI 兼容 Chat Completions</option>
          <option value="anthropic_messages">Anthropic Messages</option>
        </select></label></details>
      {incompatible?<p className="api-chat-error" role="alert">{incompatible}</p>:null}
      <p className="api-settings-note">密钥只在本机加密存储，更换服务地址不会转发原密钥。保存成功不代表模型调用已通过。</p>
      <button type="button" className="api-connection-check" disabled={busy||checking||!config}
        onClick={()=>void checkConnection()}>
        {checking?'正在检查…':'验证已保存的 API 连接（不调用模型）'}
      </button>
      {checkResult?<div className="api-connection-result" role="status">
        {probeStatus[checkResult.status]||'API 连接检查返回未知状态。'}
        {checkResult.status==='model_not_listed'&&checkResult.suggested_models?.length>0?
          <label>选择目录中存在的模型（选择后点击保存）
            <select aria-label="从模型目录选择" defaultValue="" onChange={e=>setModel(e.target.value)}>
              <option value="" disabled>选择模型</option>
              {checkResult.suggested_models.map(item=><option key={item} value={item}>{item}</option>)}
            </select>
          </label>:null}
      </div>:null}
      {error?<p className="api-chat-error" role="alert">{error}</p>:null}
      <footer><button type="button" disabled={busy} onClick={onClose}>取消</button><button className="primary" type="submit" disabled={busy||Boolean(incompatible)||!url.trim()||!model.trim()}>{busy?'保存中…':'保存'}</button></footer>
    </form>
  </dialog>;
}
