from __future__ import annotations

import asyncio
import sqlite3

import pytest

from roagent.runtime_core.errors import (
    ExternalEffectUnknownError,
    ResourceClaimRequiredError,
)
from roagent.runtime_core.models import AgentState, ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.supervisor import Supervisor


def _active_agent(runtime: RuntimeCore) -> str:
    created = runtime.create_agent(command_id="agent-create", name="worker")
    agent_id = created.result["agent_id"]
    runtime.configure_agent(command_id="agent-configure", agent_id=agent_id)
    runtime.activate_agent(command_id="agent-activate", agent_id=agent_id)
    return agent_id


def _claimed_task(runtime: RuntimeCore, *, suffix: str = "one") -> tuple[str, str]:
    agent_id = _active_agent(runtime)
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


class SideEffectThenCrashAdapter:
    def __init__(self) -> None:
        self.calls = 0

    async def start_task(self, task):
        self.calls += 1
        raise RuntimeError("crash after external effect")


def test_restart_never_replays_unknown_external_effect(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    adapter = SideEffectThenCrashAdapter()

    with RuntimeCore(db_path) as runtime:
        task_id, _ = _claimed_task(runtime)
        supervisor = Supervisor(runtime=runtime, adapter=adapter)
        with pytest.raises(RuntimeError, match="crash after external effect"):
            asyncio.run(supervisor.run_task(task_id))
        assert adapter.calls == 1
        running = runtime.get_task(task_id)
        assert running.state is TaskState.RUNNING
        assert running.incarnation_id is not None

    with RuntimeCore(db_path) as reopened:
        supervisor = Supervisor(runtime=reopened, adapter=adapter)
        with pytest.raises(ExternalEffectUnknownError):
            asyncio.run(supervisor.run_task(task_id))
        assert adapter.calls == 1
        assert reopened.get_task(task_id).state is TaskState.RUNNING


def test_task_without_active_worktree_claim_cannot_start(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_id = runtime.create_task(
            command_id="task-create",
            agent_id=agent_id,
            title="must own worktree",
        ).result["task_id"]
        before = runtime.list_events()

        with pytest.raises(ResourceClaimRequiredError):
            runtime.start_task(command_id="task-start", task_id=task_id)

        assert runtime.get_task(task_id).state is TaskState.PENDING
        assert runtime.list_events() == before


def test_public_observation_api_cannot_self_promote_to_observed(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, _ = _claimed_task(runtime)
        started = runtime.start_task(command_id="task-start", task_id=task_id)
        incarnation_id = started.result["incarnation_id"]

        reported = runtime.report_observation(
            command_id="agent-report",
            source="agent-text",
            kind="adapter.result",
            subject_id=task_id,
            value={"summary": "claimed done"},
        )
        observation = runtime.get_observation(reported.result["observation_id"])

        assert observation.classification is ObservationClass.REPORTED
        assert observation.incarnation_id == incarnation_id
        assert not hasattr(runtime, "record_observation")


def test_runtime_does_not_expose_raw_store_connection(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        assert not hasattr(runtime, "store")
        assert runtime.schema_version == 1


def _install_abort_trigger(db_path, *, table: str, trigger: str, when_sql: str) -> None:
    with sqlite3.connect(db_path) as connection:
        connection.execute(
            f"CREATE TRIGGER {trigger} BEFORE INSERT ON {table} "
            f"WHEN {when_sql} BEGIN SELECT RAISE(ABORT, 'forced failure'); END"
        )


def _row_count(db_path, table: str, where: str, args: tuple[object, ...]) -> int:
    with sqlite3.connect(db_path) as connection:
        row = connection.execute(
            f"SELECT COUNT(*) FROM {table} WHERE {where}",
            args,
        ).fetchone()
    return int(row[0])


def test_event_insert_failure_rolls_back_state_command_and_receipt(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    with RuntimeCore(db_path) as runtime:
        agent_id = runtime.create_agent(command_id="create", name="worker").result["agent_id"]
    _install_abort_trigger(
        db_path,
        table="events",
        trigger="abort_configured_event",
        when_sql="NEW.event_type = 'agent.configured'",
    )

    with RuntimeCore(db_path) as runtime:
        with pytest.raises(sqlite3.IntegrityError):
            runtime.configure_agent(command_id="configure", agent_id=agent_id)
        assert runtime.get_agent(agent_id).state is AgentState.CREATED

    assert _row_count(db_path, "commands", "command_id = ?", ("configure",)) == 0
    assert _row_count(db_path, "command_receipts", "command_id = ?", ("configure",)) == 0
    assert _row_count(db_path, "events", "command_id = ?", ("configure",)) == 0


def test_receipt_insert_failure_rolls_back_state_and_event(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    with RuntimeCore(db_path) as runtime:
        agent_id = runtime.create_agent(command_id="create", name="worker").result["agent_id"]
    _install_abort_trigger(
        db_path,
        table="command_receipts",
        trigger="abort_configure_receipt",
        when_sql="NEW.command_id = 'configure'",
    )

    with RuntimeCore(db_path) as runtime:
        with pytest.raises(sqlite3.IntegrityError):
            runtime.configure_agent(command_id="configure", agent_id=agent_id)
        assert runtime.get_agent(agent_id).state is AgentState.CREATED

    assert _row_count(db_path, "commands", "command_id = ?", ("configure",)) == 0
    assert _row_count(db_path, "command_receipts", "command_id = ?", ("configure",)) == 0
    assert _row_count(db_path, "events", "command_id = ?", ("configure",)) == 0
