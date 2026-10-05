from __future__ import annotations

import asyncio
import sqlite3

import pytest

from roagent.runtime_core.errors import InvalidTransitionError
from roagent.runtime_core.models import AgentState, ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.fake_adapter import FakeAgentAdapter
from roagent.supervisor.supervisor import Supervisor

DURABLE_TABLES = (
    "agents",
    "tasks",
    "resources",
    "resource_claims",
    "commands",
    "command_receipts",
    "events",
    "observations",
    "task_feedback",
)


def _snapshot_database(db_path):
    with sqlite3.connect(db_path) as connection:
        return {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
            for table in DURABLE_TABLES
        }


def _create_active_agent(runtime: RuntimeCore) -> str:
    created = runtime.create_agent(command_id="cmd-agent-create", name="worker")
    agent_id = created.result["agent_id"]
    runtime.configure_agent(command_id="cmd-agent-configure", agent_id=agent_id)
    runtime.activate_agent(command_id="cmd-agent-activate", agent_id=agent_id)
    return agent_id


def test_first_vertical_slice_executes_and_recovers_after_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        agent_id = _create_active_agent(runtime)
        task = runtime.create_task(
            command_id="cmd-task-create",
            agent_id=agent_id,
            title="prove restart-safe runtime",
        )
        task_id = task.result["task_id"]
        resource = runtime.create_resource(
            command_id="cmd-resource-create",
            kind="worktree",
            locator="E:/roagent",
        )
        resource_id = resource.result["resource_id"]
        claim = runtime.claim_resource(
            command_id="cmd-resource-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        claim_id = claim.result["claim_id"]

        adapter = FakeAgentAdapter(
            feedback=[
                ("inspected runtime", {"step": 1}),
                ("verified persistence", {"step": 2}),
            ],
            result={"summary": "vertical slice complete"},
        )
        supervisor = Supervisor(runtime=runtime, adapter=adapter)

        asyncio.run(supervisor.run_task(task_id))

        finished = runtime.get_task(task_id)
        assert finished.state is TaskState.SUCCEEDED
        assert finished.result == {"summary": "vertical slice complete"}
        assert finished.evidence_observation_id is not None

        evidence = runtime.get_observation(finished.evidence_observation_id)
        assert evidence.classification is ObservationClass.OBSERVED
        assert evidence.subject_id == task_id
        assert evidence.kind == "adapter.result"

        feedback = runtime.list_task_feedback(task_id)
        assert [item.message for item in feedback] == [
            "inspected runtime",
            "verified persistence",
        ]

        durable_claim = runtime.get_resource_claim(claim_id)
        assert durable_claim.resource_id == resource_id
        assert durable_claim.owner_task_id == task_id
        assert durable_claim.released_at is not None

        event_types = [event.event_type for event in runtime.list_events()]
        assert "task.created" in event_types
        assert "task.started" in event_types
        assert "task.feedback.recorded" in event_types
        assert "observation.recorded" in event_types
        assert "resource.claim.released" in event_types
        assert "task.succeeded" in event_types

        before_rejected_restart = _snapshot_database(db_path)
        with pytest.raises(InvalidTransitionError):
            runtime.start_task(command_id="cmd-terminal-restart", task_id=task_id)
        assert _snapshot_database(db_path) == before_rejected_restart

        before_restart = _snapshot_database(db_path)

    with RuntimeCore(db_path) as reopened:
        assert reopened.get_agent(agent_id).state is AgentState.ACTIVE
        finished = reopened.get_task(task_id)
        assert finished.state is TaskState.SUCCEEDED
        assert finished.result == {"summary": "vertical slice complete"}
        assert finished.incarnation_id is not None
        assert reopened.get_resource_claim(claim_id).released_at is not None
        assert len(reopened.list_task_feedback(task_id)) == 2
        observation = reopened.get_observation(finished.evidence_observation_id)
        assert observation.kind == "adapter.result"
        assert observation.incarnation_id == finished.incarnation_id
        after_restart = _snapshot_database(db_path)

    assert after_restart == before_restart
