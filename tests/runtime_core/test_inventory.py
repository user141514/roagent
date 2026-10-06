from __future__ import annotations

import sqlite3

from roagent.runtime_core.models import (
    ChannelDurability,
    ChannelHistory,
    ChannelPolicy,
    ChannelReliability,
)
from roagent.runtime_core.runtime import RuntimeCore


def _active_agent(runtime: RuntimeCore, *, suffix: str) -> str:
    agent_id = runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name=f"worker {suffix}",
    ).result["agent_id"]
    runtime.configure_agent(
        command_id=f"agent-configure-{suffix}",
        agent_id=agent_id,
    )
    runtime.activate_agent(
        command_id=f"agent-activate-{suffix}",
        agent_id=agent_id,
    )
    return agent_id


def _counts(db_path) -> tuple[int, int, int]:
    with sqlite3.connect(db_path) as connection:
        commands = connection.execute("SELECT COUNT(*) FROM commands").fetchone()[0]
        receipts = connection.execute("SELECT COUNT(*) FROM command_receipts").fetchone()[0]
        events = connection.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    return int(commands), int(receipts), int(events)


def test_inventory_projections_are_ordered_restart_safe_and_read_only(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        agent_a = _active_agent(runtime, suffix="a")
        agent_b = _active_agent(runtime, suffix="b")

        goal_id = runtime.create_goal(
            command_id="goal-create",
            title="Inventory Goal",
            acceptance_criteria="Objects are browsable without opaque-id memorization.",
        ).result["goal_id"]

        task_a = runtime.create_task(
            command_id="task-create-a",
            agent_id=agent_a,
            goal_id=goal_id,
            title="first task",
        ).result["task_id"]
        task_b = runtime.create_task(
            command_id="task-create-b",
            agent_id=agent_b,
            title="second task",
        ).result["task_id"]

        artifact_a = runtime.create_artifact(
            command_id="artifact-create-a",
            task_id=task_a,
            name="first.txt",
            kind="file",
            locator="E:/outputs/first.txt",
        ).result["artifact_id"]
        artifact_b = runtime.create_artifact(
            command_id="artifact-create-b",
            task_id=task_b,
            name="second.txt",
            kind="file",
            locator="E:/outputs/second.txt",
        ).result["artifact_id"]

        topic_a = runtime.create_topic(
            command_id="topic-create-a",
            name="inventory.first",
            payload_schema="inventory.first/v1",
            policy=ChannelPolicy(
                reliability=ChannelReliability.RELIABLE,
                durability=ChannelDurability.RETAINED,
                history=ChannelHistory.KEEP_ALL,
                depth=10,
            ),
        ).result["topic_id"]
        topic_b = runtime.create_topic(
            command_id="topic-create-b",
            name="inventory.second",
            payload_schema="inventory.second/v1",
            policy=ChannelPolicy(
                reliability=ChannelReliability.BEST_EFFORT,
                durability=ChannelDurability.VOLATILE,
                history=ChannelHistory.KEEP_LAST,
                depth=1,
            ),
        ).result["topic_id"]

        before = _counts(db_path)

        agents = runtime.list_agents()
        tasks = runtime.list_tasks()
        artifacts = runtime.list_artifacts()
        topics = runtime.list_topics()

        assert [item.agent_id for item in agents] == [agent_a, agent_b]
        assert [item.task_id for item in tasks] == [task_a, task_b]
        assert [item.artifact_id for item in artifacts] == [artifact_a, artifact_b]
        assert [item.topic_id for item in topics] == [topic_a, topic_b]

        assert [runtime.get_agent(item.agent_id) for item in agents] == agents
        assert [runtime.get_task(item.task_id) for item in tasks] == tasks
        assert [runtime.get_artifact(item.artifact_id) for item in artifacts] == artifacts
        assert [runtime.get_topic(item.topic_id) for item in topics] == topics

        after = _counts(db_path)
        assert after == before

    with RuntimeCore(db_path) as reopened:
        assert [item.agent_id for item in reopened.list_agents()] == [agent_a, agent_b]
        assert [item.task_id for item in reopened.list_tasks()] == [task_a, task_b]
        assert [item.artifact_id for item in reopened.list_artifacts()] == [
            artifact_a,
            artifact_b,
        ]
        assert [item.topic_id for item in reopened.list_topics()] == [topic_a, topic_b]
