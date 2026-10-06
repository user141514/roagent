from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

import roagent.runtime_core.runtime as runtime_module
from roagent.runtime_core.errors import (
    InvalidTransitionError,
    LeaseConflictError,
    LeaseExpiredError,
    LeaseOwnershipError,
)
from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 6, 0, 0, tzinfo=UTC)

    def utc_now(self) -> str:
        return self.now.isoformat(timespec="microseconds")

    def advance(self, *, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def _running_task(runtime: RuntimeCore, *, suffix: str = "lease") -> tuple[str, str]:
    agent = runtime.create_agent(command_id=f"agent-create-{suffix}", name="worker")
    agent_id = agent.result["agent_id"]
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
    runtime.claim_resource(
        command_id=f"claim-{suffix}",
        resource_id=resource_id,
        owner_task_id=task_id,
    )
    runtime.start_task(command_id=f"task-start-{suffix}", task_id=task_id)
    return task_id, resource_id


def test_liveliness_lease_acquire_renew_replay_and_restart(tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        task_id, _ = _running_task(runtime)
        incarnation_id = runtime.get_task(task_id).incarnation_id
        assert incarnation_id is not None

        acquired = runtime.acquire_liveliness_lease(
            command_id="lease-acquire",
            task_id=task_id,
            holder_id="agent-adapter",
            ttl_seconds=30,
        )
        lease_id = acquired.result["lease_id"]
        lease = runtime.get_liveliness_lease(lease_id)
        assert lease.task_id == task_id
        assert lease.holder_id == "agent-adapter"
        assert lease.incarnation_id == incarnation_id
        assert lease.acquired_at == clock.utc_now()
        assert lease.renewed_at == clock.utc_now()
        assert lease.released_at is None
        assert not runtime.is_liveliness_lease_expired(lease_id)

        replay = runtime.acquire_liveliness_lease(
            command_id="lease-acquire",
            task_id=task_id,
            holder_id="agent-adapter",
            ttl_seconds=30,
        )
        assert replay.replayed
        assert replay.result["lease_id"] == lease_id

        first_expiry = lease.expires_at
        clock.advance(seconds=10)
        renewed = runtime.renew_liveliness_lease(
            command_id="lease-renew",
            lease_id=lease_id,
            holder_id="agent-adapter",
            incarnation_id=incarnation_id,
            ttl_seconds=60,
        )
        assert renewed.result["lease_id"] == lease_id
        lease = runtime.get_liveliness_lease(lease_id)
        assert lease.renewed_at == clock.utc_now()
        assert lease.expires_at > first_expiry

    with RuntimeCore(db_path) as reopened:
        lease = reopened.get_liveliness_lease(lease_id)
        assert lease.task_id == task_id
        assert lease.holder_id == "agent-adapter"
        assert lease.incarnation_id == incarnation_id
        assert lease.released_at is None


def test_expired_lease_cannot_be_renewed_or_resurrected(tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, _ = _running_task(runtime)
        incarnation_id = runtime.get_task(task_id).incarnation_id
        assert incarnation_id is not None
        lease_id = runtime.acquire_liveliness_lease(
            command_id="lease-acquire",
            task_id=task_id,
            holder_id="agent-adapter",
            ttl_seconds=5,
        ).result["lease_id"]

        clock.advance(seconds=6)
        assert runtime.is_liveliness_lease_expired(lease_id)

        with pytest.raises(LeaseExpiredError):
            runtime.renew_liveliness_lease(
                command_id="lease-renew",
                lease_id=lease_id,
                holder_id="agent-adapter",
                incarnation_id=incarnation_id,
                ttl_seconds=5,
            )

        lease = runtime.get_liveliness_lease(lease_id)
        assert lease.renewed_at == lease.acquired_at


def test_wrong_holder_or_incarnation_cannot_renew_lease(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, _ = _running_task(runtime)
        incarnation_id = runtime.get_task(task_id).incarnation_id
        assert incarnation_id is not None
        lease_id = runtime.acquire_liveliness_lease(
            command_id="lease-acquire",
            task_id=task_id,
            holder_id="agent-adapter",
            ttl_seconds=30,
        ).result["lease_id"]

        with pytest.raises(LeaseOwnershipError):
            runtime.renew_liveliness_lease(
                command_id="lease-renew-wrong-holder",
                lease_id=lease_id,
                holder_id="other-adapter",
                incarnation_id=incarnation_id,
                ttl_seconds=30,
            )

        with pytest.raises(LeaseOwnershipError):
            runtime.renew_liveliness_lease(
                command_id="lease-renew-wrong-incarnation",
                lease_id=lease_id,
                holder_id="agent-adapter",
                incarnation_id="inc_wrong",
                ttl_seconds=30,
            )


def test_only_running_task_can_acquire_one_active_lease(tmp_path):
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
            runtime.acquire_liveliness_lease(
                command_id="lease-acquire-pending",
                task_id=task_id,
                holder_id="agent-adapter",
                ttl_seconds=30,
            )

        resource_id = runtime.create_resource(
            command_id="resource-create",
            kind="worktree",
            locator="E:/roagent/lease-conflict",
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(command_id="task-start", task_id=task_id)

        runtime.acquire_liveliness_lease(
            command_id="lease-acquire",
            task_id=task_id,
            holder_id="agent-adapter",
            ttl_seconds=30,
        )
        with pytest.raises(LeaseConflictError):
            runtime.acquire_liveliness_lease(
                command_id="lease-acquire-second",
                task_id=task_id,
                holder_id="agent-adapter-2",
                ttl_seconds=30,
            )


@pytest.mark.parametrize("terminal", ["succeeded", "cancelled"])
def test_terminal_task_releases_liveliness_lease(tmp_path, terminal):
    with RuntimeCore(tmp_path / f"{terminal}.sqlite3") as runtime:
        task_id, _ = _running_task(runtime, suffix=terminal)
        task = runtime.get_task(task_id)
        assert task.incarnation_id is not None
        lease_id = runtime.acquire_liveliness_lease(
            command_id=f"lease-acquire-{terminal}",
            task_id=task_id,
            holder_id="agent-adapter",
            ttl_seconds=30,
        ).result["lease_id"]

        if terminal == "succeeded":
            observed = runtime._record_adapter_result(
                command_id="result-observation",
                task_id=task_id,
                incarnation_id=task.incarnation_id,
                value={"ok": True},
            )
            runtime.succeed_task(
                command_id="task-succeed",
                task_id=task_id,
                evidence_observation_id=observed.result["observation_id"],
            )
            assert runtime.get_task(task_id).state is TaskState.SUCCEEDED
        else:
            runtime.request_task_cancellation(
                command_id="cancel-request",
                task_id=task_id,
            )
            observed = runtime._record_adapter_cancellation(
                command_id="cancel-observation",
                task_id=task_id,
                incarnation_id=task.incarnation_id,
                value={"cancelled": True},
            )
            runtime.cancel_task(
                command_id="cancel-confirm",
                task_id=task_id,
                evidence_observation_id=observed.result["observation_id"],
            )
            assert runtime.get_task(task_id).state is TaskState.CANCELLED

        assert runtime.get_liveliness_lease(lease_id).released_at is not None
