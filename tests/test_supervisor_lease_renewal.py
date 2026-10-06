from __future__ import annotations

import asyncio

from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.adapter import (
    AdapterExecution,
    AdapterExecutionContext,
    AdapterObservation,
)
from roagent.supervisor.supervisor import Supervisor


def _prepared_task(runtime: RuntimeCore, worktree) -> str:
    agent_id = runtime.create_agent(command_id="agent-create", name="worker").result["agent_id"]
    runtime.configure_agent(command_id="agent-configure", agent_id=agent_id)
    runtime.activate_agent(command_id="agent-activate", agent_id=agent_id)

    task_id = runtime.create_task(
        command_id="task-create",
        agent_id=agent_id,
        title="slow task",
    ).result["task_id"]
    resource_id = runtime.create_resource(
        command_id="resource-create",
        kind="worktree",
        locator=str(worktree),
    ).result["resource_id"]
    runtime.claim_resource(
        command_id="claim-create",
        resource_id=resource_id,
        owner_task_id=task_id,
    )
    return task_id


class HeartbeatAdapter:
    def __init__(self, observations: list[AdapterObservation]) -> None:
        self.observations = list(observations)
        self.observe_calls = 0
        self._finish = asyncio.Event()

    async def start_task(self, context: AdapterExecutionContext) -> AdapterExecution:
        await self._finish.wait()
        return AdapterExecution(feedback=(), result={"text": "done"})

    async def observe_task(self, task):
        self.observe_calls += 1
        observation = self.observations.pop(0)
        if not self.observations:
            self._finish.set()
        return observation

    async def cancel_task(self, task):  # pragma: no cover - not used
        raise AssertionError("cancel_task should not be called")


def test_supervisor_renews_lease_only_when_adapter_proves_alive(tmp_path):
    worktree = tmp_path / "bound"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id = _prepared_task(runtime, worktree)
        adapter = HeartbeatAdapter(
            [
                AdapterObservation(lost=False, alive=True),
                AdapterObservation(lost=False, alive=True),
            ]
        )
        supervisor = Supervisor(
            runtime=runtime,
            adapter=adapter,
            lease_ttl_seconds=1.0,
            lease_renew_interval_seconds=0.01,
        )

        asyncio.run(supervisor.run_task(task_id))

        assert runtime.get_task(task_id).state is TaskState.SUCCEEDED
        assert adapter.observe_calls >= 1
        event_types = [event.event_type for event in runtime.list_events()]
        assert "lease.acquired" in event_types
        assert "lease.renewed" in event_types
        assert "lease.released" in event_types


def test_supervisor_does_not_renew_lease_on_unknown_observation(tmp_path):
    worktree = tmp_path / "bound"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id = _prepared_task(runtime, worktree)
        adapter = HeartbeatAdapter(
            [AdapterObservation(lost=False, alive=False)]
        )
        supervisor = Supervisor(
            runtime=runtime,
            adapter=adapter,
            lease_ttl_seconds=1.0,
            lease_renew_interval_seconds=0.01,
        )

        asyncio.run(supervisor.run_task(task_id))

        assert runtime.get_task(task_id).state is TaskState.SUCCEEDED
        event_types = [event.event_type for event in runtime.list_events()]
        assert "lease.acquired" in event_types
        assert "lease.renewed" not in event_types
        assert "lease.released" in event_types
