from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

import roagent.runtime_core.runtime as runtime_module
from roagent.runtime_core.errors import TopicDeliveryExpiredError
from roagent.runtime_core.models import (
    ChannelDurability,
    ChannelHistory,
    ChannelPolicy,
    ChannelReliability,
)
from roagent.runtime_core.runtime import RuntimeCore


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 10, 6, 0, 0, tzinfo=UTC)

    def utc_now(self) -> str:
        return self.now.isoformat(timespec="microseconds")

    def advance(self, *, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def make_policy(
    *,
    reliability: ChannelReliability,
    durability: ChannelDurability,
    history: ChannelHistory = ChannelHistory.KEEP_ALL,
    depth: int = 10,
    ttl_seconds: float | None = None,
    deadline_seconds: float | None = None,
) -> ChannelPolicy:
    return ChannelPolicy(
        reliability=reliability,
        durability=durability,
        history=history,
        depth=depth,
        ttl_seconds=ttl_seconds,
        deadline_seconds=deadline_seconds,
    )


def create_agent(runtime: RuntimeCore, suffix: str) -> str:
    return runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name=f"agent-{suffix}",
    ).result["agent_id"]


def create_topic(
    runtime: RuntimeCore,
    *,
    suffix: str,
    policy: ChannelPolicy,
) -> str:
    return runtime.create_topic(
        command_id=f"topic-create-{suffix}",
        name=f"topic.{suffix}",
        payload_schema=f"topic.{suffix}/v1",
        policy=policy,
    ).result["topic_id"]


def test_best_effort_retained_keeps_history_without_durable_delivery(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        subscriber = create_agent(runtime, "best-effort")
        topic_id = create_topic(
            runtime,
            suffix="best-effort",
            policy=make_policy(
                reliability=ChannelReliability.BEST_EFFORT,
                durability=ChannelDurability.RETAINED,
            ),
        )
        runtime.subscribe_topic(
            command_id="subscribe",
            topic_id=topic_id,
            subscriber_agent_id=subscriber,
        )

        published = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": "ephemeral-delivery"},
        )

        assert published.result["subscriber_count"] == 1
        assert published.result["delivery_ids"] == []
        assert runtime.list_pending_topic_deliveries(subscriber) == []

        retained = runtime.list_retained_topic_messages(topic_id)
        assert [message.message_id for message in retained] == [
            published.result["message_id"]
        ]
        assert retained[0].payload == {"value": "ephemeral-delivery"}


def test_reliable_volatile_has_durable_pending_delivery_but_no_retained_history(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        subscriber = create_agent(runtime, "volatile")
        topic_id = create_topic(
            runtime,
            suffix="volatile",
            policy=make_policy(
                reliability=ChannelReliability.RELIABLE,
                durability=ChannelDurability.VOLATILE,
            ),
        )
        runtime.subscribe_topic(
            command_id="subscribe",
            topic_id=topic_id,
            subscriber_agent_id=subscriber,
        )

        published = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": 1},
        )

        assert len(published.result["delivery_ids"]) == 1
        pending = runtime.list_pending_topic_deliveries(subscriber)
        assert [delivery.delivery_id for delivery in pending] == published.result["delivery_ids"]
        assert runtime.list_retained_topic_messages(topic_id) == []


def test_retained_history_enforces_keep_last_depth_and_keep_all(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        keep_last_topic = create_topic(
            runtime,
            suffix="keep-last",
            policy=make_policy(
                reliability=ChannelReliability.BEST_EFFORT,
                durability=ChannelDurability.RETAINED,
                history=ChannelHistory.KEEP_LAST,
                depth=2,
            ),
        )
        keep_all_topic = create_topic(
            runtime,
            suffix="keep-all",
            policy=make_policy(
                reliability=ChannelReliability.BEST_EFFORT,
                durability=ChannelDurability.RETAINED,
                history=ChannelHistory.KEEP_ALL,
                depth=1,
            ),
        )

        for sequence in (1, 2, 3):
            runtime.publish_topic(
                command_id=f"publish-last-{sequence}",
                topic_id=keep_last_topic,
                payload={"sequence": sequence},
            )
            runtime.publish_topic(
                command_id=f"publish-all-{sequence}",
                topic_id=keep_all_topic,
                payload={"sequence": sequence},
            )

        assert [
            message.payload["sequence"]
            for message in runtime.list_retained_topic_messages(keep_last_topic)
        ] == [2, 3]
        assert [
            message.payload["sequence"]
            for message in runtime.list_retained_topic_messages(keep_all_topic)
        ] == [1, 2, 3]


def test_ttl_hides_history_and_pending_delivery_and_rejects_late_ack(
    tmp_path,
    monkeypatch,
):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        subscriber = create_agent(runtime, "ttl")
        topic_id = create_topic(
            runtime,
            suffix="ttl",
            policy=make_policy(
                reliability=ChannelReliability.RELIABLE,
                durability=ChannelDurability.RETAINED,
                ttl_seconds=5.0,
            ),
        )
        runtime.subscribe_topic(
            command_id="subscribe",
            topic_id=topic_id,
            subscriber_agent_id=subscriber,
        )
        published = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": "short-lived"},
        )
        message_id = published.result["message_id"]
        delivery_id = published.result["delivery_ids"][0]

        assert [m.message_id for m in runtime.list_retained_topic_messages(topic_id)] == [
            message_id
        ]
        assert [
            d.delivery_id for d in runtime.list_pending_topic_deliveries(subscriber)
        ] == [delivery_id]

        clock.advance(seconds=6)

        assert runtime.list_retained_topic_messages(topic_id) == []
        assert runtime.list_pending_topic_deliveries(subscriber) == []
        assert runtime.get_topic_message(message_id).payload == {"value": "short-lived"}

        with pytest.raises(TopicDeliveryExpiredError):
            runtime.acknowledge_topic_delivery(
                command_id="ack-expired",
                delivery_id=delivery_id,
                subscriber_agent_id=subscriber,
            )


def test_deadline_projection_uses_creation_then_last_publish_across_restart(
    tmp_path,
    monkeypatch,
):
    clock = Clock()
    monkeypatch.setattr(runtime_module, "_utc_now", clock.utc_now)
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        topic_id = create_topic(
            runtime,
            suffix="deadline",
            policy=make_policy(
                reliability=ChannelReliability.BEST_EFFORT,
                durability=ChannelDurability.RETAINED,
                deadline_seconds=10.0,
            ),
        )
        no_deadline_topic = create_topic(
            runtime,
            suffix="no-deadline",
            policy=make_policy(
                reliability=ChannelReliability.BEST_EFFORT,
                durability=ChannelDurability.RETAINED,
                deadline_seconds=None,
            ),
        )

        assert runtime.is_topic_deadline_missed(topic_id) is False
        assert runtime.is_topic_deadline_missed(no_deadline_topic) is False

        clock.advance(seconds=11)
        assert runtime.is_topic_deadline_missed(topic_id) is True
        assert runtime.is_topic_deadline_missed(no_deadline_topic) is False

        runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": "reset deadline"},
        )
        assert runtime.is_topic_deadline_missed(topic_id) is False

    with RuntimeCore(db_path) as reopened:
        assert reopened.is_topic_deadline_missed(topic_id) is False
        clock.advance(seconds=11)
        assert reopened.is_topic_deadline_missed(topic_id) is True
