/** Read-only unified navigation projection.
 * Source provenance remains distinct: Orca/Git paths do not confer Runtime claims.
 */
export type StudioWorktree = {
  id: string;
  label: string;
  path: string;
  source: "orca" | "git" | "runtime";
  branch: string | null;
  parentId: string | null;
  claimedBy: string | null;
};

export type StudioProject = {
  id: string;
  label: string;
  source: "orca" | "git" | "runtime";
  worktrees: StudioWorktree[];
};

export type OrcaProject = { external_id: string; display_name: string };
export type OrcaTree = {
  external_id: string;
  project_id: string | null;
  path: string;
  display_name: string;
  branch: string | null;
  parent_id: string | null;
};
export type GitTree = { path: string; branch: string | null };
export type RuntimeTree = {
  resource_id: string; locator: string; active_task_id: string | null;
};

const basename = (value: string) =>
  value.replace(/[\\/]+$/, "").split(/[\\/]/).at(-1) || value;

const normalizedTreePath = (value: string) =>
  value.replace(/[\\/]+/g, "/").replace(/\/$/, "").toLowerCase();

/** Keep an explicitly selected worktree across a change of evidence source. */
export function selectedStudioWorktree(
  trees: readonly StudioWorktree[], selectedId: string | null,
  selectedPath: string | null,
): StudioWorktree | null {
  if (selectedId || selectedPath) {
    // A missing explicitly selected target is NOT permission to execute in
    // another project's first terminal. Require a new explicit selection.
    return trees.find((tree) => tree.id === selectedId)
      ?? (selectedPath ? trees.find((tree) =>
        normalizedTreePath(tree.path) === normalizedTreePath(selectedPath)) : undefined)
      ?? null;
  }
  // Prefer the local installed checkout for first-time Work usage.
  return trees.find((tree) => tree.source === "git") ?? trees[0] ?? null;
}

/**
 * Navigation must preserve a verified local Git checkout alongside Orca's
 * project list. Replacing the entire list when Orca finishes asynchronously
 * can silently switch the selected Work target underneath the user.
 *
 * Equivalent normalized paths are deduplicated only for UI display. No path
 * similarity establishes ownership or authorization for terminal creation.
 */
export function projectStudioNavigation(
  orcaProjects: readonly OrcaProject[],
  orcaWorktrees: readonly OrcaTree[],
  localGitRoot: string | null,
  gitWorktrees: readonly GitTree[],
  runtimeWorktrees: readonly RuntimeTree[],
): StudioProject[] {
  const projects: StudioProject[] = orcaProjects.map((item) => ({
    id: "orca:" + item.external_id,
    label: item.display_name || "Orca Project",
    source: "orca",
    worktrees: orcaWorktrees
      .filter((tree) => tree.project_id === item.external_id)
      .map((tree) => ({
        id: "orca:" + tree.external_id,
        label: tree.display_name || basename(tree.path),
        path: tree.path,
        source: "orca" as const,
        branch: tree.branch,
        parentId: tree.parent_id ? "orca:" + tree.parent_id : null,
        claimedBy: null,
      })),
  }));
  if (localGitRoot && gitWorktrees.length) {
    const visible = new Set(
      projects.flatMap((project) => project.worktrees)
        .map((tree) => normalizedTreePath(tree.path)),
    );
    const uniqueGitTrees = gitWorktrees.filter(
      (tree) => !visible.has(normalizedTreePath(tree.path)),
    );
    if (uniqueGitTrees.length) {
      projects.push({
        id: "git:" + localGitRoot,
        label: basename(localGitRoot),
        source: "git",
        worktrees: uniqueGitTrees.map((tree) => ({
          id: "git:" + tree.path,
          label: basename(tree.path),
          path: tree.path,
          source: "git",
          branch: tree.branch,
          parentId: null,
          claimedBy: null,
        })),
      });
    }
  }
  if (!projects.length && runtimeWorktrees.length) {
    projects.push({
      id: "runtime:known",
      label: "已知工作树",
      source: "runtime",
      worktrees: runtimeWorktrees.map((tree) => ({
        id: "runtime:" + tree.resource_id,
        label: basename(tree.locator),
        path: tree.locator,
        source: "runtime",
        branch: null,
        parentId: null,
        claimedBy: tree.active_task_id,
      })),
    });
  }
  return projects;
}
