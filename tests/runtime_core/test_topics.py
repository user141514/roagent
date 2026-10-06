from __future__ import annotations

import math

import pytest

from roagent.runtime_core.errors import (
    AgentNotFoundError,
    CommandConflictError,
    SubscriptionConflictError,
    TopicConflictError,
    TopicNotFoundError,
)
from roagent.runtime_core.models import (
    AgentState,
    ChannelDurability,
    ChannelHistory,
    ChannelPolicy,
    ChannelReliability,
)
from roagent.runtime_core.runtime import RuntimeCore


def policy(
    *,
    reliability: ChannelReliability = ChannelReliability.RELIABLE,
    durability: ChannelDurability = ChannelDurability.RETAINED,
    history: ChannelHistory = ChannelHistory.KEEP_LAST,
    depth: int = 10,
    ttl_seconds: float | None = 300.0,
    deadline_seconds: float | None = 30.0,
) -> ChannelPolicy:
    return ChannelPolicy(
        reliability=reliability,
        durability=durability,
        history=history,
        depth=depth,
        ttl_seconds=ttl_seconds,
        deadline_seconds=deadline_seconds,
    )


def test_topic_identity_policy_replay_and_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"
    expected_policy = policy()

    with RuntimeCore(db_path) as runtime:
        created = runtime.create_topic(
            command_id="topic-create",
            name="review.verdict",
            payload_schema="review.verdict/v1",
            policy=expected_policy,
        )
        topic_id = created.result["topic_id"]

        replay = runtime.create_topic(
            command_id="topic-create",
            name="review.verdict",
            payload_schema="review.verdict/v1",
            policy=expected_policy,
        )
        assert replay.replayed
        assert replay.result["topic_id"] == topic_id

        topic = runtime.get_topic(topic_id)
        assert topic.topic_id == topic_id
        assert topic.name == "review.verdict"
        assert topic.payload_schema == "review.verdict/v1"
        assert topic.policy == expected_policy

        events = runtime.list_events(aggregate_id=topic_id)
        assert [event.event_type for event in events] == ["topic.created"]

    with RuntimeCore(db_path) as reopened:
        topic = reopened.get_topic(topic_id)
        assert topic.name == "review.verdict"
        assert topic.payload_schema == "review.verdict/v1"
        assert topic.policy == expected_policy


def test_topic_name_is_unique_and_policy_is_part_of_command_semantics(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        runtime.create_topic(
            command_id="topic-create",
            name="findings",
            payload_schema="finding/v1",
            policy=policy(),
        )

        with pytest.raises(TopicConflictError):
            runtime.create_topic(
                command_id="topic-create-2",
                name="findings",
                payload_schema="finding/v1",
                policy=policy(depth=20),
            )

        with pytest.raises(CommandConflictError):
            runtime.create_topic(
                command_id="topic-create",
                name="findings",
                payload_schema="finding/v1",
                policy=policy(depth=20),
            )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"depth": 0},
        {"depth": -1},
        {"depth": True},
        {"ttl_seconds": 0.0},
        {"ttl_seconds": -1.0},
        {"ttl_seconds": math.inf},
        {"ttl_seconds": math.nan},
        {"deadline_seconds": 0.0},
        {"deadline_seconds": math.inf},
    ],
)
def test_channel_policy_rejects_invalid_limits(kwargs):
    with pytest.raises(ValueError):
        policy(**kwargs)


def test_declared_subscription_is_unique_replay_safe_and_lifecycle_neutral(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = runtime.create_agent(
            command_id="agent-create",
            name="reviewer",
        ).result["agent_id"]
        topic_id = runtime.create_topic(
            command_id="topic-create",
            name="review.verdict",
            payload_schema="review.verdict/v1",
            policy=policy(),
        ).result["topic_id"]

        subscribed = runtime.subscribe_topic(
            command_id="subscribe",
            topic_id=topic_id,
            subscriber_agent_id=agent_id,
        )
        subscription_id = subscribed.result["subscription_id"]

        replay = runtime.subscribe_topic(
            command_id="subscribe",
            topic_id=topic_id,
            subscriber_agent_id=agent_id,
        )
        assert replay.replayed
        assert replay.result["subscription_id"] == subscription_id

        active = runtime.list_topic_subscriptions(topic_id)
        assert len(active) == 1
        assert active[0].subscription_id == subscription_id
        assert active[0].subscriber_agent_id == agent_id
        assert active[0].removed_at is None

        with pytest.raises(SubscriptionConflictError):
            runtime.subscribe_topic(
                command_id="subscribe-duplicate",
                topic_id=topic_id,
                subscriber_agent_id=agent_id,
            )

        assert runtime.get_agent(agent_id).state is AgentState.CREATED
        event_types = [
            event.event_type for event in runtime.list_events(aggregate_id=topic_id)
        ]
        assert event_types == ["topic.created", "topic.subscription.created"]


def test_unsubscribe_keeps_history_and_allows_resubscribe_after_restart(tmp_path):
    db_path = tmp_path / "runtime.sqlite3"

    with RuntimeCore(db_path) as runtime:
        agent_id = runtime.create_agent(
            command_id="agent-create",
            name="reviewer",
        ).result["agent_id"]
        topic_id = runtime.create_topic(
            command_id="topic-create",
            name="patches",
            payload_schema="patch/v1",
            policy=policy(
                reliability=ChannelReliability.BEST_EFFORT,
                durability=ChannelDurability.VOLATILE,
                history=ChannelHistory.KEEP_ALL,
                ttl_seconds=None,
                deadline_seconds=None,
            ),
        ).result["topic_id"]
        first_id = runtime.subscribe_topic(
            command_id="subscribe-first",
            topic_id=topic_id,
            subscriber_agent_id=agent_id,
        ).result["subscription_id"]

        removed = runtime.unsubscribe_topic(
            command_id="unsubscribe-first",
            subscription_id=first_id,
        )
        assert removed.result["removed"] is True
        assert runtime.get_topic_subscription(first_id).removed_at is not None
        assert runtime.list_topic_subscriptions(topic_id) == []

        second_id = runtime.subscribe_topic(
            command_id="subscribe-second",
            topic_id=topic_id,
            subscriber_agent_id=agent_id,
        ).result["subscription_id"]
        assert second_id != first_id

        all_rows = runtime.list_topic_subscriptions(topic_id, active_only=False)
        assert [row.subscription_id for row in all_rows] == [first_id, second_id]
        assert all_rows[0].removed_at is not None
        assert all_rows[1].removed_at is None

    with RuntimeCore(db_path) as reopened:
        active = reopened.list_topic_subscriptions(topic_id)
        assert [row.subscription_id for row in active] == [second_id]
        assert reopened.get_topic_subscription(first_id).removed_at is not None


def test_subscription_requires_existing_topic_and_agent(tmp_path):
    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        agent_id = runtime.create_agent(
            command_id="agent-create",
            name="reviewer",
        ).result["agent_id"]
        topic_id = runtime.create_topic(
            command_id="topic-create",
            name="runtime.health",
            payload_schema="runtime.health/v1",
            policy=policy(),
        ).result["topic_id"]

        with pytest.raises(TopicNotFoundError):
            runtime.subscribe_topic(
                command_id="missing-topic",
                topic_id="topic_missing",
                subscriber_agent_id=agent_id,
            )

        with pytest.raises(AgentNotFoundError):
            runtime.subscribe_topic(
                command_id="missing-agent",
                topic_id=topic_id,
                subscriber_agent_id="agent_missing",
            )
