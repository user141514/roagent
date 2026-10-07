from __future__ import annotations

import sqlite3

import pytest

from roagent.runtime_core.errors import RuntimeInvariantError, TaskNotFoundError
from roagent.runtime_core.models import ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore


def _active_agent(runtime: RuntimeCore) -> str:
    agent_id = runtime.create_agent(
        command_id="evidence-agent-create",
        name="worker",
    ).result["agent_id"]
    runtime.configure_agent(
        command_id="evidence-agent-configure",
        agent_id=agent_id,
    )
    runtime.activate_agent(
        command_id="evidence-agent-activate",
        agent_id=agent_id,
    )
    return agent_id


def test_task_evidence_returns_none_before_terminal_evidence_exists(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id = runtime.create_task(
            command_id="evidence-task-create",
            agent_id=_active_agent(runtime),
            title="pending task",
        ).result["task_id"]

        assert runtime.get_task_evidence(task_id) is None


def test_task_evidence_rejects_missing_task(tmp_path):
    with (
        RuntimeCore(tmp_path / "runtime.sqlite3") as runtime,
        pytest.raises(TaskNotFoundError),
    ):
        runtime.get_task_evidence("task_missing")


def test_task_evidence_returns_exact_accepted_terminal_observation(tmp_path):
    worktree = tmp_path / "bound"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime)
        task_id = runtime.create_task(
            command_id="evidence-terminal-task-create",
            agent_id=agent_id,
            title="terminal task",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="evidence-resource-create",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="evidence-resource-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(
            command_id="evidence-task-start",
            task_id=task_id,
        )
        running = runtime.get_task(task_id)
        assert running.state is TaskState.RUNNING
        assert running.incarnation_id is not None

        observed = runtime._record_adapter_result(
            command_id="evidence-result-observation",
            task_id=task_id,
            incarnation_id=running.incarnation_id,
            value={"summary": "done"},
        )
        runtime.succeed_task(
            command_id="evidence-task-succeed",
            task_id=task_id,
            evidence_observation_id=observed.result["observation_id"],
        )

        task = runtime.get_task(task_id)
        evidence = runtime.get_task_evidence(task_id)

        assert task.state is TaskState.SUCCEEDED
        assert task.evidence_observation_id is not None
        assert evidence is not None
        assert evidence.observation_id == task.evidence_observation_id
        assert evidence.classification is ObservationClass.OBSERVED
        assert evidence.source == "agent-adapter"
        assert evidence.kind == "adapter.result"
        assert evidence.subject_id == task_id
        assert evidence.incarnation_id == task.incarnation_id
        assert evidence.value == {"summary": "done"}


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("subject_id", "task_wrong"),
        ("incarnation_id", "inc_wrong"),
    ],
)
def test_task_evidence_rejects_corrupted_binding(tmp_path, column, value):
    db_path = tmp_path / "runtime.sqlite3"
    worktree = tmp_path / "corrupt-bound"
    worktree.mkdir()

    with RuntimeCore(db_path) as runtime:
        agent_id = _active_agent(runtime)
        task_id = runtime.create_task(
            command_id="evidence-corrupt-task-create",
            agent_id=agent_id,
            title="corrupt evidence task",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="evidence-corrupt-resource-create",
            kind="worktree",
            locator=str(worktree),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="evidence-corrupt-resource-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(
            command_id="evidence-corrupt-task-start",
            task_id=task_id,
        )
        running = runtime.get_task(task_id)
        assert running.incarnation_id is not None
        observed = runtime._record_adapter_result(
            command_id="evidence-corrupt-result-observation",
            task_id=task_id,
            incarnation_id=running.incarnation_id,
            value={"summary": "done"},
        )
        runtime.succeed_task(
            command_id="evidence-corrupt-task-succeed",
            task_id=task_id,
            evidence_observation_id=observed.result["observation_id"],
        )
        evidence_id = observed.result["observation_id"]

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            f"UPDATE observations SET {column} = ? WHERE observation_id = ?",
            (value, evidence_id),
        )

    with RuntimeCore(db_path) as reopened, pytest.raises(RuntimeInvariantError):
        reopened.get_task_evidence(task_id)
