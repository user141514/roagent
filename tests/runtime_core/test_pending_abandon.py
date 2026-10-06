from __future__ import annotations

import sqlite3

import pytest

from roagent.runtime_core.errors import InvalidTransitionError, RuntimeInvariantError
from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore


def _pending_claimed_task(
    runtime: RuntimeCore,
    *,
    suffix: str,
    locator: str,
) -> tuple[str, str, str]:
    agent_id = runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name="worker",
    ).result["agent_id"]
    runtime.configure_agent(
        command_id=f"agent-configure-{suffix}",
        agent_id=agent_id,
    )
    runtime.activate_agent(
        command_id=f"agent-activate-{suffix}",
        agent_id=agent_id,
    )
    task_id = runtime.create_task(
        command_id=f"task-create-{suffix}",
        agent_id=agent_id,
        title=f"task {suffix}",
    ).result["task_id"]
    resource_id = runtime.create_resource(
        command_id=f"resource-create-{suffix}",
        kind="worktree",
        locator=locator,
    ).result["resource_id"]
    claim_id = runtime.claim_resource(
        command_id=f"claim-{suffix}",
        resource_id=resource_id,
        owner_task_id=task_id,
    ).result["claim_id"]
    return task_id, resource_id, claim_id


def test_pending_abandon_cancels_without_evidence_and_releases_claim(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        task_id, resource_id, claim_id = _pending_claimed_task(
            runtime,
            suffix="abandon",
            locator=str(worktree),
        )

        first = runtime.abandon_pending_task(
            command_id="abandon-pending",
            task_id=task_id,
        )
        replay = runtime.abandon_pending_task(
            command_id="abandon-pending",
            task_id=task_id,
        )

        assert replay.replayed is True
        assert replay.result == first.result
        assert first.result == {
            "task_id": task_id,
            "state": TaskState.CANCELLED.value,
        }

        task = runtime.get_task(task_id)
        assert task.state is TaskState.CANCELLED
        assert task.incarnation_id is None
        assert task.result is None
        assert task.evidence_observation_id is None

        claim = runtime.get_resource_claim(claim_id)
        assert claim.released_at is not None
        assert runtime.list_active_resource_claims(resource_id) == []

        terminal = [
            event
            for event in runtime.list_events(aggregate_id=task_id)
            if event.event_type == "task.cancelled"
        ]
        assert len(terminal) == 1
        assert terminal[0].payload == {
            "from": TaskState.PENDING.value,
            "to": TaskState.CANCELLED.value,
            "reason": "abandoned_before_execution",
        }

    with RuntimeCore(db_path) as reopened:
        task = reopened.get_task(task_id)
        assert task.state is TaskState.CANCELLED
        assert reopened.get_resource_claim(claim_id).released_at is not None


def test_running_task_cannot_use_pending_abandon(tmp_path):
    worktree = tmp_path / "running-worktree"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id, claim_id = _pending_claimed_task(
            runtime,
            suffix="running",
            locator=str(worktree),
        )
        runtime.start_task(command_id="start-running", task_id=task_id)
        before = runtime.list_events()

        with pytest.raises(InvalidTransitionError, match="cannot abandon"):
            runtime.abandon_pending_task(
                command_id="abandon-running",
                task_id=task_id,
            )

        task = runtime.get_task(task_id)
        assert task.state is TaskState.RUNNING
        assert runtime.get_resource_claim(claim_id).released_at is None
        assert len(runtime.list_active_resource_claims(resource_id)) == 1
        assert runtime.list_events() == before


def test_pending_abandon_rejects_invariant_breaking_active_lease(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "lease-worktree"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        task_id, resource_id, claim_id = _pending_claimed_task(
            runtime,
            suffix="lease-corruption",
            locator=str(worktree),
        )

    timestamp = "2026-10-06T00:00:00+00:00"
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "INSERT INTO liveliness_leases("
            "lease_id, task_id, holder_id, incarnation_id, acquired_at, renewed_at, "
            "expires_at, released_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
            (
                "lease_corrupt_pending",
                task_id,
                "corrupt-holder",
                "inc_corrupt_pending",
                timestamp,
                timestamp,
                "2099-10-06T00:00:00+00:00",
            ),
        )

    with RuntimeCore(db_path) as reopened:
        before = reopened.list_events()

        with pytest.raises(RuntimeInvariantError, match="active liveliness lease"):
            reopened.abandon_pending_task(
                command_id="abandon-corrupt-pending",
                task_id=task_id,
            )

        assert reopened.get_task(task_id).state is TaskState.PENDING
        assert reopened.get_resource_claim(claim_id).released_at is None
        assert len(reopened.list_active_resource_claims(resource_id)) == 1
        assert reopened.get_liveliness_lease("lease_corrupt_pending").released_at is None
        assert reopened.list_events() == before
