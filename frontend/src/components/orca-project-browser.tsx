import { useMemo, useState } from "react";
import { ChevronRight, FolderGit2, GitBranch, Layers3, Network } from "lucide-react";

import type { components } from "../runtime-client/schema";

type OrcaInventory = components["schemas"]["OrcaInventoryView"];

function countText(value: number | null): string {
  return value === null ? "未知" : String(value);
}

export function OrcaProjectBrowser({
  inventory,
  refreshing,
  error,
}: {
  inventory: OrcaInventory | null;
  refreshing: boolean;
  error: string;
}) {
  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [selectedWorktreeId, setSelectedWorktreeId] = useState<string | null>(null);

  const projects = inventory?.projects ?? [];
  const worktrees = inventory?.worktrees ?? [];
  const selectedProject = projects.find((item) => item.external_id === selectedProjectId)
    ?? projects[0] ?? null;
  const belonging = useMemo(
    () => selectedProject
      ? worktrees.filter((item) => item.project_id === selectedProject.external_id)
      : [],
    [selectedProject, worktrees],
  );
  const selectedWorktree = belonging.find((item) => item.external_id === selectedWorktreeId)
    ?? belonging[0] ?? null;

  const complete = inventory?.reachable === true
    && inventory.problems.length === 0 && !inventory.truncated;
  const state = inventory === null
    ? (refreshing ? "读取中" : "尚未观测")
    : inventory.reachable
      ? (complete ? "已同步 · 只读" : "部分观测")
      : "Orca 未连接";

  return (
    <section className="workbench-panel workbench-external" aria-label="Orca 外部项目与工作树">
      <header className="workbench-panel-heading">
        <div>
          <span className="workbench-caption">03 / ORCA EXTERNAL INVENTORY</span>
          <h3><Network aria-hidden="true" size={16} /> Orca 项目与工作树</h3>
        </div>
        <span className="workbench-source" data-orca-inventory-status={state}>
          Orca CLI · {state}
        </span>
      </header>
      <p className="workbench-help">
        Orca 的外部 Project 与 Worktree 身份独立展示；不按名称、路径相似度或分支名称推断为
        RoAgent 已领取资源。这里不会执行 Orca 命令或改变工作树。
      </p>

      {error ? <div className="workbench-orca-error" role="status">{error}</div> : null}
      {inventory?.problems.length ? (
        <div className="workbench-inventory-warning" role="status">
          部分数据不可验证：{inventory.problems.join("、")}
        </div>
      ) : null}
      {inventory?.truncated ? (
        <p className="workbench-inventory-warning">清单已截断，仅展示前 100 条记录，不用于资源所有权判断。</p>
      ) : null}

      <div className="workbench-orca-counts" aria-label="Orca 已观测实体统计">
        <span>Projects <strong>{countText(inventory?.project_count ?? null)}</strong></span>
        <span>Worktrees <strong>{countText(inventory?.worktree_count ?? null)}</strong></span>
        <span>Terminals <strong>{countText(inventory?.terminal_count ?? null)}</strong></span>
        <small>{inventory ? "观测于 " + new Date(inventory.observed_at).toLocaleString("zh-CN") : "无观测时间"}</small>
      </div>

      {inventory?.reachable && projects.length ? (
        <div className="workbench-orca-grid">
          <div className="workbench-project-list" aria-label="Orca 项目">
            {projects.map((project) => {
              const count = worktrees.filter((item) => item.project_id === project.external_id).length;
              const active = project.external_id === selectedProject?.external_id;
              return (
                <button
                  key={project.external_id}
                  type="button"
                  className={active ? "workbench-project-row selected" : "workbench-project-row"}
                  aria-pressed={active}
                  onClick={() => {
                    setSelectedProjectId(project.external_id);
                    setSelectedWorktreeId(null);
                  }}
                >
                  <Layers3 size={15} aria-hidden="true" />
                  <span>
                    <strong>{project.display_name || "未命名项目"}</strong>
                    <small>{project.kind || "unknown"} · {count} worktrees</small>
                  </span>
                  <ChevronRight aria-hidden="true" size={14} />
                </button>
              );
            })}
          </div>

          <div className="workbench-project-context">
            <div className="workbench-project-summary">
              <span className="workbench-caption">PROJECT / {selectedProject?.kind || "unknown"}</span>
              <h4>{selectedProject?.display_name || "未命名项目"}</h4>
            </div>

            <div className="workbench-orca-tree" aria-label="Orca 工作树">
              {belonging.length ? belonging.map((worktree) => {
                const active = selectedWorktree?.external_id === worktree.external_id;
                return (
                  <button
                    key={worktree.external_id}
                    type="button"
                    className={active ? "workbench-orca-tree-row selected" : "workbench-orca-tree-row"}
                    aria-pressed={active}
                    onClick={() => setSelectedWorktreeId(worktree.external_id)}
                  >
                    <FolderGit2 aria-hidden="true" size={16} />
                    <span>
                      <strong>{worktree.display_name || worktree.path.split(/[\\/]/).at(-1) || "worktree"}</strong>
                      <small>{worktree.parent_id ? "↳ Orca 子工作树" : "Orca 根工作树"} · {worktree.host_id}</small>
                    </span>
                    {worktree.is_archived ? <em>已归档</em> : null}
                  </button>
                );
              }) : (
                <div className="workbench-orca-tree-empty">
                  此 Project 当前没有 Orca 已记录的工作树。
                </div>
              )}
            </div>

            {selectedWorktree ? (
              <div className="workbench-orca-tree-detail">
                <div><span>实际路径</span><code>{selectedWorktree.path}</code></div>
                <div><span>Git 分支</span><code>{selectedWorktree.branch ?? "未知"}</code></div>
                <div><span>执行主机</span><strong>{selectedWorktree.host_id}</strong></div>
                <div><span>Orca 关系</span>
                  <strong>
                    {selectedWorktree.parent_id
                      ? "Child Worktree（仅 Orca 层级）"
                      : selectedWorktree.is_main_worktree ? "Main Worktree" : "Root Worktree"}
                  </strong>
                </div>
              </div>
            ) : null}
          </div>
        </div>
      ) : (
        <div className="workbench-orca-tree-empty workbench-orca-unavailable">
          <GitBranch aria-hidden="true" size={23} />
          <strong>{inventory?.reachable ? "没有 Project 记录" : state}</strong>
          <p>
            {inventory?.reachable
              ? "可能尚未将本机 Git 仓库登记到 Orca，或者项目清单查询失败。"
              : "只有 Orca 运行并返回实际数据后，这里才会显示可信的外部项目清单。"}
          </p>
        </div>
      )}
    </section>
  );
}
