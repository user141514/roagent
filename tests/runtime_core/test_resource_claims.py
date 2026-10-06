from __future__ import annotations

import os
import sqlite3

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


def test_physical_worktree_alias_cannot_be_claimed_by_second_task(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "shared-worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        agent_id = _active_agent(runtime)
        task_a = runtime.create_task(
            command_id="alias-task-a",
            agent_id=agent_id,
            title="alias task a",
        ).result["task_id"]
        task_b = runtime.create_task(
            command_id="alias-task-b",
            agent_id=agent_id,
            title="alias task b",
        ).result["task_id"]

        resource_a = runtime.create_resource(
            command_id="alias-resource-a",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        resource_b = runtime.create_resource(
            command_id="alias-resource-b",
            kind="worktree",
            locator=f"{worktree}{'/.'}",
        ).result["resource_id"]

        assert resource_a != resource_b

        runtime.claim_resource(
            command_id="alias-claim-a",
            resource_id=resource_a,
            owner_task_id=task_a,
        )
        before = runtime.list_events()

        with pytest.raises(ResourceConflictError, match="physical worktree"):
            runtime.claim_resource(
                command_id="alias-claim-b",
                resource_id=resource_b,
                owner_task_id=task_b,
            )

        assert runtime.list_events() == before
        assert runtime.list_active_resource_claims(resource_a)[0].owner_task_id == task_a
        assert runtime.list_active_resource_claims(resource_b) == []

    with RuntimeCore(db_path) as reopened:
        before = reopened.list_events()
        with pytest.raises(ResourceConflictError, match="physical worktree"):
            reopened.claim_resource(
                command_id="alias-claim-b-after-restart",
                resource_id=resource_b,
                owner_task_id=task_b,
            )
        assert reopened.list_events() == before
        assert reopened.list_active_resource_claims(resource_b) == []


@pytest.mark.skipif(os.name != "nt", reason="Windows separator alias")
def test_windows_separator_alias_cannot_bypass_worktree_ownership(tmp_path):
    worktree = tmp_path / "separator-worktree"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_a = runtime.create_task(
            command_id="separator-task-a",
            agent_id=agent_id,
            title="separator task a",
        ).result["task_id"]
        task_b = runtime.create_task(
            command_id="separator-task-b",
            agent_id=agent_id,
            title="separator task b",
        ).result["task_id"]

        windows_locator = str(worktree)
        slash_locator = worktree.as_posix()
        assert windows_locator != slash_locator

        resource_a = runtime.create_resource(
            command_id="separator-resource-a",
            kind="worktree",
            locator=windows_locator,
        ).result["resource_id"]
        resource_b = runtime.create_resource(
            command_id="separator-resource-b",
            kind="worktree",
            locator=slash_locator,
        ).result["resource_id"]

        runtime.claim_resource(
            command_id="separator-claim-a",
            resource_id=resource_a,
            owner_task_id=task_a,
        )

        with pytest.raises(ResourceConflictError, match="physical worktree"):
            runtime.claim_resource(
                command_id="separator-claim-b",
                resource_id=resource_b,
                owner_task_id=task_b,
            )


def test_non_worktree_resources_keep_exact_resource_identity(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_a = runtime.create_task(
            command_id="non-worktree-task-a",
            agent_id=agent_id,
            title="non worktree a",
        ).result["task_id"]
        task_b = runtime.create_task(
            command_id="non-worktree-task-b",
            agent_id=agent_id,
            title="non worktree b",
        ).result["task_id"]

        shared_locator = str(tmp_path / "same-logical-locator")
        first = runtime.create_resource(
            command_id="non-worktree-resource-a",
            kind="dataset",
            locator=shared_locator,
        ).result["resource_id"]
        second = runtime.create_resource(
            command_id="non-worktree-resource-b",
            kind="dataset",
            locator=f"{shared_locator}/.",
        ).result["resource_id"]

        runtime.claim_resource(
            command_id="non-worktree-claim-a",
            resource_id=first,
            owner_task_id=task_a,
        )
        runtime.claim_resource(
            command_id="non-worktree-claim-b",
            resource_id=second,
            owner_task_id=task_b,
        )

        assert runtime.list_active_resource_claims(first)[0].owner_task_id == task_a
        assert runtime.list_active_resource_claims(second)[0].owner_task_id == task_b


def test_relative_worktree_locator_cannot_be_claimed(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_id = runtime.create_task(
            command_id="relative-task",
            agent_id=agent_id,
            title="relative task",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="relative-resource",
            kind="worktree",
            locator="relative/worktree",
        ).result["resource_id"]
        before = runtime.list_events()

        with pytest.raises(ResourceConflictError, match="must be absolute"):
            runtime.claim_resource(
                command_id="relative-claim",
                resource_id=resource_id,
                owner_task_id=task_id,
            )

        assert runtime.list_events() == before
        assert runtime.list_active_resource_claims(resource_id) == []


def test_legacy_relative_active_claim_blocks_new_worktree_after_cwd_change(
    tmp_path,
    monkeypatch,
):
    db_path = tmp_path / "runtime.sqlite3"
    original_worktree = tmp_path / "legacy-worktree"
    original_worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        agent_id = _active_agent(runtime)
        legacy_task = runtime.create_task(
            command_id="legacy-relative-task",
            agent_id=agent_id,
            title="legacy relative task",
        ).result["task_id"]
        legacy_resource = runtime.create_resource(
            command_id="legacy-relative-resource",
            kind="worktree",
            locator=str(original_worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="legacy-relative-claim",
            resource_id=legacy_resource,
            owner_task_id=legacy_task,
        )

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "UPDATE resources SET locator = ? WHERE resource_id = ?",
            ("legacy-worktree", legacy_resource),
        )

    other_cwd = tmp_path / "different-cwd"
    other_cwd.mkdir()
    monkeypatch.chdir(other_cwd)

    with RuntimeCore(db_path) as reopened:
        task_id = reopened.create_task(
            command_id="post-restart-task",
            agent_id=agent_id,
            title="post restart task",
        ).result["task_id"]
        resource_id = reopened.create_resource(
            command_id="post-restart-resource",
            kind="worktree",
            locator=str(original_worktree),
        ).result["resource_id"]
        before = reopened.list_events()

        with pytest.raises(ResourceConflictError, match="relative locator"):
            reopened.claim_resource(
                command_id="post-restart-claim",
                resource_id=resource_id,
                owner_task_id=task_id,
            )

        assert reopened.list_events() == before
        assert reopened.list_active_resource_claims(resource_id) == []
        legacy_claims = reopened.list_active_resource_claims(legacy_resource)
        assert len(legacy_claims) == 1
        assert legacy_claims[0].owner_task_id == legacy_task


def test_distinct_physical_worktrees_can_be_claimed_independently(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_a = runtime.create_task(
            command_id="distinct-task-a",
            agent_id=agent_id,
            title="distinct task a",
        ).result["task_id"]
        task_b = runtime.create_task(
            command_id="distinct-task-b",
            agent_id=agent_id,
            title="distinct task b",
        ).result["task_id"]

        first_path = tmp_path / "first-worktree"
        second_path = tmp_path / "second-worktree"
        first_path.mkdir()
        second_path.mkdir()

        first = runtime.create_resource(
            command_id="distinct-resource-a",
            kind="worktree",
            locator=str(first_path),
        ).result["resource_id"]
        second = runtime.create_resource(
            command_id="distinct-resource-b",
            kind="worktree",
            locator=str(second_path),
        ).result["resource_id"]

        runtime.claim_resource(
            command_id="distinct-claim-a",
            resource_id=first,
            owner_task_id=task_a,
        )
        runtime.claim_resource(
            command_id="distinct-claim-b",
            resource_id=second,
            owner_task_id=task_b,
        )

        assert runtime.list_active_resource_claims(first)[0].owner_task_id == task_a
        assert runtime.list_active_resource_claims(second)[0].owner_task_id == task_b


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
