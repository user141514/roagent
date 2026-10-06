from __future__ import annotations

import asyncio
import sqlite3

import pytest

from roagent.runtime_core.errors import GoalNotFoundError
from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.fake_adapter import FakeAgentAdapter
from roagent.supervisor.supervisor import Supervisor


def _create_v1_database(db_path) -> str:
    task_id = "task_existing_v1"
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

            CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL REFERENCES agents(agent_id),
                title TEXT NOT NULL,
                state TEXT NOT NULL,
                incarnation_id TEXT,
                result_json TEXT,
                evidence_observation_id TEXT REFERENCES observations(observation_id),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            PRAGMA user_version = 1;
            """
        )
        connection.execute(
            "INSERT INTO agents(agent_id, name, state, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                "agent_existing_v1",
                "legacy worker",
                "active",
                "2026-10-06T00:00:00+00:00",
                "2026-10-06T00:00:00+00:00",
            ),
        )
        connection.execute(
            "INSERT INTO tasks("
            "task_id, agent_id, title, state, incarnation_id, result_json, "
            "evidence_observation_id, created_at, updated_at"
            ") VALUES (?, ?, ?, ?, NULL, NULL, NULL, ?, ?)",
            (
                task_id,
                "agent_existing_v1",
                "legacy task",
                "pending",
                "2026-10-06T00:00:00+00:00",
                "2026-10-06T00:00:00+00:00",
            ),
        )
    return task_id


def test_goal_creation_is_replay_safe_and_restart_persistent(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        first = runtime.create_goal(
            command_id="goal-create",
            title="  Ship reliable local agent runtime  ",
            acceptance_criteria="  User can recover a stranded task safely.  ",
        )
        replay = runtime.create_goal(
            command_id="goal-create",
            title="  Ship reliable local agent runtime  ",
            acceptance_criteria="  User can recover a stranded task safely.  ",
        )

        assert replay.replayed is True
        assert replay.result == first.result

        goal_id = first.result["goal_id"]
        goal = runtime.get_goal(goal_id)
        assert goal.goal_id == goal_id
        assert goal.title == "Ship reliable local agent runtime"
        assert goal.acceptance_criteria == "User can recover a stranded task safely."
        assert runtime.list_goals() == [goal]

        goal_events = runtime.list_events(aggregate_id=goal_id)
        assert [event.event_type for event in goal_events] == ["goal.created"]

    with RuntimeCore(db_path) as reopened:
        assert reopened.schema_version == 3
        goal = reopened.get_goal(goal_id)
        assert goal.title == "Ship reliable local agent runtime"
        assert goal.acceptance_criteria == "User can recover a stranded task safely."


@pytest.mark.parametrize(
    ("title", "acceptance_criteria", "message"),
    [
        ("", "done", "goal title must be non-empty"),
        ("   ", "done", "goal title must be non-empty"),
        ("ship it", "", "acceptance_criteria must be non-empty"),
        ("ship it", "   ", "acceptance_criteria must be non-empty"),
    ],
)
def test_goal_creation_rejects_empty_fields(
    tmp_path,
    title: str,
    acceptance_criteria: str,
    message: str,
):
    with (
        RuntimeCore(tmp_path / "runtime.sqlite3") as runtime,
        pytest.raises(ValueError, match=message),
    ):
        runtime.create_goal(
            command_id=f"goal-{title!r}-{acceptance_criteria!r}",
            title=title,
            acceptance_criteria=acceptance_criteria,
        )


def test_schema_v1_migrates_to_current_without_changing_existing_task(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    task_id = _create_v1_database(db_path)

    with RuntimeCore(db_path) as runtime:
        assert runtime.schema_version == 3

        task = runtime.get_task(task_id)
        assert task.task_id == task_id
        assert task.title == "legacy task"
        assert task.state is TaskState.PENDING
        assert task.goal_id is None

        goal = runtime.create_goal(
            command_id="goal-after-migration",
            title="Post-migration goal",
            acceptance_criteria="Goal persistence works.",
        )
        assert runtime.get_goal(goal.result["goal_id"]).title == "Post-migration goal"

    with sqlite3.connect(db_path) as connection:
        user_version = connection.execute("PRAGMA user_version").fetchone()[0]
        task_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(tasks)").fetchall()
        }
        legacy_goal_id = connection.execute(
            "SELECT goal_id FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()[0]

    assert user_version == 3
    assert "goal_id" in task_columns
    assert legacy_goal_id is None


def _active_agent(runtime: RuntimeCore, *, suffix: str) -> str:
    agent_id = runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name="worker",
    ).result["agent_id"]
    runtime.configure_agent(command_id=f"agent-configure-{suffix}", agent_id=agent_id)
    runtime.activate_agent(command_id=f"agent-activate-{suffix}", agent_id=agent_id)
    return agent_id


def test_task_can_bind_goal_and_goal_task_projection_survives_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        agent_id = _active_agent(runtime, suffix="bound")
        goal_id = runtime.create_goal(
            command_id="goal-bound",
            title="Deliver recovery UI",
            acceptance_criteria="Operator can reconcile stranded tasks.",
        ).result["goal_id"]

        task_id = runtime.create_task(
            command_id="task-bound",
            agent_id=agent_id,
            goal_id=goal_id,
            title="Implement recovery panel",
        ).result["task_id"]

        task = runtime.get_task(task_id)
        assert task.goal_id == goal_id
        assert [item.task_id for item in runtime.list_goal_tasks(goal_id)] == [task_id]

    with RuntimeCore(db_path) as reopened:
        task = reopened.get_task(task_id)
        assert task.goal_id == goal_id
        projected = reopened.list_goal_tasks(goal_id)
        assert [item.task_id for item in projected] == [task_id]
        assert projected[0].goal_id == goal_id


def test_task_creation_rejects_missing_goal_transactionally(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime, suffix="missing")
        event_count = len(runtime.list_events())

        with pytest.raises(GoalNotFoundError):
            runtime.create_task(
                command_id="task-missing-goal",
                agent_id=agent_id,
                goal_id="goal_missing",
                title="must not exist",
            )

        assert len(runtime.list_events()) == event_count


def test_unbound_task_behavior_remains_supported(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime, suffix="unbound")
        task_id = runtime.create_task(
            command_id="task-unbound",
            agent_id=agent_id,
            title="legacy-style task",
        ).result["task_id"]

        assert runtime.get_task(task_id).goal_id is None


def test_goal_bound_task_command_replay_does_not_duplicate_projection(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime, suffix="replay-binding")
        goal_id = runtime.create_goal(
            command_id="goal-replay-binding",
            title="One task",
            acceptance_criteria="Replay does not duplicate Goal membership.",
        ).result["goal_id"]

        kwargs = {
            "command_id": "task-replay-binding",
            "agent_id": agent_id,
            "goal_id": goal_id,
            "title": "exactly once",
        }
        first = runtime.create_task(**kwargs)
        replay = runtime.create_task(**kwargs)

        assert replay.replayed is True
        assert replay.result == first.result
        assert [task.task_id for task in runtime.list_goal_tasks(goal_id)] == [
            first.result["task_id"]
        ]


def test_task_terminal_transition_does_not_mutate_goal(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _active_agent(runtime, suffix="terminal")
        goal_id = runtime.create_goal(
            command_id="goal-terminal",
            title="Preserve intent",
            acceptance_criteria="Task execution must not mutate Goal.",
        ).result["goal_id"]
        goal_before = runtime.get_goal(goal_id)

        task_id = runtime.create_task(
            command_id="task-terminal",
            agent_id=agent_id,
            goal_id=goal_id,
            title="complete normally",
        ).result["task_id"]
        resource_id = runtime.create_resource(
            command_id="resource-terminal",
            kind="worktree",
            locator=str(tmp_path / "worktree"),
        ).result["resource_id"]
        runtime.claim_resource(
            command_id="claim-terminal",
            resource_id=resource_id,
            owner_task_id=task_id,
        )

        adapter = FakeAgentAdapter(feedback=[], result={"text": "done"})
        asyncio.run(Supervisor(runtime=runtime, adapter=adapter).run_task(task_id))

        assert runtime.get_task(task_id).state is TaskState.SUCCEEDED
        assert runtime.get_goal(goal_id) == goal_before
        assert runtime.list_goal_tasks(goal_id)[0].state is TaskState.SUCCEEDED


def test_schema_v1_migration_failure_rolls_back_version_and_goal_table(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    with sqlite3.connect(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE tasks (
                task_id TEXT PRIMARY KEY,
                goal_id TEXT
            );
            PRAGMA user_version = 1;
            """
        )

    with pytest.raises(sqlite3.OperationalError):
        RuntimeCore(db_path)

    with sqlite3.connect(db_path) as connection:
        user_version = connection.execute("PRAGMA user_version").fetchone()[0]
        goals_table = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'goals'"
        ).fetchone()

    assert user_version == 1
    assert goals_table is None
