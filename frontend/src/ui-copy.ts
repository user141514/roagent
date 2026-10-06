export type BilingualCopy = Readonly<{
  zh: string;
  en: string;
}>;

export const shellCopy = {
  workspace: { zh: "工作区", en: "Workspace" },
  localRuntime: { zh: "本地运行时", en: "Local Runtime" },
  ready: { zh: "就绪", en: "Ready" },
  unavailable: { zh: "不可用", en: "Unavailable" },
  connecting: { zh: "连接中", en: "Connecting" },
  inspector: { zh: "检查器", en: "Inspector" },
  authoritativeState: { zh: "权威状态", en: "Authoritative state" },
  runtimeReady: { zh: "运行时就绪", en: "Runtime ready" },
  runtimeUnavailable: { zh: "运行时不可用", en: "Runtime unavailable" },
  checkingRuntime: { zh: "检查运行时", en: "Checking runtime" },
  nav: {
    overview: {
      label: { zh: "总览", en: "Overview" },
      description: { zh: "全局状态", en: "Runtime at a glance" },
      eyebrow: { zh: "任务控制台", en: "Mission Control" },
    },
    goals: {
      label: { zh: "目标", en: "Goals" },
      description: { zh: "意图与验收", en: "Intent & acceptance" },
      eyebrow: { zh: "意图", en: "Intent" },
    },
    tasks: {
      label: { zh: "任务", en: "Tasks" },
      description: { zh: "执行与恢复", en: "Execution & recovery" },
      eyebrow: { zh: "执行", en: "Execution" },
    },
    artifacts: {
      label: { zh: "成果", en: "Artifacts" },
      description: { zh: "持久输出引用", en: "Durable outputs" },
      eyebrow: { zh: "输出", en: "Outputs" },
    },
    channels: {
      label: { zh: "通道", en: "Channels" },
      description: { zh: "消息与交付", en: "Topics & deliveries" },
      eyebrow: { zh: "通信", en: "Messaging" },
    },
    events: {
      label: { zh: "事件", en: "Events" },
      description: { zh: "运行历史", en: "Runtime history" },
      eyebrow: { zh: "诊断", en: "Diagnostics" },
    },
  },
} as const;

export const taskCopy = {
  heading: { zh: "任务", en: "Tasks" },
  headingDescription: {
    zh: "从目标与工作区创建可运行任务；生命周期始终由 Runtime Core 接受。",
    en: "Provision runnable work from intent and workspace; Runtime Core owns lifecycle truth.",
  },
  provisionKicker: { zh: "开始工作", en: "Start work" },
  provisionTitle: { zh: "创建可运行任务", en: "Provision runnable task" },
  provisionDescription: {
    zh: "只需要目标、任务指令和本地工作区。Agent 与资源所有权由运行时处理。",
    en: "Provide intent and workspace. Runtime handles Agent and resource ownership.",
  },
  goal: { zh: "目标", en: "Goal" },
  instruction: { zh: "任务指令", en: "Task instruction" },
  workspace: { zh: "本地工作区", en: "Local workspace" },
  provision: { zh: "准备任务", en: "Provision task" },
  provisioning: { zh: "正在准备", en: "Provisioning" },
  defaultAgent: {
    zh: "首次使用会自动建立本地 Agent",
    en: "First use bootstraps a local Agent",
  },
  runtimeAssignedAgent: {
    zh: "Agent 由运行时确定",
    en: "Agent selected by Runtime",
  },
  noActiveAgent: {
    zh: "当前已有 Agent，但没有活动 Agent。请先恢复运行时 Agent 状态。",
    en: "Agents exist, but none are active. Restore Runtime Agent state first.",
  },
  agentAmbiguous: {
    zh: "检测到多个活动 Agent",
    en: "Multiple active Agents",
  },
  advancedAgent: { zh: "高级：选择 Agent", en: "Advanced: select Agent" },
  browseKicker: { zh: "浏览", en: "Browse" },
  runtimeTasks: { zh: "运行时任务", en: "Runtime Tasks" },
  selectedTask: { zh: "当前任务", en: "Selected Task" },
  run: { zh: "运行", en: "Run" },
  abandon: { zh: "放弃", en: "Abandon" },
  cancel: { zh: "取消执行", en: "Cancel execution" },
  cancelRequested: { zh: "正在请求取消", en: "Cancelling task" },
  cancelCompleted: { zh: "取消请求已完成", en: "Cancel completed" },
  recover: { zh: "恢复任务", en: "Recover task" },
  recoveryBoundary: { zh: "恢复边界", en: "Recovery boundary" },
  recoveryTitle: {
    zh: "恢复中断的执行",
    en: "Recover stranded execution",
  },
  recoveryDescription: {
    zh: "仅当你已独立确认外部执行停止时使用；恢复不会伪造成功。",
    en: "Use only after independently proving the external effect is stopped; recovery never fabricates success.",
  },
  recoveryEvidence: { zh: "恢复依据", en: "Recovery evidence" },
  confirmQuiescent: {
    zh: "我已确认外部执行不会再修改该工作区。",
    en: "I verified the external effect can no longer mutate this workspace.",
  },
  agent: { zh: "Agent", en: "Agent" },
  worktree: { zh: "工作区绑定", en: "Worktree binding" },
  incarnation: { zh: "执行世代", en: "Incarnation" },
  evidence: { zh: "证据", en: "Evidence" },
  noWorktree: { zh: "无活动工作区绑定", en: "No active worktree binding" },
  advancedLookup: { zh: "高级：按任务 ID 打开", en: "Advanced: open by Task id" },
  open: { zh: "打开", en: "Open" },
  noTasks: { zh: "还没有任务", en: "No Tasks yet" },
  noTaskSelected: { zh: "未选择任务", en: "No Task selected" },
  provisioned: { zh: "任务已准备完成", en: "Task provisioned" },
  abandoned: { zh: "任务已放弃", en: "Task abandoned" },
  runningRequest: { zh: "正在执行任务", en: "Running task" },
  runCompleted: { zh: "执行请求已完成", en: "Run completed" },
} as const;

export const taskStateCopy: Record<string, BilingualCopy> = {
  pending: { zh: "待执行", en: "Pending" },
  running: { zh: "运行中", en: "Running" },
  cancelling: { zh: "取消中", en: "Cancelling" },
  succeeded: { zh: "已完成", en: "Succeeded" },
  failed: { zh: "失败", en: "Failed" },
  cancelled: { zh: "已取消", en: "Cancelled" },
};

export function bilingualAria(copy: BilingualCopy): string {
  return `${copy.zh} / ${copy.en}`;
}
