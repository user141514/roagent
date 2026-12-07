import { Activity, ArrowRight, ListTodo, Target, Workflow } from "lucide-react";
import type { WorkspaceKey } from "./mission-shell";

type ConsoleMetrics = {
  tasks: number | null;
  running: number | null;
  claimedWorktrees: number | null;
  activeAgents: number | null;
};

const shortcuts = [
  { key: "tasks", title: "任务", english: "Tasks", detail: "查看执行状态，运行或恢复任务", icon: ListTodo },
  { key: "workbench", title: "工作台", english: "Workbench", detail: "检查工作树、Agent 与资源占用", icon: Workflow },
  { key: "goals", title: "目标", english: "Goals", detail: "管理目标与验收标准", icon: Target },
] as const;

export function ConsoleOverview({
  metrics, runtimeState, onNavigate,
}: {
  metrics: ConsoleMetrics;
  runtimeState: "ready" | "unavailable" | "checking";
  onNavigate: (view: WorkspaceKey) => void;
}) {
  const statusText = runtimeState === "ready" ? "运行环境正常" :
    runtimeState === "unavailable" ? "运行环境不可用" : "正在检查运行环境";
  const summaries = [
    { label: "已记录任务", value: metrics.tasks, detail: "Runtime Tasks" },
    { label: "执行中", value: metrics.running, detail: "Running / Queued" },
    { label: "已占用工作树", value: metrics.claimedWorktrees, detail: "Resource Claims" },
    { label: "活动 Agent", value: metrics.activeAgents, detail: "Active Agents" },
  ];

  return (
    <div className="console-overview workspace-stack" aria-label="高级控制台总览">
      <section className="console-overview-hero">
        <div>
          <span className="console-overview-eyebrow">OPERATIONS / OVERVIEW</span>
          <h2>看清状态，再执行操作。</h2>
          <p>这里聚合当前运行时状态。需要执行、恢复或调查时，进入对应工作区。</p>
        </div>
        <button type="button" className="console-overview-primary"
          onClick={() => onNavigate("tasks")}>
          打开任务 <ArrowRight size={16} aria-hidden="true" />
        </button>
      </section>

      <section className="console-overview-section" aria-label="运行时摘要">
        <div className="console-overview-section-heading">
          <h3>运行摘要</h3><span>RUNTIME SNAPSHOT</span>
        </div>
        <div className="console-overview-stats">
          {summaries.map((metric) => (
            <div className="console-overview-stat" key={metric.label}>
              <span>{metric.label}</span>
              <strong>{metric.value === null ? "—" : metric.value}</strong>
              <small>{metric.value === null ? "当前无法确认" : metric.detail}</small>
            </div>
          ))}
        </div>
      </section>

      <section className="console-overview-section" aria-label="常用入口">
        <div className="console-overview-section-heading">
          <h3>开始工作</h3><span>QUICK ACCESS</span>
        </div>
        <div className="console-overview-shortcuts">
          {shortcuts.map((item) => {
            const Icon = item.icon;
            return (
              <button className="console-overview-shortcut" type="button" key={item.key}
                onClick={() => onNavigate(item.key)}>
                <span className="console-overview-shortcut-icon">
                  <Icon size={18} strokeWidth={1.75} aria-hidden="true" />
                </span>
                <span className="console-overview-shortcut-copy">
                  <strong>{item.title}<small>{item.english}</small></strong>
                  <span>{item.detail}</span>
                </span>
                <ArrowRight size={16} className="console-overview-shortcut-arrow" aria-hidden="true" />
              </button>
            );
          })}
        </div>
      </section>

      <section className="console-overview-bottom">
        <div className="console-overview-health">
          <Activity size={18} aria-hidden="true" />
          <div>
            <strong>{statusText}</strong>
            <span>所有操作仍由 Runtime Core 确认。</span>
          </div>
        </div>
        <button type="button" onClick={() => onNavigate("events")}>
          <Activity size={15} aria-hidden="true" /> 查看事件 <ArrowRight size={14} aria-hidden="true" />
        </button>
      </section>
    </div>
  );
}
