from __future__ import annotations

import asyncio

import pytest

from roagent.runtime_core.errors import EvidenceError
from roagent.runtime_core.models import ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.adapter import AdapterStartRejected
from roagent.supervisor.supervisor import Supervisor


def _prepared_task(runtime: RuntimeCore, *, suffix: str) -> tuple[str, str]:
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
        locator=f"E:/missing/{suffix}",
    ).result["resource_id"]
    runtime.claim_resource(
        command_id=f"claim-{suffix}",
        resource_id=resource_id,
        owner_task_id=task_id,
    )
    return task_id, resource_id


class RejectBeforeDispatchAdapter:
    async def start_task(self, context):
        del context
        raise AdapterStartRejected("bound worktree failed local preflight")

    async def cancel_task(self, task):  # pragma: no cover - not used
        del task
        raise AssertionError("cancel_task should not be called")

    async def observe_task(self, task):  # pragma: no cover - not used
        del task
        raise AssertionError("observe_task should not be called")


def test_predispatch_rejection_fails_task_releases_ownership_and_survives_restart(
    tmp_path,
):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        task_id, resource_id = _prepared_task(runtime, suffix="preflight")
        supervisor = Supervisor(runtime=runtime, adapter=RejectBeforeDispatchAdapter())

        with pytest.raises(
            AdapterStartRejected,
            match="bound worktree failed local preflight",
        ):
            asyncio.run(supervisor.run_task(task_id))

        failed = runtime.get_task(task_id)
        assert failed.state is TaskState.FAILED
        assert failed.evidence_observation_id is not None

        evidence = runtime.get_observation(failed.evidence_observation_id)
        assert evidence.classification.value == "observed"
        assert evidence.source == "agent-adapter"
        assert evidence.kind == "adapter.start_rejected"
        assert evidence.subject_id == task_id
        assert evidence.incarnation_id == failed.incarnation_id
        assert evidence.value == {
            "rejected": True,
            "external_effect_started": False,
            "reason": "bound worktree failed local preflight",
        }

        assert runtime.list_active_resource_claims(resource_id) == []

        lease_events = [
            event
            for event in runtime.list_events()
            if event.event_type == "lease.released"
            and event.payload.get("task_id") == task_id
        ]
        assert len(lease_events) == 1
        released_lease = runtime.get_liveliness_lease(lease_events[0].aggregate_id)
        assert released_lease.released_at is not None

    with RuntimeCore(db_path) as reopened:
        failed = reopened.get_task(task_id)
        assert failed.state is TaskState.FAILED
        assert failed.evidence_observation_id is not None
        assert reopened.list_active_resource_claims(resource_id) == []


def test_wrong_incarnation_start_rejection_cannot_be_recorded(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id = _prepared_task(runtime, suffix="wrong-incarnation")
        runtime.start_task(command_id="start-wrong-incarnation", task_id=task_id)

        with pytest.raises(EvidenceError, match="does not match active execution"):
            runtime._record_adapter_start_rejection(
                command_id="wrong-incarnation-rejection",
                task_id=task_id,
                incarnation_id="inc_stale",
                reason="preflight rejected",
            )

        assert runtime.get_task(task_id).state is TaskState.RUNNING
        assert len(runtime.list_active_resource_claims(resource_id)) == 1


def test_malformed_observed_start_rejection_cannot_fail_running_task(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id = _prepared_task(runtime, suffix="malformed")
        started = runtime.start_task(command_id="start-malformed", task_id=task_id)
        incarnation_id = started.result["incarnation_id"]

        malformed = runtime._record_observation(
            command_id="malformed-start-rejected",
            classification=ObservationClass.OBSERVED,
            source="agent-adapter",
            kind="adapter.start_rejected",
            subject_id=task_id,
            value={
                "rejected": True,
                "external_effect_started": True,
                "reason": "claims preflight but external effect already started",
            },
            incarnation_id=incarnation_id,
            required_state=TaskState.RUNNING,
        )

        with pytest.raises(EvidenceError):
            runtime.fail_task(
                command_id="invalid-malformed-fail",
                task_id=task_id,
                evidence_observation_id=malformed.result["observation_id"],
            )

        assert runtime.get_task(task_id).state is TaskState.RUNNING
        assert len(runtime.list_active_resource_claims(resource_id)) == 1


def test_reported_start_rejection_cannot_fail_running_task(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id = _prepared_task(runtime, suffix="reported")
        started = runtime.start_task(command_id="start-reported", task_id=task_id)
        incarnation_id = started.result["incarnation_id"]

        reported = runtime.report_observation(
            command_id="reported-start-rejected",
            source="agent-text",
            kind="adapter.start_rejected",
            subject_id=task_id,
            value={
                "rejected": True,
                "external_effect_started": False,
                "reason": "agent claimed it never started",
            },
        )

        with pytest.raises(EvidenceError):
            runtime.fail_task(
                command_id="invalid-fail",
                task_id=task_id,
                evidence_observation_id=reported.result["observation_id"],
            )

        task = runtime.get_task(task_id)
        assert task.state is TaskState.RUNNING
        assert task.incarnation_id == incarnation_id
        claims = runtime.list_active_resource_claims(resource_id)
        assert len(claims) == 1
        assert claims[0].owner_task_id == task_id
