from __future__ import annotations

import pytest

from roagent.runtime_core.errors import (
    TopicDeliveryNotFoundError,
    TopicDeliveryOwnershipError,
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
    )


def setup_delivery(runtime: RuntimeCore, *, suffix: str) -> tuple[str, str, str, str]:
    agent_id = runtime.create_agent(
        command_id=f"agent-create-{suffix}",
        name=f"agent-{suffix}",
    ).result["agent_id"]
    topic_id = runtime.create_topic(
        command_id=f"topic-create-{suffix}",
        name=f"topic.{suffix}",
        payload_schema=f"topic.{suffix}/v1",
        policy=retained_policy(),
    ).result["topic_id"]
    subscription_id = runtime.subscribe_topic(
        command_id=f"subscribe-{suffix}",
        topic_id=topic_id,
        subscriber_agent_id=agent_id,
    ).result["subscription_id"]
    publish = runtime.publish_topic(
        command_id=f"publish-{suffix}",
        topic_id=topic_id,
        payload={"value": suffix},
    )
    return (
        agent_id,
        topic_id,
        subscription_id,
        publish.result["delivery_ids"][0],
    )


def test_acknowledgement_is_owner_bound_and_idempotent_across_command_ids(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id, topic_id, _, delivery_id = setup_delivery(runtime, suffix="ack")

        first = runtime.acknowledge_topic_delivery(
            command_id="ack-first",
            delivery_id=delivery_id,
            subscriber_agent_id=agent_id,
        )
        assert first.result["already_acknowledged"] is False
        acknowledged_at = first.result["acknowledged_at"]
        assert acknowledged_at

        replay = runtime.acknowledge_topic_delivery(
            command_id="ack-first",
            delivery_id=delivery_id,
            subscriber_agent_id=agent_id,
        )
        assert replay.replayed
        assert replay.result == first.result

        second_command = runtime.acknowledge_topic_delivery(
            command_id="ack-second",
            delivery_id=delivery_id,
            subscriber_agent_id=agent_id,
        )
        assert second_command.replayed is False
        assert second_command.result["already_acknowledged"] is True
        assert second_command.result["acknowledged_at"] == acknowledged_at

        delivery = runtime.get_topic_delivery(delivery_id)
        assert delivery.acknowledged_at == acknowledged_at
        assert runtime.list_pending_topic_deliveries(agent_id) == []
        assert runtime.get_agent(agent_id).state is AgentState.CREATED

        events = runtime.list_events(aggregate_id=topic_id)
        assert sum(
            event.event_type == "topic.delivery.acknowledged" for event in events
        ) == 1


def test_wrong_subscriber_cannot_acknowledge_delivery(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        owner_id, _, _, delivery_id = setup_delivery(runtime, suffix="owned")
        other_id = runtime.create_agent(
            command_id="agent-create-other",
            name="other",
        ).result["agent_id"]

        with pytest.raises(TopicDeliveryOwnershipError):
            runtime.acknowledge_topic_delivery(
                command_id="ack-wrong-owner",
                delivery_id=delivery_id,
                subscriber_agent_id=other_id,
            )

        assert runtime.get_topic_delivery(delivery_id).acknowledged_at is None
        assert [
            delivery.delivery_id
            for delivery in runtime.list_pending_topic_deliveries(owner_id)
        ] == [delivery_id]


def test_pending_and_acknowledged_delivery_state_reconstruct_after_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        agent_a = runtime.create_agent(
            command_id="agent-create-a",
            name="a",
        ).result["agent_id"]
        agent_b = runtime.create_agent(
            command_id="agent-create-b",
            name="b",
        ).result["agent_id"]
        topic_id = runtime.create_topic(
            command_id="topic-create",
            name="topic.restart-ack",
            payload_schema="topic.restart-ack/v1",
            policy=retained_policy(),
        ).result["topic_id"]
        for suffix, agent_id in (("a", agent_a), ("b", agent_b)):
            runtime.subscribe_topic(
                command_id=f"subscribe-{suffix}",
                topic_id=topic_id,
                subscriber_agent_id=agent_id,
            )

        published = runtime.publish_topic(
            command_id="publish",
            topic_id=topic_id,
            payload={"value": 1},
        )
        message_id = published.result["message_id"]
        deliveries = runtime.list_topic_deliveries(message_id)
        by_agent = {delivery.subscriber_agent_id: delivery for delivery in deliveries}

        runtime.acknowledge_topic_delivery(
            command_id="ack-a",
            delivery_id=by_agent[agent_a].delivery_id,
            subscriber_agent_id=agent_a,
        )

    with RuntimeCore(db_path) as reopened:
        assert reopened.list_pending_topic_deliveries(agent_a) == []
        pending_b = reopened.list_pending_topic_deliveries(agent_b)
        assert [delivery.delivery_id for delivery in pending_b] == [
            by_agent[agent_b].delivery_id
        ]

        reconstructed = reopened.list_topic_deliveries(message_id)
        states = {
            delivery.subscriber_agent_id: delivery.acknowledged_at
            for delivery in reconstructed
        }
        assert states[agent_a] is not None
        assert states[agent_b] is None


def test_unsubscribe_after_publish_does_not_invalidate_existing_delivery(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id, topic_id, subscription_id, delivery_id = setup_delivery(
            runtime,
            suffix="unsubscribe",
        )
        runtime.unsubscribe_topic(
            command_id="unsubscribe",
            subscription_id=subscription_id,
        )
        assert runtime.list_topic_subscriptions(topic_id) == []

        acknowledged = runtime.acknowledge_topic_delivery(
            command_id="ack-after-unsubscribe",
            delivery_id=delivery_id,
            subscriber_agent_id=agent_id,
        )
        assert acknowledged.result["already_acknowledged"] is False
        assert runtime.get_topic_delivery(delivery_id).acknowledged_at is not None


def test_acknowledge_missing_delivery_fails_without_side_effect(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = runtime.create_agent(
            command_id="agent-create",
            name="agent",
        ).result["agent_id"]

        with pytest.raises(TopicDeliveryNotFoundError):
            runtime.acknowledge_topic_delivery(
                command_id="ack-missing",
                delivery_id="delivery_missing",
                subscriber_agent_id=agent_id,
            )
