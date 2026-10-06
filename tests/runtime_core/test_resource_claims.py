from __future__ import annotations

import pytest

from roagent.runtime_core.errors import InvalidTransitionError, ResourceConflictError
from roagent.runtime_core.runtime import RuntimeCore


def _active_agent(runtime: RuntimeCore) -> str:
    created = runtime.create_agent(command_id="cmd-agent-create", name="worker")
    agent_id = created.result["agent_id"]
    runtime.configure_agent(command_id="cmd-agent-configure", agent_id=agent_id)
    runtime.activate_agent(command_id="cmd-agent-activate", agent_id=agent_id)
    return agent_id


def test_exclusive_resource_claim_rejects_second_owner_without_side_effect(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_a = runtime.create_task(
            command_id="cmd-task-a",
            agent_id=agent_id,
            title="task a",
        ).result["task_id"]
        task_b = runtime.create_task(
            command_id="cmd-task-b",
            agent_id=agent_id,
            title="task b",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="cmd-resource",
            kind="worktree",
            locator="E:/roagent",
        ).result["resource_id"]

        runtime.claim_resource(
            command_id="cmd-claim-a",
            resource_id=resource_id,
            owner_task_id=task_a,
        )
        before = runtime.list_events()

        with pytest.raises(ResourceConflictError):
            runtime.claim_resource(
                command_id="cmd-claim-b",
                resource_id=resource_id,
                owner_task_id=task_b,
            )

        assert runtime.list_events() == before
        active = runtime.list_active_resource_claims(resource_id)
        assert len(active) == 1
        assert active[0].owner_task_id == task_a


def test_resource_claim_cannot_be_added_after_task_execution_starts(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_id = runtime.create_task(
            command_id="cmd-task",
            agent_id=agent_id,
            title="task",
        ).result["task_id"]
        primary = runtime.create_resource(
            command_id="cmd-primary-resource",
            kind="worktree",
            locator="E:/roagent/primary",
        ).result["resource_id"]
        late = runtime.create_resource(
            command_id="cmd-late-resource",
            kind="worktree",
            locator="E:/roagent/late",
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="cmd-primary-claim",
            resource_id=primary,
            owner_task_id=task_id,
        )
        runtime.start_task(command_id="cmd-start", task_id=task_id)
        before = runtime.list_events()

        with pytest.raises(InvalidTransitionError):
            runtime.claim_resource(
                command_id="cmd-late-claim",
                resource_id=late,
                owner_task_id=task_id,
            )

        assert runtime.list_events() == before
        assert runtime.list_active_resource_claims(late) == []


def test_task_cannot_hold_two_active_worktree_claims(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_id = runtime.create_task(
            command_id="cmd-task-single-worktree",
            agent_id=agent_id,
            title="single worktree",
        ).result["task_id"]
        primary = runtime.create_resource(
            command_id="cmd-primary-worktree",
            kind="worktree",
            locator="E:/roagent/primary",
        ).result["resource_id"]
        secondary = runtime.create_resource(
            command_id="cmd-secondary-worktree",
            kind="worktree",
            locator="E:/roagent/secondary",
        ).result["resource_id"]

        runtime.claim_resource(
            command_id="cmd-primary-worktree-claim",
            resource_id=primary,
            owner_task_id=task_id,
        )
        before = runtime.list_events()

        with pytest.raises(ResourceConflictError, match="already has active worktree"):
            runtime.claim_resource(
                command_id="cmd-secondary-worktree-claim",
                resource_id=secondary,
                owner_task_id=task_id,
            )

        assert runtime.list_events() == before
        assert runtime.list_active_resource_claims(primary)[0].owner_task_id == task_id
        assert runtime.list_active_resource_claims(secondary) == []


def test_runtime_projects_unique_task_worktree_binding(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_id = runtime.create_task(
            command_id="cmd-task-binding",
            agent_id=agent_id,
            title="binding",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="cmd-binding-worktree",
            kind="worktree",
            locator="E:/roagent/binding",
        ).result["resource_id"]
        claim = runtime.claim_resource(
            command_id="cmd-binding-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )

        binding = runtime.get_task_worktree_binding(task_id)

        assert binding.task_id == task_id
        assert binding.claim_id == claim.result["claim_id"]
        assert binding.resource_id == resource_id
        assert binding.kind == "worktree"
        assert binding.locator == "E:/roagent/binding"
        assert binding.generation == 1
