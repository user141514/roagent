from __future__ import annotations

from roagent.runtime_core.runtime import RuntimeCore


def _active_agent(runtime: RuntimeCore) -> str:
    agent_id = runtime.create_agent(
        command_id="known-worktree-agent-create",
        name="worker",
    ).result["agent_id"]
    runtime.configure_agent(
        command_id="known-worktree-agent-configure",
        agent_id=agent_id,
    )
    runtime.activate_agent(
        command_id="known-worktree-agent-activate",
        agent_id=agent_id,
    )
    return agent_id


def _goal(runtime: RuntimeCore) -> str:
    return runtime.create_goal(
        command_id="known-worktree-goal-create",
        title="Known worktree reuse",
        acceptance_criteria="Previously used absolute worktrees are browseable.",
    ).result["goal_id"]


def test_known_worktrees_excludes_non_worktree_and_legacy_relative_resources(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        runtime.create_resource(
            command_id="known-worktree-file-resource",
            kind="file",
            locator=str(tmp_path / "report.md"),
        )
        runtime.create_resource(
            command_id="known-worktree-relative-resource",
            kind="worktree",
            locator="relative/worktree",
        )

        assert runtime.list_known_worktrees() == []


def test_known_worktree_projection_reports_active_owner_and_released_history(tmp_path):
    worktree = tmp_path / "repo-a"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        goal_id = _goal(runtime)

        provisioned = runtime.provision_task(
            command_id="known-worktree-provision-active",
            goal_id=goal_id,
            title="active work",
            worktree_locator=str(worktree),
            agent_id=agent_id,
        )
        task_id = provisioned.result["task_id"]
        resource_id = provisioned.result["resource_id"]

        known = runtime.list_known_worktrees()
        assert len(known) == 1
        assert known[0].resource_id == resource_id
        assert known[0].locator == str(worktree.resolve())
        assert known[0].active_task_id == task_id
        assert known[0].last_used_at >= known[0].created_at

        runtime.abandon_pending_task(
            command_id="known-worktree-abandon-active",
            task_id=task_id,
        )

        released = runtime.list_known_worktrees()
        assert len(released) == 1
        assert released[0].resource_id == resource_id
        assert released[0].active_task_id is None
        assert released[0].last_used_at == known[0].last_used_at


def test_known_worktrees_are_ordered_by_most_recent_claim(tmp_path):
    first = tmp_path / "repo-first"
    second = tmp_path / "repo-second"
    first.mkdir()
    second.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        goal_id = _goal(runtime)

        first_task = runtime.provision_task(
            command_id="known-worktree-provision-first",
            goal_id=goal_id,
            title="first",
            worktree_locator=str(first),
            agent_id=agent_id,
        ).result["task_id"]
        runtime.abandon_pending_task(
            command_id="known-worktree-abandon-first",
            task_id=first_task,
        )

        second_task = runtime.provision_task(
            command_id="known-worktree-provision-second",
            goal_id=goal_id,
            title="second",
            worktree_locator=str(second),
            agent_id=agent_id,
        ).result["task_id"]
        runtime.abandon_pending_task(
            command_id="known-worktree-abandon-second",
            task_id=second_task,
        )

        known = runtime.list_known_worktrees()
        assert [item.locator for item in known] == [
            str(second.resolve()),
            str(first.resolve()),
        ]
        assert known[0].last_used_at >= known[1].last_used_at
