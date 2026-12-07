/* Read-only rendering model. Never infer Task success from Chat or Work. */
export type ObservationSource = "runtime" | "chat" | "work";
export type ObservationProof = "event" | "snapshot";

export type RuntimeObservationEvent = {
  event_id: string; event_type: string; aggregate_type: string; aggregate_id: string;
  command_id: string; causation_id: string | null; correlation_id: string | null;
  occurred_at: string; payload: Record<string, unknown>;
};
export type ChatObservationEvent = {
  seq: number; conversation_id: string; turn_id: string;
  kind: string; text: string; created_at: string;
  data?: Record<string, unknown> | null;
};
export type ChatObservationTurn = {
  id: string; conversation_id: string; request_id: string;
  text: string; reply: string; status: string; error_code?: string | null;
  created_at: string; updated_at: string;
};
export type WorkObservationHandoff = {
  id: string; worktree: string; request_id: string;
  source_conversation_id: string | null; task_text: string;
  status: string; terminal_id: string | null;
  created_at: string; updated_at: string;
  previous_terminal_id?: string | null; terminal_lost_at?: string | null;
  review_note: string | null; output_sha256: string | null;
};
export type WorkObservationTerminal = {
  terminal_id: string; worktree: string; title: string;
  preset: string; created_at: string; running: boolean;
  process_id: number | null;
};
export type ObservationInput = {
  runtimeEvents: RuntimeObservationEvent[];
  chatEvents: ChatObservationEvent[];
  chatTurns: ChatObservationTurn[];
  handoffs: WorkObservationHandoff[];
  terminals: WorkObservationTerminal[];
};

export type ObservedRecord = {
  id: string;
  source: ObservationSource;
  proof: ObservationProof;
  objectId: string;
  objectType: string;
  at: string;
  title: string;
  kind: string;
  detail: string;
  reference: string;
  status: string | null;
  linkedConversationId?: string;
  outputDigest?: string;
};
export type ObservationChain = {
  source: ObservationSource;
  objectId: string;
  nodes: ObservedRecord[];
};
export type ObservationGroup = {
  source: ObservationSource;
  chains: ObservationChain[];
  count: number;
};

const CORE_LABELS: Record<string, string> = {
  "goal.created": "创建了目标",
  "task.created": "创建了任务",
  "task.started": "任务开始执行",
  "task.succeeded": "Runtime 确认任务成功",
  "task.failed": "Runtime 确认任务失败",
  "task.cancelled": "Runtime 取消了任务",
  "task.cancellation.requested": "请求取消任务",
  "task.feedback.recorded": "记录了任务反馈",
  "resource.created": "登记了资源",
  "resource.claim.acquired": "工作树资源已被领取",
  "resource.claim.released": "释放了资源占用",
  "agent.created": "创建了 Agent",
  "agent.configured": "配置了 Agent",
  "agent.activated": "激活了 Agent",
  "agent.finalized": "结束了 Agent",
  "observation.recorded": "记录了观察证据",
  "artifact.created": "登记了成果",
};
const CHAT_LABELS: Record<string, string> = {
  user: "用户发送了一条消息",
  running: "模型请求开始执行",
  cancelling: "请求停止模型回复",
  completed: "模型回复已完成",
  cancelled: "模型回复已取消",
  failed: "模型回复失败",
  unknown: "模型执行结果无法确认",
};
const WORK_LABELS: Record<string, string> = {
  prepared: "已准备 Chat → Work 交接",
  attached: "交接已关联到终端",
  reviewed: "已记录人工验收",
  abandoned: "交接已放弃",
};

export function projectObservation(input: ObservationInput): ObservedRecord[] {
  const entries: ObservedRecord[] = [];
  for (const e of input.runtimeEvents) {
    entries.push({
      id: "runtime:" + e.event_id, source: "runtime", proof: "event",
      objectId: e.aggregate_id, objectType: e.aggregate_type,
      at: e.occurred_at, title: CORE_LABELS[e.event_type] ?? "记录了 " + e.event_type,
      kind: e.event_type, status: null,
      detail: "Runtime Core 已写入事件账本；此记录属于 " + e.aggregate_type + "。",
      reference: e.event_id,
    });
  }
  for (const e of input.chatEvents) {
    // Token-stream deltas are not separate user-level milestones.
    if (e.kind === "delta" || e.kind === "agent.delta") continue;
    const data=e.data??{};
    const toolNames:Record<string,string>={list_drives:'读取盘符容量',inspect_directory:'扫描目录',read_workspace_file:'读取工作区文件',delegate:'委派子智能体'};
    const name=typeof data.name==='string'?data.name:'';
    const result=data.result&&typeof data.result==='object'?data.result as Record<string,unknown>:null;
    let title=CHAT_LABELS[e.kind]??'记录了对话事件：'+e.kind;
    if(e.kind==='agent.started')title=(data.parent_agent_id?'启动子智能体：':'主智能体开始：')+name;
    if(e.kind==='agent.completed')title=(data.partial?'智能体返回部分结果：':'智能体已返回：')+name;
    if(e.kind==='agent.failed')title='智能体执行失败：'+name;
    if(e.kind==='agent.cancelled')title='智能体已停止：'+name;
    if(e.kind==='agent.unknown')title='智能体结果未确认：'+name;
    if(e.kind==='tool.started')title='开始调用工具：'+(toolNames[name]??name);
    if(e.kind==='tool.completed')title=(result?.complete===false||result?.partial===true?'取得部分证据：':'取得工具结果：')+(toolNames[name]??name);
    if(e.kind==='tool.failed')title='工具未成功：'+(toolNames[name]??name);
    if(e.kind==='model.started')title='发起模型推理';
    if(e.kind==='model.completed')title='模型本次响应已结束';
    const evidence=typeof result?.evidence_id==='string'?result.evidence_id:'';
    entries.push({
      id: "chat:" + e.conversation_id + ":" + e.seq,
      source: "chat", proof: "event", objectId: e.conversation_id,
      objectType: "conversation", at: e.created_at,
      title,
      kind: e.kind, status: e.kind,
      detail: "来自 Studio Chat 的持久事件。模型回复完成不等于工作任务完成。",
      reference: e.turn_id + " / #" + e.seq + (evidence ? " / " + evidence : ""),
    });
  }
  for (const turn of input.chatTurns) {
    // A current turn state is a snapshot, not a transition event.
    entries.push({
      id: "chat-state:" + turn.id, source: "chat", proof: "snapshot",
      objectId: turn.conversation_id, objectType: "conversation",
      at: turn.updated_at, title: "对话回合当前状态：" +
        (CHAT_LABELS[turn.status] ?? turn.status), kind: "turn.state",
      status: turn.status, detail: "这是保存的最新回合状态，不代表任务执行结果。",
      reference: turn.id,
    });
  }
  for (const handoff of input.handoffs) {
    entries.push({
      id: "work:" + handoff.id, source: "work", proof: "snapshot",
      objectId: handoff.worktree, objectType: "worktree",
      at: handoff.updated_at,
      title: WORK_LABELS[handoff.status] ?? "交接状态：" + handoff.status,
      kind: "handoff.state", status: handoff.status,
      detail: "Work 交接单最新状态；人工验收不代表 Runtime Task 完成。",
      reference: handoff.id,
      linkedConversationId: handoff.source_conversation_id ?? undefined,
      outputDigest: handoff.output_sha256 ?? undefined,
    });
  }
  for (const terminal of input.terminals) {
    entries.push({
      id: "terminal:" + terminal.terminal_id, source: "work", proof: "snapshot",
      objectId: terminal.worktree, objectType: "worktree",
      at: terminal.created_at,
      title: terminal.running ? "已观察到终端进程存在" : "终端进程当前未运行",
      kind: "terminal.state", status: terminal.running ? "running" : "stopped",
      detail: "当前终端观察，不包含命令历史，也不证明用户任务完成。",
      reference: terminal.terminal_id,
    });
  }
  return entries.sort((a, b) => {
    const delta = Date.parse(b.at) - Date.parse(a.at);
    return (Number.isFinite(delta) && delta !== 0) ? delta : a.id.localeCompare(b.id, "en");
  });
}

export function observationGroups(records: readonly ObservedRecord[]): ObservationGroup[] {
  const order: ObservationSource[] = ["runtime", "chat", "work"];
  return order.flatMap((source) => {
    const matching = records.filter((item) => item.source === source);
    if (!matching.length) return [];
    const chains = new Map<string, ObservedRecord[]>();
    for (const record of matching) {
      const list = chains.get(record.objectId) ?? [];
      list.push(record);
      chains.set(record.objectId, list);
    }
    return [{
      source, count: matching.length,
      chains: [...chains.entries()].map(([objectId, nodes]) => ({
        source, objectId, nodes: nodes.reverse(),
      })),
    }];
  });
}
