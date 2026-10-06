from __future__ import annotations

import sqlite3

from roagent.runtime_core.models import (
    ChannelDurability,
    ChannelHistory,
    ChannelPolicy,
    ChannelReliability,
    TopicWakeup,
)
from roagent.runtime_core.runtime import RuntimeCore
from roagent.runtime_core.wakeup import InProcessTopicWakeupHub


def policy(*, reliability: ChannelReliability) -> ChannelPolicy:
    return ChannelPolicy(
        reliability=reliability,
        durability=ChannelDurability.RETAINED,
        history=ChannelHistory.KEEP_ALL,
        depth=10,
    )


def setup_topic(
    runtime: RuntimeCore,
    *,
    suffix: str,
    reliability: ChannelReliability,
) -> tuple[str, str]:
    agent_id = runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name=f"agent-{suffix}",
    ).result["agent_id"]
    topic_id = runtime.create_topic(
        command_id=f"topic-create-{suffix}",
        name=f"topic.{suffix}",
        payload_schema=f"topic.{suffix}/v1",
        policy=policy(reliability=reliability),
    ).result["topic_id"]
    runtime.subscribe_topic(
        command_id=f"subscribe-{suffix}",
        topic_id=topic_id,
        subscriber_agent_id=agent_id,
    )
    return agent_id, topic_id


def test_reliable_wakeup_is_emitted_only_after_publish_commit(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    hub = InProcessTopicWakeupHub()
    observed: list[TopicWakeup] = []
    commit_visibility: list[tuple[int, int]] = []

    with RuntimeCore(db_path, topic_wakeup_sink=hub.notify) as runtime:
        agent_id, topic_id = setup_topic(
            runtime,
            suffix="reliable",
            reliability=ChannelReliability.RELIABLE,
        )

        def listener(wakeup: TopicWakeup) -> None:
            with sqlite3.connect(db_path) as connection:
                message_count = connection.execute(
                    "SELECT COUNT(*) FROM topic_messages WHERE message_id = ?",
                    (wakeup.message_id,),
                ).fetchone()[0]
                delivery_count = connection.execute(
                    "SELECT COUNT(*) FROM topic_deliveries WHERE delivery_id = ?",
                    (wakeup.delivery_id,),
                ).fetchone()[0]
            observed.append(wakeup)
            commit_visibility.append((message_count, delivery_count))

        hub.subscribe(agent_id, listener)
        published = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": 1},
        )

        assert len(observed) == 1
        wakeup = observed[0]
        assert wakeup.topic_id == topic_id
        assert wakeup.message_id == published.result["message_id"]
        assert wakeup.subscriber_agent_id == agent_id
        assert wakeup.delivery_id == published.result["delivery_ids"][0]
        assert commit_visibility == [(1, 1)]


def test_publish_command_replay_does_not_emit_duplicate_wakeup(tmp_path):
    hub = InProcessTopicWakeupHub()
    observed: list[TopicWakeup] = []

    with RuntimeCore(
        tmp_path / "runtime.sqlite3",
        topic_wakeup_sink=hub.notify,
    ) as runtime:
        agent_id, topic_id = setup_topic(
            runtime,
            suffix="replay",
            reliability=ChannelReliability.RELIABLE,
        )
        hub.subscribe(agent_id, observed.append)

        first = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": 1},
        )
        replay = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": 1},
        )

        assert replay.replayed
        assert replay.result == first.result
        assert len(observed) == 1


def test_best_effort_wakeup_has_no_durable_delivery(tmp_path):
    hub = InProcessTopicWakeupHub()
    observed: list[TopicWakeup] = []

    with RuntimeCore(
        tmp_path / "runtime.sqlite3",
        topic_wakeup_sink=hub.notify,
    ) as runtime:
        agent_id, topic_id = setup_topic(
            runtime,
            suffix="best-effort",
            reliability=ChannelReliability.BEST_EFFORT,
        )
        hub.subscribe(agent_id, observed.append)

        published = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": "best-effort"},
        )

        assert published.result["delivery_ids"] == []
        assert len(observed) == 1
        assert observed[0].delivery_id is None
        assert observed[0].message_id == published.result["message_id"]
        assert runtime.list_pending_topic_deliveries(agent_id) == []


def test_listener_failure_cannot_rollback_publish_or_starve_other_listeners(tmp_path):
    hub = InProcessTopicWakeupHub()
    observed: list[TopicWakeup] = []

    with RuntimeCore(
        tmp_path / "runtime.sqlite3",
        topic_wakeup_sink=hub.notify,
    ) as runtime:
        agent_id, topic_id = setup_topic(
            runtime,
            suffix="listener-failure",
            reliability=ChannelReliability.RELIABLE,
        )

        def broken(_: TopicWakeup) -> None:
            raise RuntimeError("listener failed")

        hub.subscribe(agent_id, broken)
        hub.subscribe(agent_id, observed.append)

        published = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": "committed"},
        )

        assert len(observed) == 1
        assert runtime.get_topic_message(published.result["message_id"]).payload == {
            "value": "committed"
        }
        assert len(runtime.list_pending_topic_deliveries(agent_id)) == 1


def test_restart_does_not_replay_historical_wakeups(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        agent_id, topic_id = setup_topic(
            runtime,
            suffix="restart",
            reliability=ChannelReliability.BEST_EFFORT,
        )
        runtime.publish_topic(
            command_id="publish-before-restart",
            topic_id=topic_id,
            payload={"sequence": 1},
        )

    hub = InProcessTopicWakeupHub()
    observed: list[TopicWakeup] = []
    hub.subscribe(agent_id, observed.append)

    with RuntimeCore(db_path, topic_wakeup_sink=hub.notify) as reopened:
        assert observed == []
        reopened.publish_topic(
            command_id="publish-after-restart",
            topic_id=topic_id,
            payload={"sequence": 2},
        )

    assert len(observed) == 1
