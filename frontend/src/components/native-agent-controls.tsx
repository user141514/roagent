import { useEffect, useState } from 'react';

export type NativeModel = {provider:string;id:string;name:string;reasoning:boolean};
export type NativeModelCatalog = {available:boolean;models:NativeModel[];error_code?:string;transport:string;sdk_version?:string};
export function useNativeModels(token:string, enabled:boolean){
  const [catalog,setCatalog]=useState<NativeModelCatalog|null>(null);
  const [error,setError]=useState('');
  useEffect(()=>{
    if(!token||!enabled)return;
    const abort=new AbortController();
    void fetch('/studio/chat/native/models',{signal:abort.signal,
      headers:{'X-RoAgent-Terminal-Key':token}}).then(async response=>{
      if(!response.ok)throw Error('模型目录暂时无法读取');
      const data=await response.json() as NativeModelCatalog;
      if(!abort.signal.aborted){setCatalog(data);setError(data.available?'':'本机模型 SDK 或凭据未就绪');}
    }).catch(()=>{if(!abort.signal.aborted)setError('模型通道暂时不可连接；不会自动发送请求');});
    return ()=>abort.abort();
  },[token,enabled]);
  return {catalog,error};
}
export function NativeAgentControls({catalog,error,model,onModel,scope,onScope,disabled,compatible}: {
  catalog:NativeModelCatalog|null;error:string;model:string;onModel:(value:string)=>void;
  scope:'workspace'|'local_storage';onScope:(value:'workspace'|'local_storage')=>void;
  disabled:boolean;compatible:boolean;
}){
  return <div className="native-agent-controls" aria-label="RoAgent 执行范围">
    <label><span>模型</span><select aria-label="RoAgent 模型" value={model}
      onChange={e=>onModel(e.target.value)} disabled={disabled||!catalog?.models.length}>
      {!model?<option value="">{error||'正在读取可用模型…'}</option>:null}
      {catalog?.models.map(item=><option key={item.provider+'/'+item.id} value={item.provider+'/'+item.id}>
        {item.provider} / {item.id}</option>)}
    </select></label>
    <label className="native-agent-permission"><input type="checkbox" checked={scope==='local_storage'}
      disabled={disabled} onChange={e=>onScope(e.target.checked?'local_storage':'workspace')}/>
      <span>允许本轮读取本机各盘符的容量与目录大小<small>不读取盘外文件正文、不写入、不删除；子智能体继承相同范围。</small></span>
    </label>
    <p role="status">{!compatible?'运行中的后端尚不支持原生执行，请保存草稿后更新应用。':
      error|| (catalog?.available?'模型通道已识别；执行结果以本轮工具与模型回执为准。':'正在检查本机模型通道…')}</p>
  </div>;
}
