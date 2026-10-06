from __future__ import annotations

import asyncio
import sqlite3

import pytest

from roagent.runtime_core.errors import ObservationNotFoundError, TaskNotFoundError
from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.fake_adapter import FakeAgentAdapter
from roagent.supervisor.supervisor import Supervisor


def _active_task(runtime: RuntimeCore, *, suffix: str) -> str:
    agent_id = runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name="worker",
    ).result["agent_id"]
    runtime.configure_agent(command_id=f"agent-configure-{suffix}", agent_id=agent_id)
    runtime.activate_agent(command_id=f"agent-activate-{suffix}", agent_id=agent_id)
    return runtime.create_task(
        command_id=f"task-create-{suffix}",
        agent_id=agent_id,
        title=f"task {suffix}",
    ).result["task_id"]


def _create_v2_database(db_path) -> tuple[str, str]:
    goal_id = "goal_existing_v2"
    task_id = "task_existing_v2"
    with sqlite3.connect(db_path) as connection:
        connection.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE agents (
                agent_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                state TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE observations (
                observation_id TEXT PRIMARY KEY,
                classification TEXT NOT NULL,
                source TEXT NOT NULL,
                kind TEXT NOT NULL,
                subject_id TEXT NOT NULL,
                incarnation_id TEXT,
                value_json TEXT NOT NULL,
                observed_at TEXT NOT NULL
            );

            CREATE TABLE goals (
                goal_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                acceptance_criteria TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL REFERENCES agents(agent_id),
                goal_id TEXT REFERENCES goals(goal_id),
                title TEXT NOT NULL,
                state TEXT NOT NULL,
                incarnation_id TEXT,
                result_json TEXT,
                evidence_observation_id TEXT REFERENCES observations(observation_id),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            PRAGMA user_version = 2;
            """
        )
        now = "2026-10-06T00:00:00+00:00"
        connection.execute(
            "INSERT INTO agents(agent_id, name, state, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            ("agent_existing_v2", "legacy worker", "active", now, now),
        )
        connection.execute(
            "INSERT INTO goals(goal_id, title, acceptance_criteria, created_at) "
            "VALUES (?, ?, ?, ?)",
            (goal_id, "legacy goal", "goal survives migration", now),
        )
        connection.execute(
            "INSERT INTO tasks("
            "task_id, agent_id, goal_id, title, state, incarnation_id, result_json, "
            "evidence_observation_id, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)",
            (
                task_id,
                "agent_existing_v2",
                goal_id,
                "legacy task",
                "pending",
                now,
                now,
            ),
        )
    return goal_id, task_id


def test_artifact_creation_is_replay_safe_and_restart_persistent(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        assert runtime.schema_version == 3
        task_id = _active_task(runtime, suffix="artifact")

        first = runtime.create_artifact(
            command_id="artifact-create",
            task_id=task_id,
            name="  report.md  ",
            kind="  file  ",
            locator="  E:/worktree/report.md  ",
        )
        replay = runtime.create_artifact(
            command_id="artifact-create",
            task_id=task_id,
            name="report.md",
            kind="file",
            locator="E:/worktree/report.md",
        )

        assert replay.replayed is True
        assert replay.result == first.result

        artifact_id = first.result["artifact_id"]
        artifact = runtime.get_artifact(artifact_id)
        assert artifact.artifact_id == artifact_id
        assert artifact.task_id == task_id
        assert artifact.name == "report.md"
        assert artifact.kind == "file"
        assert artifact.locator == "E:/worktree/report.md"

        events = runtime.list_events(aggregate_id=artifact_id)
        assert [event.event_type for event in events] == ["artifact.created"]

    with RuntimeCore(db_path) as reopened:
        assert reopened.schema_version == 3
        artifact = reopened.get_artifact(artifact_id)
        assert artifact.task_id == task_id
        assert artifact.name == "report.md"


@pytest.mark.parametrize(
    ("name", "kind", "locator", "message"),
    [
        ("", "file", "E:/x", "artifact name must be non-empty"),
        ("   ", "file", "E:/x", "artifact name must be non-empty"),
        ("report", "", "E:/x", "artifact kind must be non-empty"),
        ("report", "   ", "E:/x", "artifact kind must be non-empty"),
        ("report", "file", "", "artifact locator must be non-empty"),
        ("report", "file", "   ", "artifact locator must be non-empty"),
    ],
)
def test_artifact_creation_rejects_empty_reference_fields(
    tmp_path,
    name: str,
    kind: str,
    locator: str,
    message: str,
):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id = _active_task(runtime, suffix=f"invalid-{len(message)}")
        with pytest.raises(ValueError, match=message):
            runtime.create_artifact(
                command_id=f"artifact-invalid-{name!r}-{kind!r}-{locator!r}",
                task_id=task_id,
                name=name,
                kind=kind,
                locator=locator,
            )


def test_schema_v2_migrates_to_v3_without_changing_goal_or_task(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    goal_id, task_id = _create_v2_database(db_path)

    with RuntimeCore(db_path) as runtime:
        assert runtime.schema_version == 3
        assert runtime.get_goal(goal_id).title == "legacy goal"
        task = runtime.get_task(task_id)
        assert task.title == "legacy task"
        assert task.goal_id == goal_id

        artifact_id = runtime.create_artifact(
            command_id="artifact-after-migration",
            task_id=task_id,
            name="legacy-output",
            kind="file",
            locator="E:/legacy/output.txt",
        ).result["artifact_id"]
        assert runtime.get_artifact(artifact_id).task_id == task_id

    with sqlite3.connect(db_path) as connection:
        user_version = connection.execute("PRAGMA user_version").fetchone()[0]
        artifact_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(artifacts)").fetchall()
        }
        legacy_task = connection.execute(
            "SELECT title, goal_id, state FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()

    assert user_version == 3
    assert {"artifact_id", "task_id", "name", "kind", "locator", "created_at"} <= artifact_columns
    assert legacy_task == ("legacy task", goal_id, "pending")


def test_schema_v2_artifact_migration_failure_does_not_advance_version(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    _create_v2_database(db_path)

    with sqlite3.connect(db_path) as connection:
        connection.execute(
            "CREATE TABLE artifacts (artifact_id TEXT PRIMARY KEY)"
        )

    with pytest.raises(sqlite3.OperationalError):
        RuntimeCore(db_path)

    with sqlite3.connect(db_path) as connection:
        user_version = connection.execute("PRAGMA user_version").fetchone()[0]
        indexes = {
            row[1]
            for row in connection.execute("PRAGMA index_list(artifacts)").fetchall()
        }

    assert user_version == 2
    assert "idx_artifacts_task" not in indexes


def test_artifact_creation_rejects_missing_task_without_side_effects(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        before = runtime.list_events()

        with pytest.raises(TaskNotFoundError):
            runtime.create_artifact(
                command_id="artifact-missing-task",
                task_id="task_missing",
                name="report",
                kind="file",
                locator="E:/missing/report.md",
            )

        assert runtime.list_events() == before


def test_task_artifact_projection_supports_many_and_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        task_id = _active_task(runtime, suffix="many")
        first_id = runtime.create_artifact(
            command_id="artifact-many-one",
            task_id=task_id,
            name="report.md",
            kind="file",
            locator="E:/worktree/report.md",
        ).result["artifact_id"]
        second_id = runtime.create_artifact(
            command_id="artifact-many-two",
            task_id=task_id,
            name="figures",
            kind="directory",
            locator="E:/worktree/figures",
        ).result["artifact_id"]

        artifacts = runtime.list_task_artifacts(task_id)
        assert [item.artifact_id for item in artifacts] == [first_id, second_id]
        assert [item.name for item in artifacts] == ["report.md", "figures"]

    with RuntimeCore(db_path) as reopened:
        artifacts = reopened.list_task_artifacts(task_id)
        assert [item.artifact_id for item in artifacts] == [first_id, second_id]

        with pytest.raises(TaskNotFoundError):
            reopened.list_task_artifacts("task_missing")


def test_artifact_registration_does_not_mutate_running_task_ownership(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = runtime.create_agent(
            command_id="artifact-owner-agent",
            name="worker",
        ).result["agent_id"]
        runtime.configure_agent(command_id="artifact-owner-configure", agent_id=agent_id)
        runtime.activate_agent(command_id="artifact-owner-activate", agent_id=agent_id)

        goal_id = runtime.create_goal(
            command_id="artifact-owner-goal",
            title="Preserve ownership",
            acceptance_criteria="Artifact registration changes no execution authority.",
        ).result["goal_id"]
        task_id = runtime.create_task(
            command_id="artifact-owner-task",
            agent_id=agent_id,
            goal_id=goal_id,
            title="running task",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="artifact-owner-resource",
            kind="worktree",
            locator=str(tmp_path / "worktree"),
        ).result["resource_id"]
        claim_id = runtime.claim_resource(
            command_id="artifact-owner-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        ).result["claim_id"]
        runtime.start_task(command_id="artifact-owner-start", task_id=task_id)
        lease_id = runtime.acquire_liveliness_lease(
            command_id="artifact-owner-lease",
            task_id=task_id,
            holder_id="agent-adapter",
            ttl_seconds=30,
        ).result["lease_id"]

        goal_before = runtime.get_goal(goal_id)
        agent_before = runtime.get_agent(agent_id)
        task_before = runtime.get_task(task_id)
        claim_before = runtime.get_resource_claim(claim_id)
        lease_before = runtime.get_liveliness_lease(lease_id)

        runtime.create_artifact(
            command_id="artifact-owner-create",
            task_id=task_id,
            name="partial.log",
            kind="file",
            locator="E:/worktree/partial.log",
        )

        task_after = runtime.get_task(task_id)
        assert runtime.get_goal(goal_id) == goal_before
        assert runtime.get_agent(agent_id) == agent_before
        assert task_after.state is TaskState.RUNNING
        assert task_after.incarnation_id == task_before.incarnation_id
        assert task_after.result == task_before.result
        assert runtime.get_resource_claim(claim_id) == claim_before
        assert runtime.get_liveliness_lease(lease_id) == lease_before


def test_artifact_registration_preserves_terminal_task_result(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id = _active_task(runtime, suffix="terminal")
        resource_id = runtime.create_resource(
            command_id="artifact-terminal-resource",
            kind="worktree",
            locator=str(tmp_path / "terminal-worktree"),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="artifact-terminal-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )

        adapter = FakeAgentAdapter(feedback=[], result={"summary": "done"})
        asyncio.run(Supervisor(runtime=runtime, adapter=adapter).run_task(task_id))
        before = runtime.get_task(task_id)
        assert before.state is TaskState.SUCCEEDED

        runtime.create_artifact(
            command_id="artifact-terminal-create",
            task_id=task_id,
            name="final.md",
            kind="file",
            locator="E:/terminal/final.md",
        )

        after = runtime.get_task(task_id)
        assert after.state is TaskState.SUCCEEDED
        assert after.result == before.result
        assert after.evidence_observation_id == before.evidence_observation_id


def test_artifact_id_cannot_be_used_as_terminal_evidence(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id = _active_task(runtime, suffix="evidence")
        resource_id = runtime.create_resource(
            command_id="artifact-evidence-resource",
            kind="worktree",
            locator=str(tmp_path / "evidence-worktree"),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="artifact-evidence-claim",
            resource_id=resource_id,
            owner_task_id=task_id,
        )
        runtime.start_task(command_id="artifact-evidence-start", task_id=task_id)

        artifact_id = runtime.create_artifact(
            command_id="artifact-evidence-create",
            task_id=task_id,
            name="claimed-result",
            kind="file",
            locator="E:/worktree/claimed-result.txt",
        ).result["artifact_id"]
        before = runtime.get_task(task_id)

        with pytest.raises(ObservationNotFoundError):
            runtime.succeed_task(
                command_id="artifact-invalid-success",
                task_id=task_id,
                evidence_observation_id=artifact_id,
            )

        after = runtime.get_task(task_id)
        assert after.state is TaskState.RUNNING
        assert after.evidence_observation_id == before.evidence_observation_id
