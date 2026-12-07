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
  refreshRuntime: { zh: "刷新", en: "Refresh" },
  refreshingRuntime: { zh: "刷新中", en: "Refreshing" },
  switchToLight: { zh: "切换到浅色主题", en: "Switch to light theme" },
  switchToDark: { zh: "切换到深色主题", en: "Switch to dark theme" },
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
    workbench: {
      label: { zh: "工作台", en: "Workbench" },
      description: { zh: "工作树与编排", en: "Worktrees & agents" },
      eyebrow: { zh: "协同", en: "Orchestration" },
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
  knownWorkspaces: { zh: "已知工作区", en: "Known workspaces" },
  selectKnownWorkspace: { zh: "选择曾使用的工作区…", en: "Select a previously used workspace…" },
  workspaceInUse: { zh: "正在使用", en: "in use" },
  workspaceManualHint: {
    zh: "可选：复用 Runtime 已记录的绝对路径；新工作区仍可在下方手动输入。",
    en: "Optional: reuse a Runtime-known absolute path; enter a new workspace manually below.",
  },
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
  runtimeOwnsProvisioning: {
    zh: "运行时负责",
    en: "Runtime-owned",
  },
  noActiveAgent: {
    zh: "当前已有 Agent，但没有活动 Agent。",
    en: "Agents exist, but none are active.",
  },
  agentRecoveryTitle: {
    zh: "恢复可运行 Agent",
    en: "Restore runnable Agent",
  },
  agentRecoveryExisting: {
    zh: "显式恢复一个已有 Agent；Runtime Core 仍负责接受每个生命周期 transition。",
    en: "Explicitly restore an existing Agent; Runtime Core still accepts every lifecycle transition.",
  },
  agentRecoveryBootstrap: {
    zh: "现有 Agent 都已结束。显式建立一个新的本地 Agent 以恢复任务执行。",
    en: "All existing Agents are finalized. Explicitly bootstrap a new local Agent to resume work.",
  },
  agentRecoverySelect: {
    zh: "选择要恢复的 Agent",
    en: "Select Agent to restore",
  },
  agentRecoverySelectPlaceholder: {
    zh: "选择 Agent…",
    en: "Select an Agent…",
  },
  agentRecoveryRestore: {
    zh: "恢复 Agent",
    en: "Restore Agent",
  },
  agentRecoveryCreate: {
    zh: "建立新的本地 Agent",
    en: "Create local Agent",
  },
  agentRecovering: {
    zh: "正在恢复",
    en: "Restoring",
  },
  agentRecoveryCompleted: {
    zh: "Agent 已恢复为活动状态",
    en: "Agent restored to ACTIVE",
  },
  agentRecoverySelectionRequired: {
    zh: "请选择一个要恢复的 Agent。",
    en: "Select an Agent to restore.",
  },
  agentRecoveryMissingAgentId: {
    zh: "运行时创建了 Agent，但响应中缺少 Agent ID。",
    en: "Runtime created an Agent but returned no Agent id.",
  },
  agentAmbiguous: {
    zh: "检测到多个活动 Agent",
    en: "Multiple active Agents",
  },
  advancedAgent: { zh: "高级：选择 Agent", en: "Advanced: select Agent" },
  browseKicker: { zh: "浏览", en: "Browse" },
  runtimeTasks: { zh: "运行时任务", en: "Runtime Tasks" },
  selectedTask: { zh: "当前任务", en: "Selected Task" },
  taskId: { zh: "任务 ID", en: "Task id" },
  goalBound: { zh: "已绑定目标", en: "Goal-bound" },
  unbound: { zh: "未绑定", en: "Unbound" },
  active: { zh: "活动", en: "ACTIVE" },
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
  recoveryReasonPlaceholder: {
    zh: "说明为什么可以确认外部执行已经停止",
    en: "Explain why the external effect is known to be stopped",
  },
  confirmQuiescent: {
    zh: "我已确认外部执行不会再修改该工作区。",
    en: "I verified the external effect can no longer mutate this workspace.",
  },
  agent: { zh: "Agent", en: "Agent" },
  worktree: { zh: "工作区绑定", en: "Worktree binding" },
  incarnation: { zh: "执行世代", en: "Incarnation" },
  evidence: { zh: "证据", en: "Evidence" },
  evidenceTitle: { zh: "终态证据", en: "Terminal evidence" },
  evidenceDescription: {
    zh: "只展示 Runtime Core 已接受并绑定到当前 Task 的持久化证据。",
    en: "Shows only durable evidence accepted by Runtime Core and bound to this Task.",
  },
  noEvidenceDetails: {
    zh: "当前 Task 还没有绑定终态证据。",
    en: "This Task has no accepted terminal evidence yet.",
  },
  evidenceResult: {
    zh: "运行时接受了 Agent 返回的结果作为成功证据。",
    en: "Runtime accepted the Agent result as completion evidence.",
  },
  evidenceCancelled: {
    zh: "Agent adapter 已确认取消执行。",
    en: "The Agent adapter confirmed cancellation.",
  },
  evidenceLost: {
    zh: "运行时确认外部执行已经丢失或异常终止，因此 Task 被判定失败。",
    en: "Runtime confirmed the external execution was lost or terminated unexpectedly, so the Task failed.",
  },
  evidenceStartRejected: {
    zh: "执行在外部副作用发生前被明确拒绝",
    en: "Execution was explicitly rejected before any external effect started",
  },
  evidenceOperatorReconcile: {
    zh: "操作员确认外部执行已经静止，Runtime 据此完成恢复",
    en: "The operator confirmed the external effect was quiescent and Runtime reconciled from that evidence",
  },
  evidenceGeneric: {
    zh: "Runtime 已接受该终态证据",
    en: "Runtime accepted this terminal evidence",
  },
  failureRecorded: {
    zh: "任务已失败；Runtime 已记录持久化失败证据",
    en: "Task failed; Runtime recorded durable failure evidence",
  },
  outcomeKicker: { zh: "执行产出", en: "Execution outcome" },
  outcomeTitle: { zh: "任务结果", en: "Task result" },
  noResult: {
    zh: "当前没有持久化结果。",
    en: "No durable result is available yet.",
  },
  feedbackTitle: { zh: "过程反馈", en: "Execution feedback" },
  noFeedback: {
    zh: "当前没有持久化反馈。",
    en: "No durable feedback is available.",
  },
  feedbackSequence: { zh: "序号", en: "Sequence" },
  noWorktree: { zh: "无活动工作区绑定", en: "No active worktree binding" },
  advancedLookup: { zh: "高级：按任务 ID 打开", en: "Advanced: open by Task id" },
  open: { zh: "打开", en: "Open" },
  noTasks: { zh: "还没有任务", en: "No Tasks yet" },
  noTaskSelected: { zh: "未选择任务", en: "No Task selected" },
  noTaskSelectedDescription: {
    zh: "从上方列表选择任务，查看执行、工作区绑定与恢复控制。",
    en: "Select a Task above to inspect execution, binding and recovery.",
  },
  provisioned: { zh: "任务已准备完成", en: "Task provisioned" },
  abandoned: { zh: "任务已放弃", en: "Task abandoned" },
  runningRequest: { zh: "正在执行任务", en: "Running task" },
  runCompleted: { zh: "执行请求已完成", en: "Run completed" },
  reconcileStateError: {
    zh: "只有运行中或取消中的任务才能执行恢复。",
    en: "Only a running or cancelling Task can be reconciled.",
  },
  reconcileConfirmError: {
    zh: "请先确认外部执行已经静止。",
    en: "Confirm that the external effect is quiescent before reconciling.",
  },
  reconcileReasonError: {
    zh: "请说明为什么可以确认外部执行已经停止。",
    en: "Explain why the external effect is known to be stopped.",
  },
  reconcileInProgress: { zh: "正在执行恢复", en: "Reconciliation in progress" },
  reconcileCompleted: {
    zh: "恢复完成，已重新读取权威任务状态",
    en: "Reconciliation completed and authoritative Task state refreshed",
  },
  reconcileRefreshFailed: {
    zh: "恢复请求已被接受，但重新读取权威状态失败",
    en: "Reconciliation was accepted, but authoritative refresh failed",
  },
} as const;

export const overviewCopy = {
  kicker: { zh: "本地智能体运营", en: "Local-first agent operations" },
  title: {
    zhLead: "操作工作，",
    zhTail: "而不是操作机器。",
    en: "Operate the work, not the machinery.",
  },
  description: {
    zh: "目标、任务、通道与成果保持简单；协议细节只在需要诊断时展开。",
    en: "Goals, Tasks, Channels and Artifacts stay simple; protocol detail stays available for diagnosis.",
  },
  open: { zh: "打开", en: "Open" },
  cards: {
    goals: {
      title: { zh: "目标", en: "Goals" },
      description: { zh: "定义意图与验收标准。", en: "Define intent and acceptance criteria." },
    },
    tasks: {
      title: { zh: "任务", en: "Tasks" },
      description: { zh: "准备、执行、取消与恢复。", en: "Provision, run, cancel and recover work." },
    },
    channels: {
      title: { zh: "通道", en: "Channels" },
      description: { zh: "理解消息如何流动与交付。", en: "Understand information flow and delivery." },
    },
    artifacts: {
      title: { zh: "成果", en: "Artifacts" },
      description: { zh: "追踪任务产生的持久输出引用。", en: "Track durable output references from Tasks." },
    },
  },
  runtime: { zh: "运行时", en: "Runtime" },
  localDaemon: { zh: "本地守护进程", en: "Local daemon" },
  authority: { zh: "权威", en: "Authority" },
  schema: { zh: "模式版本", en: "Schema" },
  principle: { zh: "运行原则", en: "Operating principle" },
  principleQuote: {
    zh: "用户管理目标，运行时管理 Agent；协议细节用于下钻，不用于入门。",
    en: "User manages goals. Runtime manages agents. Protocol detail is drill-down, not onboarding.",
  },
  principleDescription: {
    zh: "中心工作区展示产品对象；右侧检查器保留严格的运行时事实。",
    en: "The center workspace shows product objects; the right inspector preserves rigorous runtime facts.",
  },
} as const;

export const goalCopy = {
  kicker: { zh: "意图", en: "Intent" },
  heading: { zh: "目标", en: "Goals" },
  description: {
    zh: "描述要发生什么，以及怎样判断成功。",
    en: "Describe what should happen and how success will be recognized.",
  },
  newGoal: { zh: "新目标", en: "New Goal" },
  createIntent: { zh: "创建意图", en: "Create intent" },
  title: { zh: "目标标题", en: "Goal title" },
  titlePlaceholder: { zh: "希望发生什么？", en: "What should happen?" },
  acceptance: { zh: "验收标准", en: "Acceptance criteria" },
  acceptancePlaceholder: { zh: "如何判断成功？", en: "How will success be recognized?" },
  create: { zh: "创建目标", en: "Create Goal" },
  browse: { zh: "浏览", en: "Browse" },
  existing: { zh: "已有目标", en: "Existing Goals" },
  noGoals: { zh: "还没有目标。", en: "No Goals have been created yet." },
  advancedLookup: { zh: "高级：按目标 ID 打开", en: "Advanced: open by Goal id" },
  open: { zh: "打开", en: "Open" },
  goalId: { zh: "目标 ID", en: "Goal id" },
  selected: { zh: "当前目标", en: "Selected Goal" },
  execution: { zh: "执行", en: "Execution" },
  boundTasks: { zh: "关联任务", en: "Bound Tasks" },
  noTasks: { zh: "还没有任务", en: "No Tasks yet" },
  noTasksDescription: {
    zh: "这个目标已有意图，但还没有关联执行单元。",
    en: "This Goal has intent but no bound execution units.",
  },
  noSelected: { zh: "未选择目标", en: "No Goal selected" },
  noSelectedDescription: {
    zh: "创建目标，或从列表选择一个目标查看意图与任务。",
    en: "Create a Goal or select one to inspect its intent and Tasks.",
  },
} as const;

export const artifactCopy = {
  kicker: { zh: "持久输出", en: "Durable outputs" },
  heading: { zh: "成果", en: "Artifacts" },
  description: {
    zh: "登记输出引用，但不把浏览器变成文件存储或完成状态权威。",
    en: "Register output references without making the browser a file store or completion authority.",
  },
  register: { zh: "登记", en: "Register" },
  newReference: { zh: "新成果引用", en: "New Artifact reference" },
  owningTask: { zh: "所属任务", en: "Owning Task" },
  selectTask: { zh: "选择任务…", en: "Select a Task…" },
  name: { zh: "名称", en: "Name" },
  kind: { zh: "类型", en: "Kind" },
  locator: { zh: "定位符", en: "Locator" },
  registerAction: { zh: "登记成果", en: "Register Artifact" },
  browse: { zh: "浏览", en: "Browse" },
  references: { zh: "成果引用", en: "Artifact references" },
  noReferences: { zh: "还没有成果引用。", en: "No Artifact references exist yet." },
  showOutputs: { zh: "查看任务输出", en: "Show outputs from Task" },
  loadTaskOutputs: { zh: "加载任务成果", en: "Load Task Artifacts" },
  advancedLookup: { zh: "高级：按成果 ID 打开", en: "Advanced: open by Artifact id" },
  open: { zh: "打开", en: "Open" },
  artifactId: { zh: "成果 ID", en: "Artifact id" },
  selected: { zh: "当前成果", en: "Selected Artifact" },
  taskProjection: { zh: "任务投影", en: "Task projection" },
  noLoaded: { zh: "尚未加载成果引用", en: "No Artifact references loaded" },
  noLoadedDescription: {
    zh: "选择一个任务，查看它登记的持久输出。",
    en: "Select a Task to inspect its durable output references.",
  },
} as const;

export const channelCopy = {
  kicker: { zh: "通信", en: "Messaging" },
  heading: { zh: "通道", en: "Channels" },
  description: {
    zh: "让信息流可检查，但不让消息状态变成生命周期真相。",
    en: "Make information flow inspectable without turning messaging into lifecycle truth.",
  },
  topic: { zh: "主题", en: "Topic" },
  create: { zh: "创建通道", en: "Create Channel" },
  name: { zh: "名称", en: "Name" },
  payloadSchema: { zh: "载荷模式", en: "Payload schema" },
  reliability: { zh: "可靠性", en: "Reliability" },
  durability: { zh: "持久性", en: "Durability" },
  history: { zh: "历史策略", en: "History" },
  depth: { zh: "深度", en: "Depth" },
  browse: { zh: "浏览", en: "Browse" },
  existing: { zh: "已有通道", en: "Existing Channels" },
  noChannels: { zh: "还没有通道。", en: "No Channels exist yet." },
  advancedLookup: { zh: "高级：按 Topic ID 打开", en: "Advanced: open by Topic id" },
  open: { zh: "打开", en: "Open" },
  topicId: { zh: "Topic ID", en: "Topic id" },
  subscriberAgent: { zh: "订阅 Agent", en: "Subscriber Agent" },
  selectAgent: { zh: "选择 Agent…", en: "Select an Agent…" },
  subscribe: { zh: "订阅", en: "Subscribe" },
  publishPayload: { zh: "发布载荷", en: "Publish payload" },
  publish: { zh: "发布", en: "Publish" },
  selected: { zh: "当前通道", en: "Selected Channel" },
  deadline: { zh: "时限", en: "Deadline" },
  healthy: { zh: "正常", en: "Healthy" },
  missed: { zh: "已错过", en: "Missed" },
  routing: { zh: "路由", en: "Routing" },
  subscriptions: { zh: "订阅关系", en: "Subscriptions" },
  remove: { zh: "移除", en: "Remove" },
  noSubscribers: { zh: "没有活动订阅者。", en: "No active subscribers." },
  retention: { zh: "保留", en: "Retention" },
  messages: { zh: "消息", en: "Messages" },
  retainedDescription: {
    zh: "保留的载荷与精确策略元数据继续由检查器展示。",
    en: "Retained payloads and exact policy metadata remain visible in the inspector.",
  },
  reliableDelivery: { zh: "可靠交付", en: "Reliable delivery" },
  pendingDeliveries: { zh: "待确认交付", en: "Pending deliveries" },
  subscriberAgentId: { zh: "订阅 Agent", en: "Subscriber Agent" },
  load: { zh: "加载", en: "Load" },
  acknowledge: { zh: "确认", en: "Acknowledge" },
  noPending: { zh: "没有加载待确认交付。", en: "No pending deliveries loaded." },
} as const;

export const eventCopy = {
  kicker: { zh: "诊断", en: "Diagnostics" },
  heading: { zh: "事件历史", en: "Event history" },
  description: {
    zh: "事件账本解释权威状态为何发生变化。",
    en: "The ledger explains why authoritative runtime transitions happened.",
  },
  aggregateFilter: { zh: "聚合过滤", en: "Aggregate filter" },
  optionalAggregate: { zh: "可选聚合 ID", en: "Optional aggregate id" },
  load: { zh: "加载事件", en: "Load Events" },
  noEvents: { zh: "尚未加载事件", en: "No events loaded" },
  noEventsDescription: {
    zh: "加载完整账本，或按一个聚合对象过滤。",
    en: "Load the ledger globally or filter it to one aggregate.",
  },
} as const;

export const inspectorCopy = {
  currentProjection: { zh: "当前投影", en: "Current projection" },
  noProjection: { zh: "未选择投影", en: "No projection selected" },
  noProjectionDescription: {
    zh: "在工作区选择或加载一个对象。",
    en: "Choose or load an object in the workspace.",
  },
  hints: {
    overview: {
      zh: "运行时健康只表示传输状态，不是第二生命周期权威。",
      en: "Runtime health is transport state, not a second lifecycle authority.",
    },
    goals: {
      zh: "目标身份与任务关系始终从 Runtime Core 读取。",
      en: "Goal identity and Task membership are read from Runtime Core.",
    },
    tasks: {
      zh: "任务生命周期、执行世代与证据始终由 Runtime Core 接受。",
      en: "Task lifecycle, incarnation and evidence remain Runtime Core authority.",
    },
    workbench: {
      zh: "外部 Orca 状态仅为实时观测；Runtime Core 仍单独接受 Task 和 Worktree Claim。",
      en: "Orca status is read-only external evidence; Runtime Core owns Task and Worktree Claim acceptance.",
    },
    artifacts: {
      zh: "成果是持久引用，不证明文件存在或任务完成。",
      en: "Artifact rows are durable references, not file existence or completion proof.",
    },
    channels: {
      zh: "交付与保留状态都是 Runtime Core 投影。",
      en: "Delivery and retention state are Runtime Core projections.",
    },
    events: {
      zh: "事件载荷解释已经被接受的运行时状态变化。",
      en: "Event payloads explain accepted runtime transitions.",
    },
  },
} as const;

export const validationCopy = {
  goalRequired: {
    zh: "目标标题与验收标准不能为空。",
    en: "Goal title and acceptance criteria are required.",
  },
  goalIdRequired: { zh: "请输入目标 ID。", en: "Enter a Goal id." },
  taskIdRequired: { zh: "请输入任务 ID。", en: "Enter a Task id." },
  provisioningRequired: {
    zh: "请选择目标，并填写任务指令与本地工作区。",
    en: "Goal, Task instruction and local workspace are required.",
  },
  provisionMissingTaskId: {
    zh: "任务准备已返回，但缺少持久 task_id。",
    en: "Provisioning returned without a durable task_id.",
  },
  artifactRequired: {
    zh: "所属任务、成果名称、类型与定位符不能为空。",
    en: "Task, Artifact name, kind and locator are required.",
  },
  artifactIdRequired: { zh: "请输入成果 ID。", en: "Enter an Artifact id." },
  topicIdRequired: { zh: "请输入 Topic ID。", en: "Enter a Topic id." },
  topicDepth: { zh: "深度必须是正整数。", en: "Depth must be a positive integer." },
  subscriberRequired: {
    zh: "请选择 Topic 与订阅 Agent。",
    en: "Topic and subscriber Agent are required.",
  },
  payloadObject: {
    zh: "载荷必须是 JSON 对象。",
    en: "Payload must be a JSON object.",
  },
  deliveryAgentRequired: {
    zh: "请选择拥有该交付的订阅 Agent。",
    en: "Select the subscriber Agent that owns this delivery.",
  },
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

export function bilingualText(copy: BilingualCopy): string {
  return `${copy.zh} · ${copy.en}`;
}
