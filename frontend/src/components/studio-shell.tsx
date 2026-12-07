import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown, ChevronRight, CircleDot, FolderGit2, FolderPlus,
  Menu, MessageSquareText, Moon, RefreshCw, Settings2,
  Sun, TerminalSquare, X,
} from "lucide-react";
import { createRuntimeClient } from "../runtime-client/client";
import type { components } from "../runtime-client/schema";
import { projectStudioNavigation, selectedStudioWorktree, type StudioWorktree } from "../studio-projection";
import { runtimeHealthState } from "../runtime-health";
import { StudioChat } from "./studio-chat";
import { StudioInputDialog } from "./studio-dialog";
import { StudioSettingsCenter } from "./studio-settings-center";
import { WatercolorMark } from "./watercolor-mark";
import type { WorkHandoff } from "../work-handoff";
const TerminalWorkspace = lazy(() =>
  import("./terminal-workspace").then((module) => ({ default: module.TerminalWorkspace })),
);

type OrcaInventory = components["schemas"]["OrcaInventoryView"];
type LocalGit = components["schemas"]["LocalGitView"];
type Agent = components["schemas"]["AgentView"];
type Goal = components["schemas"]["GoalView"];
type WorkspaceKey = "overview" | "goals" | "tasks" | "workbench" | "artifacts" | "channels" | "events";
type StudioMode = "chat" | "work";

function getSavedMode(): StudioMode {
  try {
    return window.sessionStorage.getItem("roagent.studio-mode") === "work" ? "work" : "chat";
  } catch { return "chat"; }
}
function shortBranch(branch: string | null) {
  return branch?.replace(/^refs\/heads\//, "") ?? "unknown";
}

export function StudioShell({
  health, knownWorktrees, onOpenConsole,
}: {
  health: unknown;
  agents: readonly Agent[];
  goals: readonly Goal[];
  knownWorktrees: readonly components["schemas"]["KnownWorktreeView"][];
  onOpenConsole: (view: WorkspaceKey) => void;
}) {
  const client = useMemo(() => createRuntimeClient(window.location.origin), []);
  const [mode, setMode] = useState<StudioMode>(getSavedMode);
  const [showSettings, setShowSettings] = useState(false);
  const [chatSettingsRequest, setChatSettingsRequest] = useState(0);
  const [returnFromProviderSettings, setReturnFromProviderSettings] = useState(false);
  const [requestedHandoffId, setRequestedHandoffId] = useState<string | null>(null);
  const [orca, setOrca] = useState<OrcaInventory | null>(null);
  const [git, setGit] = useState<LocalGit | null>(null);
  const [inventoryLoading, setInventoryLoading] = useState(true);
  const [inventoryProblem, setInventoryProblem] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [projectError, setProjectError] = useState("");
  const [addingProject, setAddingProject] = useState(false);
  const [manualProjects, setManualProjects] = useState<LocalGit[]>(() => {
    try {
      const saved: unknown = JSON.parse(window.localStorage.getItem("roagent.local-projects") || "[]");
      return Array.isArray(saved) ? saved.filter((x): x is LocalGit =>
        x && typeof x === "object" && x.available === true &&
        typeof x.repository_root === "string" && Array.isArray(x.worktrees),
      ).slice(0, 16) : [];
    } catch { return []; }
  });
  const [selectedWorktreeKey, setSelectedWorktreeKey] = useState<string | null>(null);
  const [selectedWorktreePath, setSelectedWorktreePath] = useState<string | null>(null);
  const [collapsedProjects, setCollapsedProjects] = useState<string[]>([]);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [appearance, setAppearance] = useState<"light" | "dark">(() => {
    try {
      const saved = window.localStorage.getItem("roagent.appearance");
      if (saved === "light" || saved === "dark") return saved;
    } catch { /* private browsing */ }
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  const requestId = useRef(0);
  const healthReady = runtimeHealthState(health) === "ready";

  useEffect(() => {
    document.documentElement.dataset.roTheme = appearance;
    try { window.localStorage.setItem("roagent.appearance", appearance); } catch { /* optional */ }
  }, [appearance]);
  useEffect(() => {
    try { window.sessionStorage.setItem("roagent.studio-mode", mode); } catch { /* optional */ }
  }, [mode]);
  useEffect(() => {
    const controller = new AbortController();
    const id = ++requestId.current;
    let completed = 0;
    let availableSources = 0;
    const current = () => !controller.signal.aborted && id === requestId.current;
    const finish = () => {
      completed += 1;
      if (!current() || completed !== 2) return;
      setInventoryLoading(false);
      if (availableSources === 0) {
        setInventoryProblem("工作区发现暂不可用；请刷新或添加本地 Git 仓库。");
      }
    };
    setInventoryLoading(true);
    setInventoryProblem("");
    // Git and Orca are independent sources. A stalled Orca CLI must never
    // prevent a verified local Git root from appearing in the Work selector.
    void client.GET("/integrations/local-git", { signal: controller.signal })
      .then(({ data, error }) => {
        if (!current()) return;
        if (error || !data) return;
        setGit(data);
        if (data.available && data.worktrees.length > 0) {
          availableSources += 1;
          setInventoryLoading(false);
        }
        if (data.reason === "source_root_verified_without_git_cli") {
          setInventoryProblem("主工作树已直接验证；其他工作树可通过添加本地仓库打开。");
        }
      })
      .catch(() => { /* Orca and manually registered projects may still work. */ })
      .finally(finish);
    void client.GET("/integrations/orca/inventory", { signal: controller.signal })
      .then(({ data, error }) => {
        if (!current()) return;
        if (error || !data) return;
        setOrca(data);
        if (data.reachable && data.worktrees.length > 0) {
          availableSources += 1;
          setInventoryLoading(false);
        }
      })
      .catch(() => { /* Local Git is independent of Orca's availability. */ })
      .finally(finish);
    // Do not show a permanent loading state if either external CLI stalls.
    const timeout = window.setTimeout(() => {
      if (!current()) return;
      controller.abort();
      setInventoryLoading(false);
      if (availableSources === 0) {
        setInventoryProblem("工作区发现超时；可尝试刷新或添加本地 Git 仓库。");
      }
    }, 8000);
    return () => {
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [client, refreshKey]);

  const projects = useMemo(() => {
    const base = projectStudioNavigation(
      orca?.reachable ? orca.projects : [],
      orca?.reachable ? orca.worktrees : [],
      git?.available ? git.repository_root : null,
      git?.available ? git.worktrees : [],
      knownWorktrees,
    );
    const appended = manualProjects.flatMap((item) => projectStudioNavigation(
      [], [], item.repository_root, item.worktrees, [],
    ));
    const normalized = (path: string) => path.replace(/[\\/]+/g, "/").toLowerCase();
    return [
      ...base,
      ...appended.filter((project) => !base.some((item) =>
        normalized(item.worktrees[0]?.path || "") === normalized(project.worktrees[0]?.path || ""))),
    ];
  }, [orca, git, knownWorktrees, manualProjects]);
  const allTrees = useMemo(() => projects.flatMap((item) => item.worktrees), [projects]);
  const selectedTree = selectedStudioWorktree(
    allTrees, selectedWorktreeKey, selectedWorktreePath,
  );
  useEffect(() => {
    if (selectedTree && !selectedWorktreeKey && !selectedWorktreePath) {
      // A late Orca/Git response must not silently change the first visible
      // worktree after the user sees it in Work and starts typing.
      setSelectedWorktreeKey(selectedTree.id);
      setSelectedWorktreePath(selectedTree.path);
    }
  }, [selectedTree, selectedWorktreeKey, selectedWorktreePath]);
  const selectedProject = projects.find((item) => item.worktrees.some((t) => t.id === selectedTree?.id))
    ?? projects[0] ?? null;

  async function addLocalProject(path: string) {
    if (!path.trim()) return;
    setProjectError("");
    try {
      const ticket = await fetch("/studio/terminal-access").then((r) => r.json()) as { token: string };
      const response = await fetch("/studio/projects/inspect", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-RoAgent-Terminal-Key": ticket.token,
        },
        body: JSON.stringify({ path: path.trim() }),
      });
      if (!response.ok) throw new Error("仓库核验失败");
      const project = await response.json() as LocalGit;
      if (!project.available || !project.repository_root || !project.worktrees.length) {
        throw new Error("该路径不是可用的本地 Git 仓库");
      }
      setManualProjects((previous) => {
        const next = [
          ...previous.filter((item) =>
            item.repository_root?.toLowerCase() !== project.repository_root?.toLowerCase()),
          project,
        ].slice(-16);
        try { window.localStorage.setItem("roagent.local-projects", JSON.stringify(next)); } catch { /* optional */ }
        return next;
      });
    } catch (error) {
      setProjectError(error instanceof Error ? error.message : "本地仓库核验失败");
    }
  }

  function chooseWorktree(tree: StudioWorktree) {
    setSelectedWorktreeKey(tree.id);
    setSelectedWorktreePath(tree.path);
    setSidebarOpen(false);
  }
  function changeMode(next: StudioMode) {
    setMode(next);
    setReturnFromProviderSettings(false);
    setSidebarOpen(false);
  }
  function openProviderSettings() {
    setShowSettings(false);
    setReturnFromProviderSettings(mode === "work");
    setMode("chat");
    setChatSettingsRequest((value) => value + 1);
  }

  return (
    <div className="studio-shell">
      {showSettings ? (
        <StudioSettingsCenter
          appearance={appearance} onAppearanceChange={setAppearance}
          onClose={() => setShowSettings(false)}
          onOpenModels={openProviderSettings}
          onOpenAdvanced={() => { setShowSettings(false); onOpenConsole("overview"); }}
        />
      ) : null}
      {addingProject ? (
        <StudioInputDialog title="添加本地 Git 仓库"
          label="Git 仓库绝对路径" description="仅登记可核验的本机仓库，不会修改其 Git 状态。"
          initialValue="" maxLength={2048} confirmLabel="核验并添加"
          onCancel={() => setAddingProject(false)}
          onSubmit={(path) => {
            setAddingProject(false);
            void addLocalProject(path);
          }} />
      ) : null}
      <aside className={sidebarOpen ? "studio-sidebar open" : "studio-sidebar"} aria-label="项目与工作树">
        <div className="studio-brand">
          <div className="studio-logo"><WatercolorMark size={38} /></div>
          <strong>RoAgent</strong>
          <button type="button" className="studio-icon-button studio-sidebar-dismiss"
            onClick={() => setSidebarOpen(false)} aria-label="关闭项目侧栏">
            <X size={17} aria-hidden="true" />
          </button>
        </div>
        <div className="studio-sidebar-heading">
          <span>项目空间</span>
          <div className="studio-sidebar-tools">
            <button type="button" className="studio-icon-button" title="添加本地 Git 仓库"
              aria-label="添加本地 Git 仓库" onClick={() => setAddingProject(true)}>
              <FolderPlus size={15} aria-hidden="true" />
            </button>
            <button type="button" className="studio-icon-button" title="刷新项目/工作树"
              aria-label="刷新项目和工作树" onClick={() => setRefreshKey((n) => n + 1)}>
              <RefreshCw size={15} aria-hidden="true" />
            </button>
          </div>
        </div>
        {projectError ? <p className="studio-project-error" role="alert">{projectError}</p> : null}
        <div className="studio-project-scroller">
          {projects.length ? projects.map((project) => {
            const open = !collapsedProjects.includes(project.id);
            return (
              <div className="studio-project" key={project.id}>
                <button type="button" className="studio-project-title"
                  onClick={() => setCollapsedProjects((previous) => previous.includes(project.id)
                    ? previous.filter((id) => id !== project.id) : [...previous, project.id])}
                  aria-expanded={open}>
                  {open ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                  <FolderGit2 size={15} aria-hidden="true" />
                  <span>{project.label}</span>
                  <small>{project.source}</small>
                </button>
                {open ? (
                  <div className="studio-tree-list">
                    {project.worktrees.map((tree) => (
                      <button type="button" key={tree.id}
                        onClick={() => chooseWorktree(tree)}
                        className={selectedTree?.id === tree.id ? "studio-tree-item active" : "studio-tree-item"}
                        title={tree.path}
                        aria-current={selectedTree?.id === tree.id ? "location" : undefined}>
                        <span className={tree.parentId ? "studio-tree-marker child" : "studio-tree-marker"} aria-hidden="true" />
                        <span className="studio-tree-label">
                          <strong>{tree.label}</strong>
                          <small>{shortBranch(tree.branch)}</small>
                        </span>
                        {tree.claimedBy ? <CircleDot size={13} aria-label="Runtime 已占用" /> : null}
                      </button>
                    ))}
                    {!project.worktrees.length ? <span className="studio-tree-empty">暂无工作树</span> : null}
                  </div>
                ) : null}
              </div>
            );
          }) : (
            <div className="studio-empty-tree">
              <FolderGit2 size={20} aria-hidden="true" />
              <span>{inventoryLoading ? "正在发现项目…" : "暂无可观察的项目"}</span>
              <small>{inventoryProblem || "本地 Git 或 Orca 连接后会显示项目。"}</small>
            </div>
          )}
        </div>
        <div className="studio-sidebar-foot">
          <span className={healthReady ? "studio-health-dot live" : "studio-health-dot"} />
          <span>{healthReady ? "Runtime 已连接" : "Runtime 未连接"}</span>
          <button type="button" onClick={() => setShowSettings(true)}>
            设置 <Settings2 size={14} aria-hidden="true" />
          </button>
        </div>
      </aside>

      {sidebarOpen ? <button type="button" className="studio-sidebar-backdrop"
        aria-label="关闭侧栏" onClick={() => setSidebarOpen(false)} /> : null}
      <main className="studio-main">
        <header className="studio-topbar">
          <div className="studio-breadcrumb">
            <button type="button" className="studio-icon-button studio-menu"
              aria-label="打开项目侧栏" onClick={() => setSidebarOpen(true)}>
              <Menu size={18} aria-hidden="true" />
            </button>
            <span>{selectedProject?.label ?? "工作空间"}</span>
            <ChevronRight size={13} aria-hidden="true" />
            <strong>{selectedTree?.label ?? "未选工作树"}</strong>
          </div>
          <div className="studio-mode-switch" role="group" aria-label="切换 Chat / Work 模式">
            <button type="button" className={mode === "chat" ? "selected" : ""}
              aria-pressed={mode === "chat"} onClick={() => changeMode("chat")}>
              <MessageSquareText size={15} aria-hidden="true" /> Chat
            </button>
            <button type="button" className={mode === "work" ? "selected" : ""}
              aria-pressed={mode === "work"} onClick={() => changeMode("work")}>
              <TerminalSquare size={15} aria-hidden="true" /> Work
            </button>
          </div>
          <div className="studio-topbar-right">
            <button type="button" className="studio-icon-button"
              aria-label="切换深色或浅色主题"
              onClick={() => setAppearance((previous) => previous === "dark" ? "light" : "dark")}>
              {appearance === "dark" ? <Sun size={17} aria-hidden="true" /> : <Moon size={17} aria-hidden="true" />}
            </button>
            <button type="button" className="studio-icon-button" title="设置"
              aria-label="打开设置" onClick={() => setShowSettings(true)}>
              <Settings2 size={17} aria-hidden="true" />
            </button>
          </div>
        </header>
        {mode === "chat" ? (
          <StudioChat selectedTree={selectedTree}
            settingsRequestId={chatSettingsRequest}
            onSettingsClosed={() => {
              setChatSettingsRequest(0);
              if (returnFromProviderSettings) {
                setReturnFromProviderSettings(false);
                setMode("work");
              }
            }}
            onHandoff={(handoff: WorkHandoff) => {
            setRequestedHandoffId(handoff.id);
            setMode("work");
          }} />
        ) : (
          <Suspense fallback={<div className="studio-terminal-loading">正在载入本机终端…</div>}>
            <TerminalWorkspace selectedTree={selectedTree} preferredHandoffId={requestedHandoffId} />
          </Suspense>
        )}
      </main>
    </div>
  );
}
