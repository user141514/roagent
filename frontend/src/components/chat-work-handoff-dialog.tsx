import {useEffect,useRef} from "react";
import type {buildChatWorkIntent} from "../work-handoff-plan";

type Intent=NonNullable<ReturnType<typeof buildChatWorkIntent>>;
const status={completed:"已确认模型回复结束",failed:"模型执行失败，仅供后续排查",
  unknown:"结果未确认，仅保留可核实的部分证据"};

export function ChatWorkHandoffDialog({intent,busy,onConfirm,onCancel}:{
  intent:Intent;busy:boolean;onConfirm:()=>void;onCancel:()=>void;
}){
  const ref=useRef<HTMLDialogElement|null>(null);
  useEffect(()=>{
    const node=ref.current;
    if(node&&!node.open)node.showModal();
    return ()=>{if(node?.open)node.close();};
  },[]);
  return <dialog ref={ref} className="studio-native-dialog chat-work-confirm"
    aria-label="确认 Chat 到 Work 交接"
    onCancel={event=>{event.preventDefault();if(!busy)onCancel();}}>
    <form onSubmit={event=>{event.preventDefault();if(!busy)onConfirm();}}>
      <header className="chat-work-confirm-header">
        <strong>交给 Work 继续处理</strong>
        <p>这一步只创建待处理交接单，不启动终端，也不执行模型输出。</p>
      </header>
      <div className="chat-work-confirm-body" role="region" aria-label="交接任务与来源证据" tabIndex={0}>
        <section className="chat-work-confirm-goal" aria-label="原始任务">
          <strong>要继续处理的任务</strong>
          <p>{intent.source_goal||"来源回合没有记录原始任务内容"}</p>
        </section>
        <dl className="chat-work-confirm-facts">
          <dt>目标工作区</dt><dd>{intent.worktree}</dd>
          <dt>Chat 状态</dt><dd>{status[intent.summary.status as keyof typeof status]??"结果未确认"}</dd>
          <dt>Sub 结果</dt><dd>{intent.summary.successfulChildren} 个完成，
            {intent.summary.failedChildren} 个部分／失败，共 {intent.summary.children.length} 个</dd>
          <dt>工具证据</dt><dd>{intent.summary.toolCount} 次调用，
            {intent.summary.evidenceIds.length} 个已报告证据编号</dd>
        </dl>
        {intent.summary.children.length>0?<ul className="chat-work-confirm-children">
          {intent.summary.children.map(child=><li key={child.id}>
            {child.name}：{child.state}{child.summary?" · "+child.summary.slice(0,110):""}
          </li>)}
        </ul>:null}
        {intent.summary.partial?<p className="chat-work-confirm-warning">
          来源含失败或未确认的结果，Work 必须重新核实；不能视为任务已完成。
        </p>:null}
        <details className="chat-work-confirm-detail"><summary>核对来源对话与回合 ID</summary>
          <dl className="chat-work-confirm-facts">
            <dt>来源对话</dt><dd>{intent.source_conversation_id}</dd>
            <dt>来源回合</dt><dd>{intent.source_turn_id}</dd>
          </dl>
        </details>
        <details className="chat-work-confirm-detail"><summary>查看完整交接说明</summary>
          <pre>{intent.task_text}</pre></details>
        <p className="chat-work-confirm-permission">
          下一步在 Work 还需单独确认创建空白 PowerShell；
          终端不会自动执行 Chat 指令，文件操作由操作者决定。
        </p>
      </div>
      <footer className="studio-native-dialog-actions">
        <button type="button" disabled={busy} onClick={onCancel}>取消</button>
        <button type="submit" className="primary" disabled={busy}>
          {busy?"正在确认交接…":"创建交接单并打开 Work"}
        </button>
      </footer>
    </form>
  </dialog>;
}
