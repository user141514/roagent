from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

import roagent.runtime_core.runtime as runtime_module
from roagent.runtime_core.errors import (
    EvidenceError,
    InvalidTransitionError,
)
from roagent.runtime_core.models import ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.adapter import AdapterObservation
from roagent.supervisor.fake_adapter import FakeAgentAdapter
from roagent.supervisor.supervisor import Supervisor


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 6, 0, 0, tzinfo=UTC)

    def utc_now(self) -> str:
        return self.now.isoformat(timespec="microseconds")

    def advance(self, *, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def _running_task(runtime: RuntimeCore, *, suffix: str = "loss") -> tuple[str, str, str, str]:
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
    runtime.start_task(command_id=f"task-start-{suffix}", task_id=task_id)
    lease_id = runtime.acquire_liveliness_lease(
        command_id=f"lease-acquire-{suffix}",
        task_id=task_id,
        holder_id="agent-adapter",
        ttl_seconds=5,
    ).result["lease_id"]
    return task_id, resource_id, claim_id, lease_id


class ObservingAdapter:
    def __init__(self, *, lost: bool) -> None:
        self.lost = lost
        self.observe_calls = 0

    async def start_task(self, task):  # pragma: no cover - not used here
        raise AssertionError("start_task should not be called")

    async def cancel_task(self, task):  # pragma: no cover - not used here
        raise AssertionError("cancel_task should not be called")

    async def observe_task(self, task):
        self.observe_calls += 1
        return AdapterObservation(lost=self.lost)


def test_fake_adapter_can_disappear_and_drive_process_loss_reconciliation(
    tmp_path,
    monkeypatch,
):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, _, _, lease_id = _running_task(runtime, suffix="fake-loss")
        adapter = FakeAgentAdapter(feedback=[], result={"ok": True})
        adapter.disappear()
        clock.advance(seconds=6)

        changed = asyncio.run(
            Supervisor(runtime=runtime, adapter=adapter).reconcile_liveliness(
                task_id,
                lease_id,
            )
        )

        assert changed is True
        assert runtime.get_task(task_id).state is TaskState.FAILED


def test_expired_lease_plus_confirmed_adapter_loss_fails_task_and_releases_ownership(
    tmp_path,
    monkeypatch,
):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)
    db_path = tmp_path / "runtime.sqlite3"
    adapter = ObservingAdapter(lost=True)

    with RuntimeCore(db_path) as runtime:
        task_id, resource_id, claim_id, lease_id = _running_task(runtime)
        task = runtime.get_task(task_id)
        assert task.incarnation_id is not None

        clock.advance(seconds=6)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)
        changed = asyncio.run(supervisor.reconcile_liveliness(task_id, lease_id))

        assert changed is True
        assert adapter.observe_calls == 1
        failed = runtime.get_task(task_id)
        assert failed.state is TaskState.FAILED
        assert failed.result is None
        assert failed.evidence_observation_id is not None

        observation = runtime.get_observation(failed.evidence_observation_id)
        assert observation.classification is ObservationClass.OBSERVED
        assert observation.source == "agent-adapter"
        assert observation.kind == "adapter.lost"
        assert observation.subject_id == task_id
        assert observation.incarnation_id == task.incarnation_id
        assert observation.value["lost"] is True

        assert runtime.get_resource_claim(claim_id).released_at is not None
        assert runtime.list_active_resource_claims(resource_id) == []
        assert runtime.get_liveliness_lease(lease_id).released_at is not None

        events = [event.event_type for event in runtime.list_events(aggregate_id=task_id)]
        assert "task.failed" in events

    with RuntimeCore(db_path) as reopened:
        failed = reopened.get_task(task_id)
        assert failed.state is TaskState.FAILED
        assert failed.evidence_observation_id is not None
        assert reopened.get_resource_claim(claim_id).released_at is not None
        assert reopened.get_liveliness_lease(lease_id).released_at is not None


def test_expired_lease_without_confirmed_loss_does_not_change_task_or_release_resources(
    tmp_path,
    monkeypatch,
):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)
    adapter = ObservingAdapter(lost=False)

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id, claim_id, lease_id = _running_task(runtime)
        clock.advance(seconds=6)

        supervisor = Supervisor(runtime=runtime, adapter=adapter)
        changed = asyncio.run(supervisor.reconcile_liveliness(task_id, lease_id))

        assert changed is False
        assert adapter.observe_calls == 1
        assert runtime.get_task(task_id).state is TaskState.RUNNING
        assert runtime.get_resource_claim(claim_id).released_at is None
        assert len(runtime.list_active_resource_claims(resource_id)) == 1
        assert runtime.get_liveliness_lease(lease_id).released_at is None


def test_unexpired_lease_never_calls_adapter_observation(tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)
    adapter = ObservingAdapter(lost=True)

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, _, _, lease_id = _running_task(runtime)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        changed = asyncio.run(supervisor.reconcile_liveliness(task_id, lease_id))

        assert changed is False
        assert adapter.observe_calls == 0
        assert runtime.get_task(task_id).state is TaskState.RUNNING


def test_reported_loss_cannot_fail_task(tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, _, _, lease_id = _running_task(runtime)
        clock.advance(seconds=6)
        reported = runtime.report_observation(
            command_id="reported-loss",
            source="agent-text",
            kind="adapter.lost",
            subject_id=task_id,
            value={"lost": True},
        )

        with pytest.raises(EvidenceError):
            runtime.fail_task(
                command_id="task-fail",
                task_id=task_id,
                evidence_observation_id=reported.result["observation_id"],
            )

        assert runtime.get_task(task_id).state is TaskState.RUNNING
        assert runtime.get_liveliness_lease(lease_id).released_at is None


def test_fail_task_requires_running_state(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = runtime.create_agent(command_id="agent-create", name="worker").result["agent_id"]
        runtime.configure_agent(command_id="agent-configure", agent_id=agent_id)
        runtime.activate_agent(command_id="agent-activate", agent_id=agent_id)
        task_id = runtime.create_task(
            command_id="task-create",
            agent_id=agent_id,
            title="pending",
        ).result["task_id"]

        with pytest.raises(InvalidTransitionError):
            runtime.fail_task(
                command_id="task-fail",
                task_id=task_id,
                evidence_observation_id="obs_missing",
            )
