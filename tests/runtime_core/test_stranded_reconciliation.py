from __future__ import annotations

import pytest

from roagent.runtime_core.errors import EvidenceError, InvalidTransitionError
from roagent.runtime_core.models import ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore


def _running_task(runtime: RuntimeCore, *, suffix: str) -> tuple[str, str, str]:
    agent_id = runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name="worker",
    ).result["agent_id"]
    runtime.configure_agent(command_id=f"agent-configure-{suffix}", agent_id=agent_id)
    runtime.activate_agent(command_id=f"agent-activate-{suffix}", agent_id=agent_id)

    task_id = runtime.create_task(
        command_id=f"task-create-{suffix}",
        agent_id=agent_id,
        title=f"task {suffix}",
    ).result["task_id"]
    resource_id = runtime.create_resource(
        command_id=f"resource-create-{suffix}",
        kind="worktree",
        locator=f"E:/roagent/{suffix}",
    ).result["resource_id"]
    claim_id = runtime.claim_resource(
        command_id=f"claim-{suffix}",
        resource_id=resource_id,
        owner_task_id=task_id,
    ).result["claim_id"]
    runtime.start_task(command_id=f"start-{suffix}", task_id=task_id)
    lease_id = runtime.acquire_liveliness_lease(
        command_id=f"lease-{suffix}",
        task_id=task_id,
        holder_id="agent-adapter",
        ttl_seconds=30,
    ).result["lease_id"]
    return task_id, claim_id, lease_id


def test_reconcile_running_task_fails_with_operator_attestation_and_releases_resources(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, claim_id, lease_id = _running_task(runtime, suffix="running")
        task = runtime.get_task(task_id)

        receipt = runtime.reconcile_stranded_task(
            command_id="reconcile-running",
            task_id=task_id,
            incarnation_id=task.incarnation_id,
            external_effect_quiescent=True,
            reason="provider identity lost; worktree verified quiescent",
        )

        reconciled = runtime.get_task(task_id)
        assert receipt.result["state"] == TaskState.FAILED.value
        assert reconciled.state is TaskState.FAILED
        assert reconciled.result is None
        assert reconciled.evidence_observation_id is not None

        evidence = runtime.get_observation(reconciled.evidence_observation_id)
        assert evidence.classification is ObservationClass.REPORTED
        assert evidence.source == "operator"
        assert evidence.kind == "operator.external_effect_quiescent"
        assert evidence.subject_id == task_id
        assert evidence.incarnation_id == task.incarnation_id
        assert evidence.value == {
            "external_effect_quiescent": True,
            "reason": "provider identity lost; worktree verified quiescent",
        }

        assert runtime.get_resource_claim(claim_id).released_at is not None
        assert runtime.get_liveliness_lease(lease_id).released_at is not None


def test_reconcile_cancelling_task_becomes_cancelled(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, claim_id, lease_id = _running_task(runtime, suffix="cancelling")
        task = runtime.get_task(task_id)
        runtime.request_task_cancellation(
            command_id="cancel-request-cancelling",
            task_id=task_id,
        )

        runtime.reconcile_stranded_task(
            command_id="reconcile-cancelling",
            task_id=task_id,
            incarnation_id=task.incarnation_id,
            external_effect_quiescent=True,
            reason="cancel transport lost; external process independently confirmed stopped",
        )

        reconciled = runtime.get_task(task_id)
        assert reconciled.state is TaskState.CANCELLED
        assert runtime.get_resource_claim(claim_id).released_at is not None
        assert runtime.get_liveliness_lease(lease_id).released_at is not None


def test_reconcile_command_replay_is_idempotent_and_restart_safe(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        task_id, _, _ = _running_task(runtime, suffix="replay")
        incarnation_id = runtime.get_task(task_id).incarnation_id
        kwargs = {
            "command_id": "reconcile-replay",
            "task_id": task_id,
            "incarnation_id": incarnation_id,
            "external_effect_quiescent": True,
            "reason": "verified stopped",
        }

        first = runtime.reconcile_stranded_task(**kwargs)
        replay = runtime.reconcile_stranded_task(**kwargs)

        assert replay.replayed is True
        assert replay.result == first.result
        observation_id = first.result["evidence_observation_id"]
        observations = [
            event
            for event in runtime.list_events(aggregate_id=task_id)
            if event.event_type == "observation.recorded"
            and event.payload.get("observation_id") == observation_id
        ]
        assert len(observations) == 1

    with RuntimeCore(db_path) as reopened:
        task = reopened.get_task(task_id)
        assert task.state is TaskState.FAILED
        assert task.evidence_observation_id == observation_id


def test_reconcile_rejects_stale_incarnation_and_missing_quiescence(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, claim_id, lease_id = _running_task(runtime, suffix="guards")
        incarnation_id = runtime.get_task(task_id).incarnation_id

        with pytest.raises(EvidenceError, match="does not match active execution"):
            runtime.reconcile_stranded_task(
                command_id="reconcile-stale",
                task_id=task_id,
                incarnation_id="inc_stale",
                external_effect_quiescent=True,
                reason="stale browser",
            )

        with pytest.raises(ValueError, match="external_effect_quiescent must be true"):
            runtime.reconcile_stranded_task(
                command_id="reconcile-not-quiescent",
                task_id=task_id,
                incarnation_id=incarnation_id,
                external_effect_quiescent=False,
                reason="not yet safe",
            )

        assert runtime.get_task(task_id).state is TaskState.RUNNING
        assert runtime.get_resource_claim(claim_id).released_at is None
        assert runtime.get_liveliness_lease(lease_id).released_at is None


def test_reconcile_rejects_pending_and_terminal_tasks(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = runtime.create_agent(command_id="agent-create-pending", name="worker").result[
            "agent_id"
        ]
        runtime.configure_agent(command_id="agent-configure-pending", agent_id=agent_id)
        runtime.activate_agent(command_id="agent-activate-pending", agent_id=agent_id)
        pending_id = runtime.create_task(
            command_id="task-create-pending",
            agent_id=agent_id,
            title="pending",
        ).result["task_id"]

        with pytest.raises(InvalidTransitionError):
            runtime.reconcile_stranded_task(
                command_id="reconcile-pending",
                task_id=pending_id,
                incarnation_id="inc_missing",
                external_effect_quiescent=True,
                reason="invalid",
            )

        running_id, _, _ = _running_task(runtime, suffix="terminal")
        running = runtime.get_task(running_id)
        runtime.reconcile_stranded_task(
            command_id="reconcile-terminal-first",
            task_id=running_id,
            incarnation_id=running.incarnation_id,
            external_effect_quiescent=True,
            reason="verified stopped",
        )

        with pytest.raises(InvalidTransitionError):
            runtime.reconcile_stranded_task(
                command_id="reconcile-terminal-second",
                task_id=running_id,
                incarnation_id=running.incarnation_id,
                external_effect_quiescent=True,
                reason="already terminal",
            )
