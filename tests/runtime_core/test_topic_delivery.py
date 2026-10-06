from __future__ import annotations

import pytest

from roagent.runtime_core.errors import (
    CommandConflictError,
    TopicNotFoundError,
    UnsupportedChannelPolicyError,
)
from roagent.runtime_core.models import (
    AgentState,
    ChannelDurability,
    ChannelHistory,
    ChannelPolicy,
    ChannelReliability,
)
from roagent.runtime_core.runtime import RuntimeCore


def retained_policy() -> ChannelPolicy:
    return ChannelPolicy(
        reliability=ChannelReliability.RELIABLE,
        durability=ChannelDurability.RETAINED,
        history=ChannelHistory.KEEP_LAST,
        depth=10,
        ttl_seconds=300.0,
        deadline_seconds=30.0,
    )


def _agent(runtime: RuntimeCore, suffix: str) -> str:
    return runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name=f"agent-{suffix}",
    ).result["agent_id"]


def _topic(
    runtime: RuntimeCore,
    *,
    suffix: str,
    policy: ChannelPolicy | None = None,
) -> str:
    return runtime.create_topic(
        command_id=f"topic-create-{suffix}",
        name=f"topic.{suffix}",
        payload_schema=f"topic.{suffix}/v1",
        policy=policy or retained_policy(),
    ).result["topic_id"]


def test_reliable_retained_publish_fans_out_only_to_active_subscribers(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_a = _agent(runtime, "a")
        agent_b = _agent(runtime, "b")
        agent_removed = _agent(runtime, "removed")
        topic_id = _topic(runtime, suffix="fanout")

        sub_a = runtime.subscribe_topic(
            command_id="subscribe-a",
            topic_id=topic_id,
            subscriber_agent_id=agent_a,
        ).result["subscription_id"]
        sub_b = runtime.subscribe_topic(
            command_id="subscribe-b",
            topic_id=topic_id,
            subscriber_agent_id=agent_b,
        ).result["subscription_id"]
        removed = runtime.subscribe_topic(
            command_id="subscribe-removed",
            topic_id=topic_id,
            subscriber_agent_id=agent_removed,
        ).result["subscription_id"]
        runtime.unsubscribe_topic(
            command_id="unsubscribe-removed",
            subscription_id=removed,
        )

        published = runtime.publish_topic(
            command_id="publish-1",
            topic_id=topic_id,
            payload={"verdict": "PASS", "score": 1},
        )
        message_id = published.result["message_id"]

        assert published.result["topic_id"] == topic_id
        assert published.result["subscriber_count"] == 2
        assert len(published.result["delivery_ids"]) == 2

        message = runtime.get_topic_message(message_id)
        assert message.topic_id == topic_id
        assert message.payload == {"verdict": "PASS", "score": 1}

        deliveries = runtime.list_topic_deliveries(message_id)
        assert {delivery.subscriber_agent_id for delivery in deliveries} == {
            agent_a,
            agent_b,
        }
        assert all(delivery.acknowledged_at is None for delivery in deliveries)
        assert {delivery.delivery_id for delivery in deliveries} == set(
            published.result["delivery_ids"]
        )

        # Delivery routing state never mutates Agent lifecycle.
        assert runtime.get_agent(agent_a).state is AgentState.CREATED
        assert runtime.get_agent(agent_b).state is AgentState.CREATED
        assert runtime.get_agent(agent_removed).state is AgentState.CREATED

        event_types = [
            event.event_type for event in runtime.list_events(aggregate_id=topic_id)
        ]
        assert event_types.count("topic.message.published") == 1
        assert event_types.count("topic.delivery.created") == 2

        # The active subscriptions themselves are unchanged.
        active = runtime.list_topic_subscriptions(topic_id)
        assert {row.subscription_id for row in active} == {sub_a, sub_b}


def test_publish_replay_does_not_duplicate_message_or_fanout(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = _agent(runtime, "subscriber")
        topic_id = _topic(runtime, suffix="replay")
        runtime.subscribe_topic(
            command_id="subscribe",
            topic_id=topic_id,
            subscriber_agent_id=agent_id,
        )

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
        assert len(runtime.list_topic_deliveries(first.result["message_id"])) == 1

        events = runtime.list_events(aggregate_id=topic_id)
        assert sum(event.event_type == "topic.message.published" for event in events) == 1
        assert sum(event.event_type == "topic.delivery.created" for event in events) == 1

        with pytest.raises(CommandConflictError):
            runtime.publish_topic(
                command_id="publish",
                topic_id=topic_id,
                payload={"value": 2},
            )


def test_publish_and_deliveries_reconstruct_after_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        agent_id = _agent(runtime, "restart")
        topic_id = _topic(runtime, suffix="restart")
        runtime.subscribe_topic(
            command_id="subscribe",
            topic_id=topic_id,
            subscriber_agent_id=agent_id,
        )
        receipt = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"message": "persist me"},
        )
        message_id = receipt.result["message_id"]
        delivery_id = receipt.result["delivery_ids"][0]

    with RuntimeCore(db_path) as reopened:
        message = reopened.get_topic_message(message_id)
        delivery = reopened.get_topic_delivery(delivery_id)

        assert message.topic_id == topic_id
        assert message.payload == {"message": "persist me"}
        assert delivery.message_id == message_id
        assert delivery.subscriber_agent_id == agent_id
        assert delivery.acknowledged_at is None


def test_zero_subscriber_publish_still_retains_message(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        topic_id = _topic(runtime, suffix="empty")

        receipt = runtime.publish_topic(
            command_id="publish-empty",
            topic_id=topic_id,
            payload={"value": "retained"},
        )
        assert receipt.result["subscriber_count"] == 0
        assert receipt.result["delivery_ids"] == []

        message = runtime.get_topic_message(receipt.result["message_id"])
        assert message.payload == {"value": "retained"}
        assert runtime.list_topic_deliveries(message.message_id) == []


@pytest.mark.parametrize(
    "policy",
    [
        ChannelPolicy(
            reliability=ChannelReliability.BEST_EFFORT,
            durability=ChannelDurability.RETAINED,
            history=ChannelHistory.KEEP_LAST,
            depth=10,
        ),
        ChannelPolicy(
            reliability=ChannelReliability.RELIABLE,
            durability=ChannelDurability.VOLATILE,
            history=ChannelHistory.KEEP_LAST,
            depth=10,
        ),
    ],
)
def test_publish_rejects_policy_semantics_not_implemented_until_task_6_4(
    tmp_path,
    policy,
):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        topic_id = _topic(
            runtime,
            suffix=policy.reliability.value + policy.durability.value,
            policy=policy,
        )

        with pytest.raises(UnsupportedChannelPolicyError):
            runtime.publish_topic(
                command_id="publish-unsupported",
                topic_id=topic_id,
                payload={"value": 1},
            )

        event_types = [
            event.event_type for event in runtime.list_events(aggregate_id=topic_id)
        ]
        assert event_types == ["topic.created"]


def test_publish_requires_existing_topic(tmp_path):
    with (
        RuntimeCore(tmp_path / "runtime.sqlite3") as runtime,
        pytest.raises(TopicNotFoundError),
    ):
        runtime.publish_topic(
            command_id="publish-missing",
            topic_id="topic_missing",
            payload={"value": 1},
        )
