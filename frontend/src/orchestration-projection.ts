/**
 * Pure read-only presentation projection for the unified Workbench.
 *
 * IMPORTANT: This file never grants ownership or accepts task status.
 * It only summarizes Runtime Core data; the final resource claim is still
 * checked transactionally by Runtime Core on Task provisioning.
 */
export type WorkbenchWorktree = Readonly<{
  resource_id: string;
  locator: string;
  active_task_id: string | null;
  last_used_at: string;
}>;

export type WorkbenchTask = Readonly<{
  task_id: string;
  title: string;
  state: string;
  agent_id: string;
}>;

export type WorkbenchAgent = Readonly<{
  agent_id: string;
  name: string;
  state: string;
}>;

export type WorktreeRow = Readonly<{
  resourceId: string;
  path: string;
  displayName: string;
  ownerTaskId: string | null;
  ownerTask: WorkbenchTask | null;
  available: boolean;
}>;

export function projectWorktreeRows(
  worktrees: readonly WorkbenchWorktree[],
  tasks: readonly WorkbenchTask[],
): WorktreeRow[] {
  const taskById = new Map(tasks.map((task) => [task.task_id, task]));
  return worktrees.map((item) => {
    const segments = item.locator.replace(/[\\/]+$/, "").split(/[\\/]/);
    return {
      resourceId: item.resource_id,
      path: item.locator,
      displayName: segments.at(-1) || item.locator,
      ownerTaskId: item.active_task_id,
      ownerTask: item.active_task_id
        ? (taskById.get(item.active_task_id) ?? null)
        : null,
      available: item.active_task_id === null,
    };
  });
}

export function summarizeWorkbench(
  worktrees: readonly WorkbenchWorktree[],
  agents: readonly WorkbenchAgent[],
  tasks: readonly WorkbenchTask[],
) {
  return {
    rememberedWorktrees: worktrees.length,
    availableWorktrees: worktrees.filter((item) => item.active_task_id === null).length,
    claimedWorktrees: worktrees.filter((item) => item.active_task_id !== null).length,
    activeAgents: agents.filter((item) => item.state === "active").length,
    runningTasks: tasks.filter(
      (item) => item.state === "running" || item.state === "cancelling",
    ).length,
  };
}
