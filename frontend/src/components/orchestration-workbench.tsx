import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  Blocks,
  Bot,
  CircleAlert,
  FolderGit2,
  GitBranch,
  Layers3,
  RefreshCw,
  Workflow,
} from "lucide-react";

import { OrcaProjectBrowser } from "./orca-project-browser";
import { OrcaWorkerLifecycleCard } from "./orca-worker-lifecycle";
import { createRuntimeClient } from "../runtime-client/client";
import type { components } from "../runtime-client/schema";
import {
  projectWorktreeRows,
  summarizeWorkbench,
  type WorkbenchAgent,
  type WorkbenchTask,
  type WorkbenchWorktree,
} from "../orchestration-projection";

type OrcaStatus = components["schemas"]["OrcaStatusView"];
type OrcaInventory = components["schemas"]["OrcaInventoryView"];

function EvidenceState({
  title,
  description,
  condition,
  unavailable = false,
  unknownText = "未接入",
}: {
  title: string;
  description: string;
  condition: boolean;
  unavailable?: boolean;
  unknownText?: string;
}) {
  return (
    <div className="workbench-readiness-row">
      <span
        className={
          unavailable ? "workbench-readiness-dot unknown"
            : condition ? "workbench-readiness-dot ready" : "workbench-readiness-dot waiting"
        }
        aria-hidden="true"
      />
      <div>
        <strong>{title}</strong>
        <small>{description}</small>
      </div>
      <span className="workbench-readiness-label">
        {unavailable ? unknownText : condition ? "已观测" : "待满足"}
      </span>
    </div>
  );
}

function externalState(status: OrcaStatus | null): {
  label: string;
  detail: string;
  running: boolean;
} {
  if (status === null) {
    return { label: "尚无观测", detail: "未获得 Orca CLI 状态", running: false };
  }
  if (!status.installed) {
    return { label: "未发现 CLI", detail: "Orca 未在当前运行环境的 PATH 中", running: false };
  }
  if (status.reachable) {
    return {
      label: "运行中",
      detail: "来自 Orca CLI status --json 的实时观测",
      running: true,
    };
  }
  if (status.reason === "not_running") {
    return {
      label: "未运行",
      detail: "Orca 已安装，但 Runtime 当前没有启动",
      running: false,
    };
  }
  return {
    label: "无法验证",
    detail: status.reason === "timeout"
      ? "Orca 状态请求超时，不能据此判断退出"
      : "Orca CLI 尚未提供可验证的运行时状态",
    running: false,
  };
}

export function OrchestrationWorkbench({
  worktrees,
  agents,
  tasks,
  worktreeError,
  runtimeReady,
  onOpenTasks,
}: {
  worktrees: readonly WorkbenchWorktree[];
  agents: readonly WorkbenchAgent[];
  tasks: readonly WorkbenchTask[];
  worktreeError: string;
  runtimeReady: boolean;
  onOpenTasks: () => void;
}) {
  const client = useMemo(
    () => createRuntimeClient(window.location.origin),
    [],
  );
  const latestProbeId = useRef(0);
  const activeAbort = useRef<AbortController | null>(null);
  const [orcaStatus, setOrcaStatus] = useState<OrcaStatus | null>(null);
  const [orcaInventory, setOrcaInventory] = useState<OrcaInventory | null>(null);
  const [orcaError, setOrcaError] = useState("");
  const [orcaInventoryError, setOrcaInventoryError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [selectedResourceId, setSelectedResourceId] = useState<string | null>(null);

  const rows = useMemo(
    () => projectWorktreeRows(worktrees, tasks),
    [worktrees, tasks],
  );
  const summary = useMemo(
    () => summarizeWorkbench(worktrees, agents, tasks),
    [worktrees, agents, tasks],
  );
  const selected = rows.find((row) => row.resourceId === selectedResourceId)
    ?? rows[0]
    ?? null;
  const orca = externalState(orcaStatus);

  const refreshOrca = useCallback(async () => {
    activeAbort.current?.abort();
    const controller = new AbortController();
    activeAbort.current = controller;
    const requestId = ++latestProbeId.current;
    setRefreshing(true);
    setOrcaError("");
    setOrcaInventoryError("");
    try {
      const [statusResult, inventoryResult] = await Promise.allSettled([
        client.GET("/integrations/orca/status", { signal: controller.signal }),
        client.GET("/integrations/orca/inventory", { signal: controller.signal }),
      ]);
      if (requestId !== latestProbeId.current || controller.signal.aborted) {
        return;
      }
      if (
        statusResult.status === "fulfilled" &&
        !statusResult.value.error &&
        statusResult.value.data
      ) {
        setOrcaStatus(statusResult.value.data);
      } else {
        setOrcaStatus(null);
        setOrcaError("Orca 状态观测失败，不能据此判断外部 Runtime 已退出。");
      }
      if (
        inventoryResult.status === "fulfilled" &&
        !inventoryResult.value.error &&
        inventoryResult.value.data
      ) {
        setOrcaInventory(inventoryResult.value.data);
      } else {
        setOrcaInventory(null);
        setOrcaInventoryError("外部 Project/Worktree 清单无法读取；没有推断其数量或占用状态。");
      }
    } catch {
      if (requestId === latestProbeId.current && !controller.signal.aborted) {
        setOrcaStatus(null);
        setOrcaInventory(null);
        setOrcaError("Orca 状态观测失败，未推断外部工作树或 Agent 状态。");
        setOrcaInventoryError("外部 Project/Worktree 清单无法读取。");
      }
    } finally {
      if (requestId === latestProbeId.current && !controller.signal.aborted) {
        setRefreshing(false);
      }
    }
  }, [client]);

  useEffect(() => {
    void refreshOrca();
    return () => {
      latestProbeId.current += 1;
      activeAbort.current?.abort();
    };
  }, [refreshOrca]);

  return (
    <div className="workspace-stack workbench-workspace">
      <header className="workbench-intro">
        <div className="workbench-eyebrow">
          <Workflow aria-hidden="true" size={16} />
          <span>工作组织 / Workbench</span>
        </div>
        <h2>工作树与执行上下文</h2>
        <p>查看已登记工作树、资源占用和外部项目；需要执行时进入任务工作区。</p>
      </header>

      <div className="workbench-stat-grid" aria-label="Runtime 投影概要">
        <div>
          <span>运行时工作树</span>
          <strong>{runtimeReady ? summary.rememberedWorktrees : "—"}</strong>
          <small>Runtime known worktrees</small>
        </div>
        <div>
          <span>空闲工作树</span>
          <strong>{runtimeReady ? summary.availableWorktrees : "—"}</strong>
          <small>尚未声明占用</small>
        </div>
        <div>
          <span>活动 Agent</span>
          <strong>{runtimeReady ? summary.activeAgents : "—"}</strong>
          <small>Runtime accepted state</small>
        </div>
        <div>
          <span>执行中任务</span>
          <strong>{runtimeReady ? summary.runningTasks : "—"}</strong>
          <small>RUNNING / CANCELLING</small>
        </div>
      </div>

      <div className="workbench-split">
        <section className="workbench-panel workbench-worktrees">
          <div className="workbench-panel-heading">
            <div>
              <span className="workbench-caption">01 / CODEX + ORCA</span>
              <h3><GitBranch aria-hidden="true" size={16} /> 工作树</h3>
            </div>
            <span className="workbench-source">Runtime Core</span>
          </div>
          <p className="workbench-help">选择一个已登记的工作树，查看它的占用关系。</p>
          {worktreeError ? (
            <div className="error-banner" role="alert">
              工作树清单加载失败：{worktreeError}
            </div>
          ) : null}
          <div className="workbench-worktree-list" aria-label="已记录的工作树">
            {rows.length ? rows.map((row) => (
              <button
                key={row.resourceId}
                type="button"
                className={
                  selected?.resourceId === row.resourceId
                    ? "workbench-tree-row selected" : "workbench-tree-row"
                }
                onClick={() => setSelectedResourceId(row.resourceId)}
                aria-pressed={selected?.resourceId === row.resourceId}
              >
                <FolderGit2 aria-hidden="true" size={16} strokeWidth={1.8} />
                <span className="workbench-tree-name">
                  <strong>{row.displayName}</strong>
                  <small title={row.path}>{row.path}</small>
                </span>
                <span className={
                  row.available ? "workbench-tree-state free" : "workbench-tree-state busy"
                }>
                  {row.available ? "空闲" : "已占用"}
                </span>
              </button>
            )) : (
              <div className="workbench-list-empty">
                <FolderGit2 aria-hidden="true" size={24} />
                <strong>{runtimeReady ? "暂无已记录工作树" : "等待 Runtime 连接"}</strong>
                <small>
                  {runtimeReady
                    ? "通过任务准备流程首次登记工作树；这不表示本机 Git 没有其他工作树。"
                    : "连接 Runtime 后才可以读取可信的历史工作树投影。"}
                </small>
              </div>
            )}
          </div>
        </section>

        <section className="workbench-panel workbench-detail">
          <div className="workbench-panel-heading">
            <div>
              <span className="workbench-caption">02 / WORKTREE CONTEXT</span>
              <h3><Layers3 aria-hidden="true" size={16} /> 执行上下文</h3>
            </div>
            <span className="workbench-source">Read-only</span>
          </div>
          {selected ? (
            <div className="workbench-detail-body">
              <h4>{selected.displayName}</h4>
              <code className="workbench-path">{selected.path}</code>
              <div className="workbench-detail-facts">
                <div><span>占用关系</span><strong>{selected.available ? "未被 Runtime Claim" : "已被 Task 占用"}</strong></div>
                <div><span>关联任务</span><strong>{selected.ownerTask?.title ?? (selected.ownerTaskId ? "关联任务尚未载入" : "暂无")}</strong></div>
                <div><span>Resource ID</span><code>{selected.resourceId}</code></div>
                {selected.ownerTaskId ? <div><span>Task ID</span><code>{selected.ownerTaskId}</code></div> : null}
              </div>
              <p className="workbench-help">新任务执行前，Runtime Core 会再次核对独占资源。</p>
              <button type="button" className="button-secondary" onClick={onOpenTasks}>
                前往任务操作 <ArrowUpRight aria-hidden="true" size={14} />
              </button>
            </div>
          ) : (
            <div className="workbench-detail-empty">
              <Blocks aria-hidden="true" size={29} />
              <h4>从工作树开始组织执行</h4>
              <p>项目内容、智能体终端及审查将在完成身份绑定后聚合到这里。</p>
              <button type="button" className="button-secondary" onClick={onOpenTasks}>
                打开任务工作区 <ArrowUpRight aria-hidden="true" size={14} />
              </button>
            </div>
          )}
        </section>
      </div>

      <OrcaProjectBrowser
        inventory={orcaInventory}
        refreshing={refreshing}
        error={orcaInventoryError}
      />

      <details className="console-workbench-advanced">
        <summary>
          <span>高级诊断</span>
          <small>子智能体准备条件 · Orca 连接 · 生命周期管理</small>
        </summary>
        <div className="console-workbench-advanced-content">
          <OrcaWorkerLifecycleCard />
          <div className="workbench-bottom-grid">
        <section className="workbench-panel workbench-readiness">
          <div className="workbench-panel-heading">
            <div>
              <span className="workbench-caption">04 / ORCA-SUB GATE</span>
              <h3><Bot aria-hidden="true" size={16} /> 子智能体准备条件</h3>
            </div>
          </div>
          <EvidenceState
            title="Runtime Core"
            description="统一任务与资源声明的接受权威"
            condition={runtimeReady}
          />
          <EvidenceState
            title="空闲历史工作树"
            description="可选可复用目录；正式派发仍须再次验收"
            condition={runtimeReady && summary.availableWorktrees > 0}
          />
          <EvidenceState
            title="活动 Agent"
            description="至少一个 Runtime 已接受的 ACTIVE Agent"
            condition={runtimeReady && summary.activeAgents > 0}
          />
          <EvidenceState
            title="Orca Runtime"
            description="仅代表外部 Orca CLI 可连接"
            condition={orca.running}
            unavailable={orcaStatus === null}
            unknownText="未验证"
          />
          <EvidenceState
            title="Orca 服务访问边界"
            description="--no-pairing 不等于仅回环监听；必须验证端口访问控制与权限"
            condition={false}
            unavailable
            unknownText="未验收"
          />
          <EvidenceState
            title="Dispatch 回执适配器"
            description="尚未绑定 Orca DispatchId / worker_done 验收"
            condition={false}
            unavailable
          />
          <div className="workbench-note">
            <CircleAlert aria-hidden="true" size={15} />
            <p>已接入 Orca 项目与工作树的只读清单；Dispatch 回执和跨系统资源所有权仍未接入。不得据此启动无人监督的 Orca-sub 派发。</p>
          </div>
        </section>

        <section className="workbench-panel workbench-orca">
          <div className="workbench-panel-heading">
            <div>
              <span className="workbench-caption">05 / EXTERNAL EXECUTION</span>
              <h3><Activity aria-hidden="true" size={16} /> Orca 连接</h3>
            </div>
            <button
              type="button"
              className="workbench-refresh"
              disabled={refreshing}
              onClick={() => void refreshOrca()}
              aria-label="刷新 Orca 运行状态及项目清单"
            >
              <RefreshCw aria-hidden="true" size={15} className={refreshing ? "refresh-spinning" : undefined} />
            </button>
          </div>
          <div className="workbench-orca-state">
            <span className={orca.running ? "workbench-indicator online" : "workbench-indicator"} />
            <div>
              <strong>{refreshing && !orcaStatus ? "检查中" : orca.label}</strong>
              <small>{orca.detail}</small>
            </div>
          </div>
          {orcaError ? <div className="workbench-orca-error" role="status">{orcaError}</div> : null}
          <p className="workbench-help">
            {orcaStatus ? "最近检查：" + new Date(orcaStatus.observed_at).toLocaleString("zh-CN") : "尚未获取时间戳"}
          </p>
          <div className="workbench-orca-future">
            <span>阶段边界</span>
            <strong>Project → Worktree → Run → Task → Dispatch → Worker</strong>
            <small>
              Orca 负责其自身执行事件；RoAgent 不会把 CLI 在线、终端结束或 Agent 文本直接当成任务完成。
            </small>
          </div>
        </section>
          </div>
        </div>
      </details>
    </div>
  );
}
