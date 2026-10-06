from __future__ import annotations

import sqlite3

import pytest

from roagent.runtime_core.errors import (
    AgentSelectionRequiredError,
    GoalNotFoundError,
    InvalidTransitionError,
    ResourceConflictError,
)
from roagent.runtime_core.models import AgentState, TaskState
from roagent.runtime_core.runtime import RuntimeCore


def _goal(runtime: RuntimeCore, *, suffix: str) -> str:
    return runtime.create_goal(
        command_id=f"goal-create-{suffix}",
        title=f"Goal {suffix}",
        acceptance_criteria=f"Goal {suffix} is satisfied.",
    ).result["goal_id"]


def _active_agent(runtime: RuntimeCore, *, suffix: str) -> str:
    agent_id = runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name=f"worker {suffix}",
    ).result["agent_id"]
    runtime.configure_agent(
        command_id=f"agent-configure-{suffix}",
        agent_id=agent_id,
    )
    runtime.activate_agent(
        command_id=f"agent-activate-{suffix}",
        agent_id=agent_id,
    )
    return agent_id


def _table_counts(db_path) -> dict[str, int]:
    with sqlite3.connect(db_path) as connection:
        return {
            table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in (
                "agents",
                "tasks",
                "resources",
                "resource_claims",
                "commands",
                "command_receipts",
                "events",
            )
        }


def test_first_use_provisioning_bootstraps_default_agent_atomically_and_replays(
    tmp_path,
):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        goal_id = _goal(runtime, suffix="first-use")

        first = runtime.provision_task(
            command_id="provision-first-use",
            goal_id=goal_id,
            title="  implement the bounded change  ",
            worktree_locator=str(worktree),
        )
        replay = runtime.provision_task(
            command_id="provision-first-use",
            goal_id=goal_id,
            title="implement the bounded change",
            worktree_locator=str(worktree),
        )

        assert replay.replayed is True
        assert replay.result == first.result
        assert first.result["goal_id"] == goal_id
        assert first.result["state"] == TaskState.PENDING.value
        assert first.result["default_agent_created"] is True

        agents = runtime.list_agents()
        assert len(agents) == 1
        assert agents[0].name == "Local Agent"
        assert agents[0].state is AgentState.ACTIVE
        assert agents[0].agent_id == first.result["agent_id"]

        tasks = runtime.list_tasks()
        assert len(tasks) == 1
        task = tasks[0]
        assert task.task_id == first.result["task_id"]
        assert task.title == "implement the bounded change"
        assert task.goal_id == goal_id
        assert task.agent_id == agents[0].agent_id
        assert task.state is TaskState.PENDING

        binding = runtime.get_task_worktree_binding(task.task_id)
        assert binding.resource_id == first.result["resource_id"]
        assert binding.claim_id == first.result["claim_id"]
        assert binding.locator == first.result["worktree_locator"]

        provisioning_events = [
            event
            for event in runtime.list_events()
            if event.command_id == "provision-first-use"
        ]
        assert [event.event_type for event in provisioning_events] == [
            "agent.created",
            "agent.configured",
            "agent.activated",
            "task.created",
            "resource.created",
            "resource.claim.acquired",
        ]

    counts_before_restart = _table_counts(db_path)

    with RuntimeCore(db_path) as reopened:
        task = reopened.get_task(first.result["task_id"])
        assert task.state is TaskState.PENDING
        assert reopened.get_agent(first.result["agent_id"]).state is AgentState.ACTIVE
        binding = reopened.get_task_worktree_binding(task.task_id)
        assert binding.claim_id == first.result["claim_id"]

    assert _table_counts(db_path) == counts_before_restart


def test_provisioning_uses_exactly_one_active_agent_without_creating_another(tmp_path):
    worktree = tmp_path / "one-active"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        goal_id = _goal(runtime, suffix="one-active")
        agent_id = _active_agent(runtime, suffix="one-active")
        before_agents = runtime.list_agents()

        receipt = runtime.provision_task(
            command_id="provision-one-active",
            goal_id=goal_id,
            title="use the only active worker",
            worktree_locator=str(worktree),
        )

        assert receipt.result["agent_id"] == agent_id
        assert receipt.result["default_agent_created"] is False
        assert runtime.list_agents() == before_agents


def test_provisioning_honors_explicit_active_agent_when_multiple_are_active(tmp_path):
    worktree = tmp_path / "explicit-agent"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        goal_id = _goal(runtime, suffix="explicit")
        first = _active_agent(runtime, suffix="explicit-a")
        second = _active_agent(runtime, suffix="explicit-b")

        receipt = runtime.provision_task(
            command_id="provision-explicit",
            goal_id=goal_id,
            title="use selected worker",
            worktree_locator=str(worktree),
            agent_id=second,
        )

        assert first != second
        assert receipt.result["agent_id"] == second
        assert receipt.result["default_agent_created"] is False


def test_provisioning_rejects_non_active_or_ambiguous_agent_state_without_side_effect(
    tmp_path,
):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "ambiguous"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        goal_id = _goal(runtime, suffix="ambiguous")
        created = runtime.create_agent(
            command_id="agent-created-only",
            name="created only",
        ).result["agent_id"]
        baseline = _table_counts(db_path)

        with pytest.raises(InvalidTransitionError, match="not active"):
            runtime.provision_task(
                command_id="provision-explicit-inactive",
                goal_id=goal_id,
                title="must not use inactive",
                worktree_locator=str(worktree),
                agent_id=created,
            )
        assert _table_counts(db_path) == baseline

        with pytest.raises(AgentSelectionRequiredError, match="no active"):
            runtime.provision_task(
                command_id="provision-no-active",
                goal_id=goal_id,
                title="must not silently activate",
                worktree_locator=str(worktree),
            )
        assert _table_counts(db_path) == baseline

        runtime.configure_agent(
            command_id="agent-created-only-configure",
            agent_id=created,
        )
        runtime.activate_agent(
            command_id="agent-created-only-activate",
            agent_id=created,
        )
        _active_agent(runtime, suffix="second-active")
        ambiguous_baseline = _table_counts(db_path)

        with pytest.raises(AgentSelectionRequiredError, match="multiple active"):
            runtime.provision_task(
                command_id="provision-multiple-active",
                goal_id=goal_id,
                title="must not pick arbitrarily",
                worktree_locator=str(worktree),
            )
        assert _table_counts(db_path) == ambiguous_baseline


def test_missing_goal_rejects_provisioning_without_bootstrapping_agent(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "missing-goal"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        before = _table_counts(db_path)

        with pytest.raises(GoalNotFoundError):
            runtime.provision_task(
                command_id="provision-missing-goal",
                goal_id="goal_missing",
                title="must rollback",
                worktree_locator=str(worktree),
            )

        assert runtime.list_agents() == []
        assert runtime.list_tasks() == []
        assert _table_counts(db_path) == before


def test_provisioning_reuses_canonical_unclaimed_worktree_resource(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "resource-reuse"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        goal_id = _goal(runtime, suffix="reuse")
        agent_id = _active_agent(runtime, suffix="reuse")
        existing_resource = runtime.create_resource(
            command_id="resource-existing",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        before = _table_counts(db_path)

        receipt = runtime.provision_task(
            command_id="provision-reuse",
            goal_id=goal_id,
            title="reuse canonical resource",
            worktree_locator=f"{worktree}/.",
        )

        assert receipt.result["agent_id"] == agent_id
        assert receipt.result["resource_id"] == existing_resource
        after = _table_counts(db_path)
        assert after["resources"] == before["resources"]
        assert after["tasks"] == before["tasks"] + 1
        assert after["resource_claims"] == before["resource_claims"] + 1


def test_active_worktree_conflict_rolls_back_entire_provisioning_command(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "conflicted"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        goal_id = _goal(runtime, suffix="conflict")
        agent_id = _active_agent(runtime, suffix="conflict")
        owner_task = runtime.create_task(
            command_id="conflict-owner-task",
            agent_id=agent_id,
            goal_id=goal_id,
            title="existing owner",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="conflict-resource",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="conflict-owner-claim",
            resource_id=resource_id,
            owner_task_id=owner_task,
        )
        before = _table_counts(db_path)
        before_events = runtime.list_events()

        with pytest.raises(ResourceConflictError):
            runtime.provision_task(
                command_id="provision-conflicted",
                goal_id=goal_id,
                title="must not leave partial task",
                worktree_locator=f"{worktree}/.",
            )

        assert _table_counts(db_path) == before
        assert runtime.list_events() == before_events


def test_legacy_active_relative_worktree_claim_blocks_provisioning(tmp_path, monkeypatch):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "legacy-worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        goal_id = _goal(runtime, suffix="legacy-relative")
        agent_id = _active_agent(runtime, suffix="legacy-relative")
        owner_task = runtime.create_task(
            command_id="legacy-owner-task",
            agent_id=agent_id,
            goal_id=goal_id,
            title="legacy owner",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="legacy-resource",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="legacy-claim",
            resource_id=resource_id,
            owner_task_id=owner_task,
        )

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE resources SET locator = ? WHERE resource_id = ?",
            ("legacy-worktree", resource_id),
        )

    other_cwd = tmp_path / "other-cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    with RuntimeCore(db_path) as reopened:
        before = _table_counts(db_path)

        with pytest.raises(ResourceConflictError, match="relative locator"):
            reopened.provision_task(
                command_id="provision-blocked-by-legacy-relative",
                goal_id=goal_id,
                title="must not guess physical identity",
                worktree_locator=str(worktree),
            )

        assert _table_counts(db_path) == before
