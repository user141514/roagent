from __future__ import annotations

import asyncio

import pytest

from roagent.runtime_core.errors import ExternalEffectUnknownError
from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.supervisor import Supervisor


def _running_prerequisites(runtime: RuntimeCore, *, suffix: str) -> tuple[str, str]:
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
    runtime.claim_resource(
        command_id=f"claim-{suffix}",
        resource_id=resource_id,
        owner_task_id=task_id,
    )
    return task_id, resource_id


class TimeoutStartAdapter:
    def __init__(self) -> None:
        self.start_calls = 0

    async def start_task(self, task):
        self.start_calls += 1
        raise TimeoutError("transport timed out after start dispatch")

    async def cancel_task(self, task):  # pragma: no cover - not used
        raise AssertionError("cancel_task should not be called")

    async def observe_task(self, task):  # pragma: no cover - not used
        raise AssertionError("observe_task should not be called")


class TimeoutCancelAdapter:
    def __init__(self) -> None:
        self.cancel_calls = 0

    async def start_task(self, task):  # pragma: no cover - not used
        raise AssertionError("start_task should not be called")

    async def cancel_task(self, task):
        self.cancel_calls += 1
        raise TimeoutError("transport timed out after cancel dispatch")

    async def observe_task(self, task):  # pragma: no cover - not used
        raise AssertionError("observe_task should not be called")


def test_start_timeout_is_unknown_and_never_blindly_replayed_after_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    adapter = TimeoutStartAdapter()

    with RuntimeCore(db_path) as runtime:
        task_id, _ = _running_prerequisites(runtime, suffix="start-timeout")
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        with pytest.raises(TimeoutError, match="after start dispatch"):
            asyncio.run(supervisor.run_task(task_id))

        running = runtime.get_task(task_id)
        assert running.state is TaskState.RUNNING
        assert running.incarnation_id is not None
        assert adapter.start_calls == 1

    with RuntimeCore(db_path) as reopened:
        supervisor = Supervisor(runtime=reopened, adapter=adapter)

        with pytest.raises(ExternalEffectUnknownError):
            asyncio.run(supervisor.run_task(task_id))

        assert adapter.start_calls == 1
        assert reopened.get_task(task_id).state is TaskState.RUNNING


def test_cancel_timeout_is_unknown_and_never_blindly_replayed_after_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    adapter = TimeoutCancelAdapter()

    with RuntimeCore(db_path) as runtime:
        task_id, _ = _running_prerequisites(runtime, suffix="cancel-timeout")
        runtime.start_task(command_id="task-start-cancel-timeout", task_id=task_id)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        with pytest.raises(TimeoutError, match="after cancel dispatch"):
            asyncio.run(supervisor.cancel_task(task_id))

        cancelling = runtime.get_task(task_id)
        assert cancelling.state is TaskState.CANCELLING
        assert cancelling.incarnation_id is not None
        assert adapter.cancel_calls == 1

    with RuntimeCore(db_path) as reopened:
        supervisor = Supervisor(runtime=reopened, adapter=adapter)

        with pytest.raises(ExternalEffectUnknownError):
            asyncio.run(supervisor.cancel_task(task_id))

        assert adapter.cancel_calls == 1
        assert reopened.get_task(task_id).state is TaskState.CANCELLING


def test_unknown_start_retains_resource_claim_for_reconciliation(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id = _running_prerequisites(runtime, suffix="claim-retained")
        adapter = TimeoutStartAdapter()

        with pytest.raises(TimeoutError):
            asyncio.run(Supervisor(runtime=runtime, adapter=adapter).run_task(task_id))

        claims = runtime.list_active_resource_claims(resource_id)
        assert len(claims) == 1
        assert claims[0].owner_task_id == task_id
        assert runtime.get_task(task_id).state is TaskState.RUNNING
