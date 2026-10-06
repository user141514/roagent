from __future__ import annotations

import asyncio

import pytest

from roagent.runtime_core.errors import (
    EvidenceError,
    ExternalEffectUnknownError,
    InvalidTransitionError,
)
from roagent.runtime_core.models import ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.adapter import AdapterCancellation
from roagent.supervisor.supervisor import Supervisor


def _running_task(runtime: RuntimeCore, *, suffix: str = "cancel") -> tuple[str, str, str]:
    agent = runtime.create_agent(command_id=f"agent-create-{suffix}", name="worker")
    agent_id = agent.result["agent_id"]
    runtime.configure_agent(command_id=f"agent-configure-{suffix}", agent_id=agent_id)
    runtime.activate_agent(command_id=f"agent-activate-{suffix}", agent_id=agent_id)

    task = runtime.create_task(
        command_id=f"task-create-{suffix}",
        agent_id=agent_id,
        title=f"task {suffix}",
    )
    task_id = task.result["task_id"]
    resource = runtime.create_resource(
        command_id=f"resource-create-{suffix}",
        kind="worktree",
        locator=f"E:/roagent/{suffix}",
    )
    resource_id = resource.result["resource_id"]
    claim = runtime.claim_resource(
        command_id=f"claim-{suffix}",
        resource_id=resource_id,
        owner_task_id=task_id,
    )
    claim_id = claim.result["claim_id"]
    runtime.start_task(command_id=f"task-start-{suffix}", task_id=task_id)
    return task_id, resource_id, claim_id


class CancelAdapter:
    def __init__(self, *, crash_after_effect: bool = False) -> None:
        self.cancel_calls = 0
        self.crash_after_effect = crash_after_effect

    async def start_task(self, task):  # pragma: no cover - not used by cancellation tests
        raise AssertionError("start_task should not be called")

    async def cancel_task(self, task):
        self.cancel_calls += 1
        if self.crash_after_effect:
            raise RuntimeError("crash after cancel external effect")
        return AdapterCancellation(result={"cancelled": True, "task_id": task.task_id})


def test_supervisor_cancellation_is_two_phase_and_restart_safe(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    adapter = CancelAdapter()

    with RuntimeCore(db_path) as runtime:
        task_id, resource_id, claim_id = _running_task(runtime)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        asyncio.run(supervisor.cancel_task(task_id))

        task = runtime.get_task(task_id)
        assert task.state is TaskState.CANCELLED
        assert task.result is None
        assert task.evidence_observation_id is not None
        evidence = runtime.get_observation(task.evidence_observation_id)
        assert evidence.classification is ObservationClass.OBSERVED
        assert evidence.source == "agent-adapter"
        assert evidence.kind == "adapter.cancelled"
        assert evidence.incarnation_id == task.incarnation_id
        assert evidence.value == {"cancelled": True, "task_id": task_id}
        assert runtime.get_resource_claim(claim_id).released_at is not None
        assert runtime.list_active_resource_claims(resource_id) == []

        event_types = [event.event_type for event in runtime.list_events(aggregate_id=task_id)]
        assert "task.cancellation.requested" in event_types
        assert "task.cancelled" in event_types
        assert adapter.cancel_calls == 1

        # Exact command replay after durable completion is idempotent and must
        # not call the external adapter again.
        asyncio.run(supervisor.cancel_task(task_id))
        assert adapter.cancel_calls == 1

    with RuntimeCore(db_path) as reopened:
        task = reopened.get_task(task_id)
        assert task.state is TaskState.CANCELLED
        assert task.evidence_observation_id is not None
        assert reopened.get_resource_claim(claim_id).released_at is not None


def test_cancel_request_does_not_release_claim_until_terminal_confirmation(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id, claim_id = _running_task(runtime)

        receipt = runtime.request_task_cancellation(
            command_id="cancel-request",
            task_id=task_id,
        )

        assert receipt.result["state"] == TaskState.CANCELLING.value
        assert runtime.get_task(task_id).state is TaskState.CANCELLING
        assert runtime.get_resource_claim(claim_id).released_at is None
        assert len(runtime.list_active_resource_claims(resource_id)) == 1


def test_reported_cancellation_cannot_commit_terminal_state(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, _, _ = _running_task(runtime)
        runtime.request_task_cancellation(command_id="cancel-request", task_id=task_id)

        reported = runtime.report_observation(
            command_id="reported-cancel",
            source="agent-text",
            kind="adapter.cancelled",
            subject_id=task_id,
            value={"cancelled": True},
        )

        with pytest.raises(EvidenceError):
            runtime.cancel_task(
                command_id="cancel-confirm",
                task_id=task_id,
                evidence_observation_id=reported.result["observation_id"],
            )

        assert runtime.get_task(task_id).state is TaskState.CANCELLING


def test_cancel_external_effect_is_not_blindly_replayed_after_crash(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    adapter = CancelAdapter(crash_after_effect=True)

    with RuntimeCore(db_path) as runtime:
        task_id, _, _ = _running_task(runtime)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        with pytest.raises(RuntimeError, match="crash after cancel external effect"):
            asyncio.run(supervisor.cancel_task(task_id))

        assert runtime.get_task(task_id).state is TaskState.CANCELLING
        assert adapter.cancel_calls == 1

    with RuntimeCore(db_path) as reopened:
        supervisor = Supervisor(runtime=reopened, adapter=adapter)
        with pytest.raises(ExternalEffectUnknownError):
            asyncio.run(supervisor.cancel_task(task_id))
        assert adapter.cancel_calls == 1
        assert reopened.get_task(task_id).state is TaskState.CANCELLING


def test_pending_task_cannot_enter_cancelling(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent = runtime.create_agent(command_id="agent-create", name="worker")
        agent_id = agent.result["agent_id"]
        runtime.configure_agent(command_id="agent-configure", agent_id=agent_id)
        runtime.activate_agent(command_id="agent-activate", agent_id=agent_id)
        task_id = runtime.create_task(
            command_id="task-create",
            agent_id=agent_id,
            title="pending",
        ).result["task_id"]

        with pytest.raises(InvalidTransitionError):
            runtime.request_task_cancellation(command_id="cancel-request", task_id=task_id)

        assert runtime.get_task(task_id).state is TaskState.PENDING
