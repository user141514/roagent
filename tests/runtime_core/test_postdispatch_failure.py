from __future__ import annotations

import asyncio

import pytest

from roagent.runtime_core.models import ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.adapter import AdapterObservation
from roagent.supervisor.supervisor import Supervisor


def _prepared_task(runtime: RuntimeCore, worktree) -> tuple[str, str]:
    agent_id = runtime.create_agent(
        command_id="postdispatch-agent-create",
        name="worker",
    ).result["agent_id"]
    runtime.configure_agent(
        command_id="postdispatch-agent-configure",
        agent_id=agent_id,
    )
    runtime.activate_agent(
        command_id="postdispatch-agent-activate",
        agent_id=agent_id,
    )
    task_id = runtime.create_task(
        command_id="postdispatch-task-create",
        agent_id=agent_id,
        title="post-dispatch failure",
    ).result["task_id"]
    resource_id = runtime.create_resource(
        command_id="postdispatch-resource-create",
        kind="worktree",
        locator=str(worktree),
    ).result["resource_id"]
    runtime.claim_resource(
        command_id="postdispatch-resource-claim",
        resource_id=resource_id,
        owner_task_id=task_id,
    )
    return task_id, resource_id


class FailingAfterDispatchAdapter:
    def __init__(
        self,
        *,
        lost: bool,
        observation_error: Exception | None = None,
        before_observation_return=None,
    ) -> None:
        self.lost = lost
        self.observation_error = observation_error
        self.before_observation_return = before_observation_return
        self.observe_calls = 0

    async def start_task(self, context):
        del context
        raise RuntimeError("provider execution failed after dispatch")

    async def cancel_task(self, task):  # pragma: no cover - not used
        raise AssertionError("cancel_task should not be called")

    async def observe_task(self, task):
        del task
        self.observe_calls += 1
        if self.observation_error is not None:
            raise self.observation_error
        if self.before_observation_return is not None:
            self.before_observation_return()
        return AdapterObservation(lost=self.lost, alive=False)


def test_postdispatch_exception_with_confirmed_loss_fails_task_immediately(tmp_path):
    worktree = tmp_path / "known-lost"
    worktree.mkdir()
    adapter = FailingAfterDispatchAdapter(lost=True)

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id = _prepared_task(runtime, worktree)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        with pytest.raises(RuntimeError, match="provider execution failed"):
            asyncio.run(supervisor.run_task(task_id))

        assert adapter.observe_calls == 1
        failed = runtime.get_task(task_id)
        assert failed.state is TaskState.FAILED
        assert failed.evidence_observation_id is not None

        observation = runtime.get_observation(failed.evidence_observation_id)
        assert observation.classification is ObservationClass.OBSERVED
        assert observation.source == "agent-adapter"
        assert observation.kind == "adapter.lost"
        assert observation.value["lost"] is True
        assert observation.incarnation_id == failed.incarnation_id

        assert runtime.list_active_resource_claims(resource_id) == []
        assert "task.failed" in [
            event.event_type
            for event in runtime.list_events(aggregate_id=task_id)
        ]


def test_postdispatch_exception_without_confirmed_loss_stays_running(tmp_path):
    worktree = tmp_path / "not-lost"
    worktree.mkdir()
    adapter = FailingAfterDispatchAdapter(lost=False)

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id = _prepared_task(runtime, worktree)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        with pytest.raises(RuntimeError, match="provider execution failed"):
            asyncio.run(supervisor.run_task(task_id))

        assert adapter.observe_calls == 1
        assert runtime.get_task(task_id).state is TaskState.RUNNING
        assert len(runtime.list_active_resource_claims(resource_id)) == 1
        assert "task.failed" not in [
            event.event_type
            for event in runtime.list_events(aggregate_id=task_id)
        ]


def test_postdispatch_observation_failure_preserves_original_error_and_running_state(
    tmp_path,
):
    worktree = tmp_path / "observation-unavailable"
    worktree.mkdir()
    adapter = FailingAfterDispatchAdapter(
        lost=False,
        observation_error=RuntimeError("observation unavailable"),
    )

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id = _prepared_task(runtime, worktree)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        with pytest.raises(
            RuntimeError,
            match="provider execution failed after dispatch",
        ):
            asyncio.run(supervisor.run_task(task_id))

        assert adapter.observe_calls == 1
        assert runtime.get_task(task_id).state is TaskState.RUNNING
        assert len(runtime.list_active_resource_claims(resource_id)) == 1


def test_concurrent_cancellation_wins_over_postdispatch_loss_observation(tmp_path):
    worktree = tmp_path / "cancel-race"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id = _prepared_task(runtime, worktree)

        def request_cancel() -> None:
            runtime.request_task_cancellation(
                command_id="postdispatch-concurrent-cancel",
                task_id=task_id,
            )

        adapter = FailingAfterDispatchAdapter(
            lost=True,
            before_observation_return=request_cancel,
        )
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        with pytest.raises(RuntimeError, match="provider execution failed"):
            asyncio.run(supervisor.run_task(task_id))

        assert adapter.observe_calls == 1
        cancelling = runtime.get_task(task_id)
        assert cancelling.state is TaskState.CANCELLING
        assert len(runtime.list_active_resource_claims(resource_id)) == 1
        assert "task.failed" not in [
            event.event_type
            for event in runtime.list_events(aggregate_id=task_id)
        ]
