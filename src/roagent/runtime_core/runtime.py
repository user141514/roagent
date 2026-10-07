"""Authoritative command and lifecycle boundary for RoAgent."""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from .errors import (
    AgentNotFoundError,
    AgentSelectionRequiredError,
    ArtifactNotFoundError,
    CommandConflictError,
    EvidenceError,
    GoalNotFoundError,
    InvalidTransitionError,
    LeaseConflictError,
    LeaseExpiredError,
    LeaseNotFoundError,
    LeaseOwnershipError,
    ObservationNotFoundError,
    ResourceClaimRequiredError,
    ResourceConflictError,
    ResourceNotFoundError,
    RuntimeInvariantError,
    SubscriptionConflictError,
    SubscriptionNotFoundError,
    TaskNotFoundError,
    TopicConflictError,
    TopicDeliveryExpiredError,
    TopicDeliveryNotFoundError,
    TopicDeliveryOwnershipError,
    TopicMessageNotFoundError,
    TopicNotFoundError,
)
from .models import (
    ActionTask,
    AgentState,
    Artifact,
    ChannelDurability,
    ChannelHistory,
    ChannelPolicy,
    ChannelReliability,
    CommandReceipt,
    Event,
    Goal,
    KnownWorktree,
    LivelinessLease,
    ManagedAgent,
    Observation,
    ObservationClass,
    ResourceBinding,
    ResourceClaim,
    TaskFeedback,
    TaskState,
    Topic,
    TopicDelivery,
    TopicMessage,
    TopicSubscription,
    TopicWakeup,
)
from .store import SQLiteStore

CommandEffect = Callable[[sqlite3.Connection], dict[str, Any]]


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _canonical_json(value: dict[str, Any]) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _payload_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()


def _normalized_absolute_worktree_locator(locator: str) -> str | None:
    normalized = os.path.normpath(os.path.expanduser(locator.strip()))
    if not os.path.isabs(normalized):
        return None
    path = Path(normalized)
    if path.exists():
        normalized = str(path.resolve(strict=True))
    return os.path.normpath(normalized)


def _canonical_worktree_identity(locator: str) -> str | None:
    normalized = _normalized_absolute_worktree_locator(locator)
    if normalized is None:
        return None
    return os.path.normcase(normalized)


def _lease_expiry(now: str, ttl_seconds: float) -> str:
    if (
        isinstance(ttl_seconds, bool)
        or not isinstance(ttl_seconds, (int, float))
        or not math.isfinite(float(ttl_seconds))
        or ttl_seconds <= 0
    ):
        raise ValueError("ttl_seconds must be a positive finite number")
    return (
        datetime.fromisoformat(now) + timedelta(seconds=float(ttl_seconds))
    ).isoformat(timespec="microseconds")


def _lease_is_expired(*, expires_at: str, now: str) -> bool:
    return datetime.fromisoformat(now) >= datetime.fromisoformat(expires_at)


def _elapsed_limit_reached(
    *,
    baseline_at: str,
    seconds: float | None,
    now: str,
) -> bool:
    if seconds is None:
        return False
    return datetime.fromisoformat(now) >= (
        datetime.fromisoformat(baseline_at) + timedelta(seconds=float(seconds))
    )


class RuntimeCore:
    """The sole acceptance authority for durable runtime transitions."""

    def __init__(
        self,
        db_path: str | Path,
        *,
        topic_wakeup_sink: Callable[[TopicWakeup], None] | None = None,
    ) -> None:
        self.__store = SQLiteStore(db_path)
        self._topic_wakeup_sink = topic_wakeup_sink

    def __enter__(self) -> RuntimeCore:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        self.close()

    def close(self) -> None:
        self.__store.close()

    @property
    def schema_version(self) -> int:
        return self.__store.schema_version

    # ------------------------------------------------------------------
    # Goal intent
    # ------------------------------------------------------------------

    def create_goal(
        self,
        *,
        command_id: str,
        title: str,
        acceptance_criteria: str,
    ) -> CommandReceipt:
        normalized_title = title.strip()
        normalized_criteria = acceptance_criteria.strip()
        if not normalized_title:
            raise ValueError("goal title must be non-empty")
        if not normalized_criteria:
            raise ValueError("acceptance_criteria must be non-empty")

        payload = {
            "title": normalized_title,
            "acceptance_criteria": normalized_criteria,
        }

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            goal_id = f"goal_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO goals(goal_id, title, acceptance_criteria, created_at) "
                "VALUES (?, ?, ?, ?)",
                (goal_id, normalized_title, normalized_criteria, now),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="goal.created",
                aggregate_type="goal",
                aggregate_id=goal_id,
                payload={
                    "title": normalized_title,
                    "acceptance_criteria": normalized_criteria,
                },
            )
            return {
                "goal_id": goal_id,
                "title": normalized_title,
                "acceptance_criteria": normalized_criteria,
            }

        return self._execute_command(
            command_id=command_id,
            kind="goal.create",
            target_id="goal:new",
            payload=payload,
            effect=effect,
        )

    def get_goal(self, goal_id: str) -> Goal:
        row = self.__store.fetchone(
            "SELECT goal_id, title, acceptance_criteria, created_at "
            "FROM goals WHERE goal_id = ?",
            (goal_id,),
        )
        if row is None:
            raise GoalNotFoundError(goal_id)
        return Goal(
            goal_id=row["goal_id"],
            title=row["title"],
            acceptance_criteria=row["acceptance_criteria"],
            created_at=row["created_at"],
        )

    def list_goals(self) -> list[Goal]:
        rows = self.__store.fetchall(
            "SELECT goal_id, title, acceptance_criteria, created_at "
            "FROM goals ORDER BY created_at, goal_id"
        )
        return [
            Goal(
                goal_id=row["goal_id"],
                title=row["title"],
                acceptance_criteria=row["acceptance_criteria"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Artifact references
    # ------------------------------------------------------------------

    def create_artifact(
        self,
        *,
        command_id: str,
        task_id: str,
        name: str,
        kind: str,
        locator: str,
    ) -> CommandReceipt:
        normalized_name = name.strip()
        normalized_kind = kind.strip()
        normalized_locator = locator.strip()
        if not normalized_name:
            raise ValueError("artifact name must be non-empty")
        if not normalized_kind:
            raise ValueError("artifact kind must be non-empty")
        if not normalized_locator:
            raise ValueError("artifact locator must be non-empty")

        payload = {
            "task_id": task_id,
            "name": normalized_name,
            "kind": normalized_kind,
            "locator": normalized_locator,
        }

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task_row = connection.execute(
                "SELECT 1 FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if task_row is None:
                raise TaskNotFoundError(task_id)

            artifact_id = f"artifact_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO artifacts(artifact_id, task_id, name, kind, locator, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    artifact_id,
                    task_id,
                    normalized_name,
                    normalized_kind,
                    normalized_locator,
                    now,
                ),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="artifact.created",
                aggregate_type="artifact",
                aggregate_id=artifact_id,
                payload={
                    "task_id": task_id,
                    "name": normalized_name,
                    "kind": normalized_kind,
                    "locator": normalized_locator,
                },
            )
            return {
                "artifact_id": artifact_id,
                "task_id": task_id,
                "name": normalized_name,
                "kind": normalized_kind,
                "locator": normalized_locator,
            }

        return self._execute_command(
            command_id=command_id,
            kind="artifact.create",
            target_id="artifact:new",
            payload=payload,
            effect=effect,
        )

    def get_artifact(self, artifact_id: str) -> Artifact:
        row = self.__store.fetchone(
            "SELECT artifact_id, task_id, name, kind, locator, created_at "
            "FROM artifacts WHERE artifact_id = ?",
            (artifact_id,),
        )
        if row is None:
            raise ArtifactNotFoundError(artifact_id)
        return Artifact(
            artifact_id=row["artifact_id"],
            task_id=row["task_id"],
            name=row["name"],
            kind=row["kind"],
            locator=row["locator"],
            created_at=row["created_at"],
        )

    def list_artifacts(self) -> list[Artifact]:
        rows = self.__store.fetchall(
            "SELECT artifact_id FROM artifacts ORDER BY created_at, artifact_id"
        )
        return [self.get_artifact(row["artifact_id"]) for row in rows]

    def list_task_artifacts(self, task_id: str) -> list[Artifact]:
        self.get_task(task_id)
        rows = self.__store.fetchall(
            "SELECT artifact_id FROM artifacts "
            "WHERE task_id = ? ORDER BY created_at, artifact_id",
            (task_id,),
        )
        return [self.get_artifact(row["artifact_id"]) for row in rows]

    # ------------------------------------------------------------------
    # ManagedAgent lifecycle
    # ------------------------------------------------------------------

    def create_agent(self, *, command_id: str, name: str) -> CommandReceipt:
        payload = {"name": name}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            agent_id = f"agent_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO agents(agent_id, name, state, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (agent_id, name, AgentState.CREATED.value, now, now),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="agent.created",
                aggregate_type="agent",
                aggregate_id=agent_id,
                payload={"name": name, "state": AgentState.CREATED.value},
            )
            return {"agent_id": agent_id, "state": AgentState.CREATED.value}

        return self._execute_command(
            command_id=command_id,
            kind="agent.create",
            target_id="agent:new",
            payload=payload,
            effect=effect,
        )

    def list_agents(self) -> list[ManagedAgent]:
        rows = self.__store.fetchall(
            "SELECT agent_id FROM agents ORDER BY created_at, agent_id"
        )
        return [self.get_agent(row["agent_id"]) for row in rows]

    def configure_agent(self, *, command_id: str, agent_id: str) -> CommandReceipt:
        return self._transition_agent(
            command_id=command_id,
            agent_id=agent_id,
            kind="agent.configure",
            allowed_from={AgentState.CREATED},
            next_state=AgentState.CONFIGURED,
            event_type="agent.configured",
        )

    def activate_agent(self, *, command_id: str, agent_id: str) -> CommandReceipt:
        return self._transition_agent(
            command_id=command_id,
            agent_id=agent_id,
            kind="agent.activate",
            allowed_from={AgentState.CONFIGURED},
            next_state=AgentState.ACTIVE,
            event_type="agent.activated",
        )

    def deactivate_agent(self, *, command_id: str, agent_id: str) -> CommandReceipt:
        return self._transition_agent(
            command_id=command_id,
            agent_id=agent_id,
            kind="agent.deactivate",
            allowed_from={AgentState.ACTIVE},
            next_state=AgentState.CONFIGURED,
            event_type="agent.deactivated",
        )

    def finalize_agent(self, *, command_id: str, agent_id: str) -> CommandReceipt:
        return self._transition_agent(
            command_id=command_id,
            agent_id=agent_id,
            kind="agent.finalize",
            allowed_from={AgentState.CREATED, AgentState.CONFIGURED},
            next_state=AgentState.FINALIZED,
            event_type="agent.finalized",
        )

    def get_agent(self, agent_id: str) -> ManagedAgent:
        row = self.__store.fetchone(
            "SELECT agent_id, name, state, created_at, updated_at FROM agents WHERE agent_id = ?",
            (agent_id,),
        )
        if row is None:
            raise AgentNotFoundError(agent_id)
        try:
            state = AgentState(row["state"])
        except ValueError as error:
            raise RuntimeInvariantError(
                f"agent {agent_id} has unknown state {row['state']!r}"
            ) from error
        return ManagedAgent(
            agent_id=row["agent_id"],
            name=row["name"],
            state=state,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    # ------------------------------------------------------------------
    # Topic / Channel identity and declared subscriptions
    # ------------------------------------------------------------------

    def list_topics(self) -> list[Topic]:
        rows = self.__store.fetchall(
            "SELECT topic_id FROM topics ORDER BY created_at, topic_id"
        )
        return [self.get_topic(row["topic_id"]) for row in rows]

    def create_topic(
        self,
        *,
        command_id: str,
        name: str,
        payload_schema: str,
        policy: ChannelPolicy,
    ) -> CommandReceipt:
        normalized_name = name.strip()
        normalized_schema = payload_schema.strip()
        if not normalized_name:
            raise ValueError("topic name must be non-empty")
        if not normalized_schema:
            raise ValueError("payload_schema must be non-empty")
        if not isinstance(policy, ChannelPolicy):
            raise ValueError("policy must be a ChannelPolicy")

        policy_payload = {
            "reliability": policy.reliability.value,
            "durability": policy.durability.value,
            "history": policy.history.value,
            "depth": policy.depth,
            "ttl_seconds": policy.ttl_seconds,
            "deadline_seconds": policy.deadline_seconds,
        }
        payload = {
            "name": normalized_name,
            "payload_schema": normalized_schema,
            "policy": policy_payload,
        }

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            topic_id = f"topic_{uuid4().hex}"
            now = _utc_now()
            try:
                connection.execute(
                    "INSERT INTO topics("
                    "topic_id, name, payload_schema, reliability, durability, history, "
                    "depth, ttl_seconds, deadline_seconds, created_at"
                    ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        topic_id,
                        normalized_name,
                        normalized_schema,
                        policy.reliability.value,
                        policy.durability.value,
                        policy.history.value,
                        policy.depth,
                        policy.ttl_seconds,
                        policy.deadline_seconds,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise TopicConflictError(
                    f"topic name {normalized_name!r} already exists"
                ) from error

            self._append_event(
                connection,
                command_id=command_id,
                event_type="topic.created",
                aggregate_type="topic",
                aggregate_id=topic_id,
                payload={
                    "name": normalized_name,
                    "payload_schema": normalized_schema,
                    "policy": policy_payload,
                },
            )
            return {
                "topic_id": topic_id,
                "name": normalized_name,
                "payload_schema": normalized_schema,
            }

        return self._execute_command(
            command_id=command_id,
            kind="topic.create",
            target_id="topic:new",
            payload=payload,
            effect=effect,
        )

    def get_topic(self, topic_id: str) -> Topic:
        row = self.__store.fetchone(
            "SELECT topic_id, name, payload_schema, reliability, durability, history, "
            "depth, ttl_seconds, deadline_seconds, created_at "
            "FROM topics WHERE topic_id = ?",
            (topic_id,),
        )
        if row is None:
            raise TopicNotFoundError(topic_id)
        try:
            policy = ChannelPolicy(
                reliability=ChannelReliability(row["reliability"]),
                durability=ChannelDurability(row["durability"]),
                history=ChannelHistory(row["history"]),
                depth=int(row["depth"]),
                ttl_seconds=(
                    None if row["ttl_seconds"] is None else float(row["ttl_seconds"])
                ),
                deadline_seconds=(
                    None
                    if row["deadline_seconds"] is None
                    else float(row["deadline_seconds"])
                ),
            )
        except (TypeError, ValueError) as error:
            raise RuntimeInvariantError(
                f"topic {topic_id} has invalid durable ChannelPolicy"
            ) from error
        return Topic(
            topic_id=row["topic_id"],
            name=row["name"],
            payload_schema=row["payload_schema"],
            policy=policy,
            created_at=row["created_at"],
        )

    def subscribe_topic(
        self,
        *,
        command_id: str,
        topic_id: str,
        subscriber_agent_id: str,
    ) -> CommandReceipt:
        payload = {"subscriber_agent_id": subscriber_agent_id}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            if connection.execute(
                "SELECT 1 FROM topics WHERE topic_id = ?",
                (topic_id,),
            ).fetchone() is None:
                raise TopicNotFoundError(topic_id)
            if connection.execute(
                "SELECT 1 FROM agents WHERE agent_id = ?",
                (subscriber_agent_id,),
            ).fetchone() is None:
                raise AgentNotFoundError(subscriber_agent_id)

            active = connection.execute(
                "SELECT subscription_id FROM topic_subscriptions "
                "WHERE topic_id = ? AND subscriber_agent_id = ? AND removed_at IS NULL",
                (topic_id, subscriber_agent_id),
            ).fetchone()
            if active is not None:
                raise SubscriptionConflictError(
                    f"agent {subscriber_agent_id} already has active subscription "
                    f"{active['subscription_id']} on topic {topic_id}"
                )

            subscription_id = f"sub_{uuid4().hex}"
            now = _utc_now()
            try:
                connection.execute(
                    "INSERT INTO topic_subscriptions("
                    "subscription_id, topic_id, subscriber_agent_id, created_at, removed_at"
                    ") VALUES (?, ?, ?, ?, NULL)",
                    (subscription_id, topic_id, subscriber_agent_id, now),
                )
            except sqlite3.IntegrityError as error:
                raise SubscriptionConflictError(
                    f"active subscription already exists for "
                    f"{topic_id}/{subscriber_agent_id}"
                ) from error

            self._append_event(
                connection,
                command_id=command_id,
                event_type="topic.subscription.created",
                aggregate_type="topic",
                aggregate_id=topic_id,
                payload={
                    "subscription_id": subscription_id,
                    "subscriber_agent_id": subscriber_agent_id,
                },
            )
            return {
                "subscription_id": subscription_id,
                "topic_id": topic_id,
                "subscriber_agent_id": subscriber_agent_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="topic.subscribe",
            target_id=topic_id,
            payload=payload,
            effect=effect,
        )

    def unsubscribe_topic(
        self,
        *,
        command_id: str,
        subscription_id: str,
    ) -> CommandReceipt:
        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            row = connection.execute(
                "SELECT topic_id, subscriber_agent_id, removed_at "
                "FROM topic_subscriptions WHERE subscription_id = ?",
                (subscription_id,),
            ).fetchone()
            if row is None:
                raise SubscriptionNotFoundError(subscription_id)
            if row["removed_at"] is not None:
                raise InvalidTransitionError(
                    f"subscription {subscription_id} is already removed"
                )

            now = _utc_now()
            connection.execute(
                "UPDATE topic_subscriptions SET removed_at = ? WHERE subscription_id = ?",
                (now, subscription_id),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="topic.subscription.removed",
                aggregate_type="topic",
                aggregate_id=row["topic_id"],
                payload={
                    "subscription_id": subscription_id,
                    "subscriber_agent_id": row["subscriber_agent_id"],
                },
            )
            return {
                "subscription_id": subscription_id,
                "topic_id": row["topic_id"],
                "removed": True,
            }

        return self._execute_command(
            command_id=command_id,
            kind="topic.unsubscribe",
            target_id=subscription_id,
            payload={},
            effect=effect,
        )

    def get_topic_subscription(self, subscription_id: str) -> TopicSubscription:
        row = self.__store.fetchone(
            "SELECT subscription_id, topic_id, subscriber_agent_id, created_at, removed_at "
            "FROM topic_subscriptions WHERE subscription_id = ?",
            (subscription_id,),
        )
        if row is None:
            raise SubscriptionNotFoundError(subscription_id)
        return TopicSubscription(
            subscription_id=row["subscription_id"],
            topic_id=row["topic_id"],
            subscriber_agent_id=row["subscriber_agent_id"],
            created_at=row["created_at"],
            removed_at=row["removed_at"],
        )

    def list_topic_subscriptions(
        self,
        topic_id: str,
        *,
        active_only: bool = True,
    ) -> list[TopicSubscription]:
        if self.__store.fetchone(
            "SELECT 1 FROM topics WHERE topic_id = ?",
            (topic_id,),
        ) is None:
            raise TopicNotFoundError(topic_id)

        query = (
            "SELECT subscription_id, topic_id, subscriber_agent_id, created_at, removed_at "
            "FROM topic_subscriptions WHERE topic_id = ?"
        )
        if active_only:
            query += " AND removed_at IS NULL"
        query += " ORDER BY created_at, subscription_id"
        rows = self.__store.fetchall(query, (topic_id,))
        return [
            TopicSubscription(
                subscription_id=row["subscription_id"],
                topic_id=row["topic_id"],
                subscriber_agent_id=row["subscriber_agent_id"],
                created_at=row["created_at"],
                removed_at=row["removed_at"],
            )
            for row in rows
        ]

    def publish_topic(
        self,
        *,
        command_id: str,
        topic_id: str,
        payload: dict[str, Any],
    ) -> CommandReceipt:
        command_payload = {"payload": payload}
        accepted_wakeups: list[TopicWakeup] = []

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            topic = connection.execute(
                "SELECT reliability, durability FROM topics WHERE topic_id = ?",
                (topic_id,),
            ).fetchone()
            if topic is None:
                raise TopicNotFoundError(topic_id)

            subscribers = connection.execute(
                "SELECT subscriber_agent_id FROM topic_subscriptions "
                "WHERE topic_id = ? AND removed_at IS NULL "
                "ORDER BY created_at, subscription_id",
                (topic_id,),
            ).fetchall()

            message_id = f"msg_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO topic_messages(message_id, topic_id, payload_json, published_at) "
                "VALUES (?, ?, ?, ?)",
                (message_id, topic_id, _canonical_json(payload), now),
            )

            self._append_event(
                connection,
                command_id=command_id,
                event_type="topic.message.published",
                aggregate_type="topic",
                aggregate_id=topic_id,
                payload={
                    "message_id": message_id,
                    "subscriber_count": len(subscribers),
                    "reliability": topic["reliability"],
                    "durability": topic["durability"],
                },
            )

            delivery_ids: list[str] = []
            delivery_by_subscriber: dict[str, str] = {}
            if topic["reliability"] == ChannelReliability.RELIABLE.value:
                for subscriber in subscribers:
                    subscriber_agent_id = subscriber["subscriber_agent_id"]
                    delivery_id = f"delivery_{uuid4().hex}"
                    delivery_ids.append(delivery_id)
                    delivery_by_subscriber[subscriber_agent_id] = delivery_id
                    connection.execute(
                        "INSERT INTO topic_deliveries("
                        "delivery_id, message_id, subscriber_agent_id, created_at, "
                        "acknowledged_at"
                        ") VALUES (?, ?, ?, ?, NULL)",
                        (
                            delivery_id,
                            message_id,
                            subscriber_agent_id,
                            now,
                        ),
                    )
                    self._append_event(
                        connection,
                        command_id=command_id,
                        event_type="topic.delivery.created",
                        aggregate_type="topic",
                        aggregate_id=topic_id,
                        payload={
                            "delivery_id": delivery_id,
                            "message_id": message_id,
                            "subscriber_agent_id": subscriber_agent_id,
                        },
                    )

            accepted_wakeups.extend(
                TopicWakeup(
                    topic_id=topic_id,
                    message_id=message_id,
                    subscriber_agent_id=subscriber["subscriber_agent_id"],
                    delivery_id=delivery_by_subscriber.get(
                        subscriber["subscriber_agent_id"]
                    ),
                )
                for subscriber in subscribers
            )

            return {
                "message_id": message_id,
                "topic_id": topic_id,
                "subscriber_count": len(subscribers),
                "delivery_ids": delivery_ids,
            }

        receipt = self._execute_command(
            command_id=command_id,
            kind="topic.publish",
            target_id=topic_id,
            payload=command_payload,
            effect=effect,
        )
        if not receipt.replayed and self._topic_wakeup_sink is not None:
            for wakeup in accepted_wakeups:
                try:
                    self._topic_wakeup_sink(wakeup)
                except Exception:
                    # Wakeups are a best-effort in-process projection only.
                    # The durable publish/delivery commit remains authoritative.
                    continue
        return receipt

    def get_topic_message(self, message_id: str) -> TopicMessage:
        row = self.__store.fetchone(
            "SELECT message_id, topic_id, payload_json, published_at "
            "FROM topic_messages WHERE message_id = ?",
            (message_id,),
        )
        if row is None:
            raise TopicMessageNotFoundError(message_id)
        value = json.loads(row["payload_json"])
        if not isinstance(value, dict):
            raise RuntimeInvariantError(
                f"topic message {message_id} payload is not a JSON object"
            )
        return TopicMessage(
            message_id=row["message_id"],
            topic_id=row["topic_id"],
            payload=value,
            published_at=row["published_at"],
        )

    def list_retained_topic_messages(self, topic_id: str) -> list[TopicMessage]:
        topic = self.__store.fetchone(
            "SELECT durability, history, depth, ttl_seconds "
            "FROM topics WHERE topic_id = ?",
            (topic_id,),
        )
        if topic is None:
            raise TopicNotFoundError(topic_id)
        if topic["durability"] != ChannelDurability.RETAINED.value:
            return []

        try:
            history = ChannelHistory(topic["history"])
            depth = int(topic["depth"])
            ttl_seconds = (
                None if topic["ttl_seconds"] is None else float(topic["ttl_seconds"])
            )
        except (TypeError, ValueError) as error:
            raise RuntimeInvariantError(
                f"topic {topic_id} has invalid durable history policy"
            ) from error

        now = _utc_now()
        rows = self.__store.fetchall(
            "SELECT message_id, topic_id, payload_json, published_at "
            "FROM topic_messages WHERE topic_id = ? "
            "ORDER BY published_at, message_id",
            (topic_id,),
        )
        messages: list[TopicMessage] = []
        for row in rows:
            if _elapsed_limit_reached(
                baseline_at=row["published_at"],
                seconds=ttl_seconds,
                now=now,
            ):
                continue
            value = json.loads(row["payload_json"])
            if not isinstance(value, dict):
                raise RuntimeInvariantError(
                    f"topic message {row['message_id']} payload is not a JSON object"
                )
            messages.append(
                TopicMessage(
                    message_id=row["message_id"],
                    topic_id=row["topic_id"],
                    payload=value,
                    published_at=row["published_at"],
                )
            )

        if history is ChannelHistory.KEEP_LAST:
            return messages[-depth:]
        return messages

    def is_topic_deadline_missed(self, topic_id: str) -> bool:
        topic = self.__store.fetchone(
            "SELECT created_at, deadline_seconds FROM topics WHERE topic_id = ?",
            (topic_id,),
        )
        if topic is None:
            raise TopicNotFoundError(topic_id)
        if topic["deadline_seconds"] is None:
            return False
        try:
            deadline_seconds = float(topic["deadline_seconds"])
        except (TypeError, ValueError) as error:
            raise RuntimeInvariantError(
                f"topic {topic_id} has invalid durable deadline policy"
            ) from error

        latest = self.__store.fetchone(
            "SELECT published_at FROM topic_messages WHERE topic_id = ? "
            "ORDER BY published_at DESC, message_id DESC LIMIT 1",
            (topic_id,),
        )
        baseline_at = topic["created_at"] if latest is None else latest["published_at"]
        return _elapsed_limit_reached(
            baseline_at=baseline_at,
            seconds=deadline_seconds,
            now=_utc_now(),
        )

    def get_topic_delivery(self, delivery_id: str) -> TopicDelivery:
        row = self.__store.fetchone(
            "SELECT delivery_id, message_id, subscriber_agent_id, created_at, "
            "acknowledged_at FROM topic_deliveries WHERE delivery_id = ?",
            (delivery_id,),
        )
        if row is None:
            raise TopicDeliveryNotFoundError(delivery_id)
        return TopicDelivery(
            delivery_id=row["delivery_id"],
            message_id=row["message_id"],
            subscriber_agent_id=row["subscriber_agent_id"],
            created_at=row["created_at"],
            acknowledged_at=row["acknowledged_at"],
        )

    def list_topic_deliveries(self, message_id: str) -> list[TopicDelivery]:
        if self.__store.fetchone(
            "SELECT 1 FROM topic_messages WHERE message_id = ?",
            (message_id,),
        ) is None:
            raise TopicMessageNotFoundError(message_id)
        rows = self.__store.fetchall(
            "SELECT delivery_id, message_id, subscriber_agent_id, created_at, "
            "acknowledged_at FROM topic_deliveries "
            "WHERE message_id = ? ORDER BY created_at, delivery_id",
            (message_id,),
        )
        return [
            TopicDelivery(
                delivery_id=row["delivery_id"],
                message_id=row["message_id"],
                subscriber_agent_id=row["subscriber_agent_id"],
                created_at=row["created_at"],
                acknowledged_at=row["acknowledged_at"],
            )
            for row in rows
        ]

    def acknowledge_topic_delivery(
        self,
        *,
        command_id: str,
        delivery_id: str,
        subscriber_agent_id: str,
    ) -> CommandReceipt:
        payload = {"subscriber_agent_id": subscriber_agent_id}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            row = connection.execute(
                "SELECT delivery.message_id, delivery.subscriber_agent_id, "
                "delivery.acknowledged_at, message.topic_id, message.published_at, "
                "topic.ttl_seconds "
                "FROM topic_deliveries AS delivery "
                "JOIN topic_messages AS message ON message.message_id = delivery.message_id "
                "JOIN topics AS topic ON topic.topic_id = message.topic_id "
                "WHERE delivery.delivery_id = ?",
                (delivery_id,),
            ).fetchone()
            if row is None:
                raise TopicDeliveryNotFoundError(delivery_id)
            if row["subscriber_agent_id"] != subscriber_agent_id:
                raise TopicDeliveryOwnershipError(
                    f"delivery {delivery_id} belongs to {row['subscriber_agent_id']}, "
                    f"not {subscriber_agent_id}"
                )
            if row["acknowledged_at"] is not None:
                return {
                    "delivery_id": delivery_id,
                    "message_id": row["message_id"],
                    "subscriber_agent_id": subscriber_agent_id,
                    "acknowledged_at": row["acknowledged_at"],
                    "already_acknowledged": True,
                }

            now = _utc_now()
            ttl_seconds = (
                None if row["ttl_seconds"] is None else float(row["ttl_seconds"])
            )
            if _elapsed_limit_reached(
                baseline_at=row["published_at"],
                seconds=ttl_seconds,
                now=now,
            ):
                raise TopicDeliveryExpiredError(
                    f"delivery {delivery_id} expired under Topic TTL"
                )

            connection.execute(
                "UPDATE topic_deliveries SET acknowledged_at = ? WHERE delivery_id = ?",
                (now, delivery_id),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="topic.delivery.acknowledged",
                aggregate_type="topic",
                aggregate_id=row["topic_id"],
                payload={
                    "delivery_id": delivery_id,
                    "message_id": row["message_id"],
                    "subscriber_agent_id": subscriber_agent_id,
                    "acknowledged_at": now,
                },
            )
            return {
                "delivery_id": delivery_id,
                "message_id": row["message_id"],
                "subscriber_agent_id": subscriber_agent_id,
                "acknowledged_at": now,
                "already_acknowledged": False,
            }

        return self._execute_command(
            command_id=command_id,
            kind="topic.delivery.acknowledge",
            target_id=delivery_id,
            payload=payload,
            effect=effect,
        )

    def list_pending_topic_deliveries(
        self,
        subscriber_agent_id: str,
    ) -> list[TopicDelivery]:
        if self.__store.fetchone(
            "SELECT 1 FROM agents WHERE agent_id = ?",
            (subscriber_agent_id,),
        ) is None:
            raise AgentNotFoundError(subscriber_agent_id)
        rows = self.__store.fetchall(
            "SELECT delivery.delivery_id, delivery.message_id, "
            "delivery.subscriber_agent_id, delivery.created_at, "
            "delivery.acknowledged_at, message.published_at, topic.ttl_seconds "
            "FROM topic_deliveries AS delivery "
            "JOIN topic_messages AS message ON message.message_id = delivery.message_id "
            "JOIN topics AS topic ON topic.topic_id = message.topic_id "
            "WHERE delivery.subscriber_agent_id = ? "
            "AND delivery.acknowledged_at IS NULL "
            "ORDER BY delivery.created_at, delivery.delivery_id",
            (subscriber_agent_id,),
        )
        now = _utc_now()
        pending: list[TopicDelivery] = []
        for row in rows:
            ttl_seconds = (
                None if row["ttl_seconds"] is None else float(row["ttl_seconds"])
            )
            if _elapsed_limit_reached(
                baseline_at=row["published_at"],
                seconds=ttl_seconds,
                now=now,
            ):
                continue
            pending.append(
                TopicDelivery(
                    delivery_id=row["delivery_id"],
                    message_id=row["message_id"],
                    subscriber_agent_id=row["subscriber_agent_id"],
                    created_at=row["created_at"],
                    acknowledged_at=row["acknowledged_at"],
                )
            )
        return pending

    # ------------------------------------------------------------------
    # ActionTask lifecycle
    # ------------------------------------------------------------------

    def create_task(
        self,
        *,
        command_id: str,
        agent_id: str,
        title: str,
        goal_id: str | None = None,
    ) -> CommandReceipt:
        payload = {"agent_id": agent_id, "title": title, "goal_id": goal_id}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            agent_row = connection.execute(
                "SELECT state FROM agents WHERE agent_id = ?", (agent_id,)
            ).fetchone()
            if agent_row is None:
                raise AgentNotFoundError(agent_id)
            if AgentState(agent_row["state"]) is not AgentState.ACTIVE:
                raise InvalidTransitionError(
                    f"cannot create task for {agent_id}: agent is not active"
                )
            if goal_id is not None:
                goal_row = connection.execute(
                    "SELECT 1 FROM goals WHERE goal_id = ?",
                    (goal_id,),
                ).fetchone()
                if goal_row is None:
                    raise GoalNotFoundError(goal_id)
            task_id = f"task_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO tasks(task_id, agent_id, goal_id, title, state, result_json, "
                "evidence_observation_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, NULL, NULL, ?, ?)",
                (
                    task_id,
                    agent_id,
                    goal_id,
                    title,
                    TaskState.PENDING.value,
                    now,
                    now,
                ),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.created",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "agent_id": agent_id,
                    "goal_id": goal_id,
                    "title": title,
                    "state": TaskState.PENDING.value,
                },
            )
            return {
                "task_id": task_id,
                "state": TaskState.PENDING.value,
                "goal_id": goal_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.create",
            target_id="task:new",
            payload=payload,
            effect=effect,
        )

    def provision_task(
        self,
        *,
        command_id: str,
        goal_id: str,
        title: str,
        worktree_locator: str,
        agent_id: str | None = None,
    ) -> CommandReceipt:
        normalized_title = title.strip()
        if not normalized_title:
            raise ValueError("task title must be non-empty")

        normalized_locator = _normalized_absolute_worktree_locator(worktree_locator)
        if normalized_locator is None:
            raise ResourceConflictError(
                f"worktree locator {worktree_locator!r} must be absolute "
                "for exclusive ownership"
            )
        requested_identity = _canonical_worktree_identity(normalized_locator)
        if requested_identity is None:
            raise RuntimeInvariantError(
                f"absolute worktree locator {normalized_locator!r} has no canonical identity"
            )

        normalized_agent_id: str | None
        if agent_id is None:
            normalized_agent_id = None
        else:
            normalized_agent_id = agent_id.strip()
            if not normalized_agent_id:
                raise ValueError("agent_id must be non-empty when supplied")

        payload = {
            "goal_id": goal_id,
            "title": normalized_title,
            "worktree_locator": normalized_locator,
            "agent_id": normalized_agent_id,
        }

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            goal = connection.execute(
                "SELECT 1 FROM goals WHERE goal_id = ?",
                (goal_id,),
            ).fetchone()
            if goal is None:
                raise GoalNotFoundError(goal_id)

            default_agent_created = False
            selected_agent_id: str
            if normalized_agent_id is not None:
                selected_agent = connection.execute(
                    "SELECT state FROM agents WHERE agent_id = ?",
                    (normalized_agent_id,),
                ).fetchone()
                if selected_agent is None:
                    raise AgentNotFoundError(normalized_agent_id)
                try:
                    selected_state = AgentState(selected_agent["state"])
                except ValueError as error:
                    raise RuntimeInvariantError(
                        f"agent {normalized_agent_id} has unknown state "
                        f"{selected_agent['state']!r}"
                    ) from error
                if selected_state is not AgentState.ACTIVE:
                    raise InvalidTransitionError(
                        f"cannot provision task with {normalized_agent_id}: "
                        "agent is not active"
                    )
                selected_agent_id = normalized_agent_id
            else:
                agent_rows = connection.execute(
                    "SELECT agent_id, state FROM agents ORDER BY created_at, agent_id"
                ).fetchall()
                if not agent_rows:
                    selected_agent_id = f"agent_{uuid4().hex}"
                    default_agent_created = True
                else:
                    active_agent_ids: list[str] = []
                    for agent_row in agent_rows:
                        try:
                            state = AgentState(agent_row["state"])
                        except ValueError as error:
                            raise RuntimeInvariantError(
                                f"agent {agent_row['agent_id']} has unknown state "
                                f"{agent_row['state']!r}"
                            ) from error
                        if state is AgentState.ACTIVE:
                            active_agent_ids.append(agent_row["agent_id"])

                    if not active_agent_ids:
                        raise AgentSelectionRequiredError(
                            "no active Agent available; explicit selection required"
                        )
                    if len(active_agent_ids) > 1:
                        raise AgentSelectionRequiredError(
                            "multiple active Agents available; explicit selection required"
                        )
                    selected_agent_id = active_agent_ids[0]

            active_worktrees = connection.execute(
                "SELECT claim.claim_id, claim.resource_id, claim.owner_task_id, "
                "resource.locator "
                "FROM resource_claims AS claim "
                "JOIN resources AS resource ON resource.resource_id = claim.resource_id "
                "WHERE claim.released_at IS NULL AND resource.kind = 'worktree' "
                "ORDER BY claim.acquired_at, claim.claim_id"
            ).fetchall()
            for active_worktree in active_worktrees:
                active_identity = _canonical_worktree_identity(active_worktree["locator"])
                if active_identity is None:
                    raise ResourceConflictError(
                        f"active worktree {active_worktree['resource_id']} has relative "
                        "locator; physical ownership identity cannot be proven"
                    )
                if active_identity == requested_identity:
                    raise ResourceConflictError(
                        f"physical worktree {normalized_locator!r} is already claimed "
                        f"by {active_worktree['owner_task_id']} via "
                        f"{active_worktree['resource_id']}"
                    )

            resource_rows = connection.execute(
                "SELECT resource_id, locator FROM resources "
                "WHERE kind = 'worktree' ORDER BY created_at, resource_id"
            ).fetchall()
            selected_resource_id: str | None = None
            selected_resource_locator: str | None = None
            for resource_row in resource_rows:
                resource_identity = _canonical_worktree_identity(resource_row["locator"])
                if resource_identity is None:
                    continue
                if resource_identity == requested_identity:
                    selected_resource_id = resource_row["resource_id"]
                    selected_resource_locator = resource_row["locator"]
                    break

            resource_created = selected_resource_id is None
            if resource_created:
                selected_resource_id = f"resource_{uuid4().hex}"
                selected_resource_locator = normalized_locator

            assert selected_resource_id is not None
            assert selected_resource_locator is not None

            now = _utc_now()
            if default_agent_created:
                connection.execute(
                    "INSERT INTO agents(agent_id, name, state, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        selected_agent_id,
                        "Local Agent",
                        AgentState.CREATED.value,
                        now,
                        now,
                    ),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="agent.created",
                    aggregate_type="agent",
                    aggregate_id=selected_agent_id,
                    payload={
                        "name": "Local Agent",
                        "state": AgentState.CREATED.value,
                    },
                )
                connection.execute(
                    "UPDATE agents SET state = ?, updated_at = ? WHERE agent_id = ?",
                    (AgentState.CONFIGURED.value, now, selected_agent_id),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="agent.configured",
                    aggregate_type="agent",
                    aggregate_id=selected_agent_id,
                    payload={
                        "from": AgentState.CREATED.value,
                        "to": AgentState.CONFIGURED.value,
                    },
                )
                connection.execute(
                    "UPDATE agents SET state = ?, updated_at = ? WHERE agent_id = ?",
                    (AgentState.ACTIVE.value, now, selected_agent_id),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="agent.activated",
                    aggregate_type="agent",
                    aggregate_id=selected_agent_id,
                    payload={
                        "from": AgentState.CONFIGURED.value,
                        "to": AgentState.ACTIVE.value,
                    },
                )

            task_id = f"task_{uuid4().hex}"
            connection.execute(
                "INSERT INTO tasks(task_id, agent_id, goal_id, title, state, "
                "incarnation_id, result_json, evidence_observation_id, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, NULL, NULL, NULL, ?, ?)",
                (
                    task_id,
                    selected_agent_id,
                    goal_id,
                    normalized_title,
                    TaskState.PENDING.value,
                    now,
                    now,
                ),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.created",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "agent_id": selected_agent_id,
                    "goal_id": goal_id,
                    "title": normalized_title,
                    "state": TaskState.PENDING.value,
                },
            )

            if resource_created:
                connection.execute(
                    "INSERT INTO resources(resource_id, kind, locator, created_at) "
                    "VALUES (?, 'worktree', ?, ?)",
                    (selected_resource_id, selected_resource_locator, now),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="resource.created",
                    aggregate_type="resource",
                    aggregate_id=selected_resource_id,
                    payload={
                        "kind": "worktree",
                        "locator": selected_resource_locator,
                    },
                )

            generation = int(
                connection.execute(
                    "SELECT COALESCE(MAX(generation), 0) + 1 FROM resource_claims "
                    "WHERE resource_id = ?",
                    (selected_resource_id,),
                ).fetchone()[0]
            )
            claim_id = f"claim_{uuid4().hex}"
            try:
                connection.execute(
                    "INSERT INTO resource_claims("
                    "claim_id, resource_id, owner_task_id, generation, acquired_at, released_at"
                    ") VALUES (?, ?, ?, ?, ?, NULL)",
                    (
                        claim_id,
                        selected_resource_id,
                        task_id,
                        generation,
                        now,
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise ResourceConflictError(
                    f"resource {selected_resource_id} acquired concurrently"
                ) from error

            self._append_event(
                connection,
                command_id=command_id,
                event_type="resource.claim.acquired",
                aggregate_type="resource",
                aggregate_id=selected_resource_id,
                payload={
                    "claim_id": claim_id,
                    "owner_task_id": task_id,
                    "generation": generation,
                },
            )

            return {
                "task_id": task_id,
                "goal_id": goal_id,
                "agent_id": selected_agent_id,
                "resource_id": selected_resource_id,
                "claim_id": claim_id,
                "state": TaskState.PENDING.value,
                "worktree_locator": selected_resource_locator,
                "default_agent_created": default_agent_created,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.provision",
            target_id="task:new",
            payload=payload,
            effect=effect,
        )

    def start_task(self, *, command_id: str, task_id: str) -> CommandReceipt:
        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            row = connection.execute(
                "SELECT task.state AS task_state, agents.state AS agent_state "
                "FROM tasks AS task JOIN agents ON agents.agent_id = task.agent_id "
                "WHERE task.task_id = ?",
                (task_id,),
            ).fetchone()
            if row is None:
                raise TaskNotFoundError(task_id)
            state = TaskState(row["task_state"])
            if state is not TaskState.PENDING:
                raise InvalidTransitionError(
                    f"cannot start {task_id}: task state is {state.value}"
                )
            if AgentState(row["agent_state"]) is not AgentState.ACTIVE:
                raise InvalidTransitionError(
                    f"cannot start {task_id}: assigned agent is not active"
                )
            worktree_claims = connection.execute(
                "SELECT claim.claim_id, claim.resource_id "
                "FROM resource_claims AS claim "
                "JOIN resources AS resource ON resource.resource_id = claim.resource_id "
                "WHERE claim.owner_task_id = ? AND claim.released_at IS NULL "
                "AND resource.kind = 'worktree' "
                "ORDER BY claim.acquired_at, claim.claim_id LIMIT 2",
                (task_id,),
            ).fetchall()
            if not worktree_claims:
                raise ResourceClaimRequiredError(
                    f"cannot start {task_id}: no active worktree resource claim"
                )
            if len(worktree_claims) != 1:
                raise RuntimeInvariantError(
                    f"cannot start {task_id}: multiple active worktree claims"
                )
            incarnation_id = f"inc_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "UPDATE tasks SET state = ?, incarnation_id = ?, updated_at = ? WHERE task_id = ?",
                (TaskState.RUNNING.value, incarnation_id, now, task_id),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.started",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "from": state.value,
                    "to": TaskState.RUNNING.value,
                    "incarnation_id": incarnation_id,
                },
            )
            return {
                "task_id": task_id,
                "state": TaskState.RUNNING.value,
                "incarnation_id": incarnation_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.start",
            target_id=task_id,
            payload={},
            effect=effect,
        )

    def abandon_pending_task(
        self,
        *,
        command_id: str,
        task_id: str,
    ) -> CommandReceipt:
        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task_row = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if task_row is None:
                raise TaskNotFoundError(task_id)

            state = TaskState(task_row["state"])
            if state is not TaskState.PENDING:
                raise InvalidTransitionError(
                    f"cannot abandon {task_id}: task state is {state.value}"
                )
            if task_row["incarnation_id"] is not None:
                raise RuntimeInvariantError(
                    f"pending task {task_id} unexpectedly has an execution incarnation"
                )

            active_lease = connection.execute(
                "SELECT lease_id FROM liveliness_leases "
                "WHERE task_id = ? AND released_at IS NULL LIMIT 1",
                (task_id,),
            ).fetchone()
            if active_lease is not None:
                raise RuntimeInvariantError(
                    f"pending task {task_id} has active liveliness lease "
                    f"{active_lease['lease_id']}"
                )

            now = _utc_now()
            connection.execute(
                "UPDATE tasks SET state = ?, updated_at = ? WHERE task_id = ?",
                (TaskState.CANCELLED.value, now, task_id),
            )

            active_claims = connection.execute(
                "SELECT claim_id, resource_id FROM resource_claims "
                "WHERE owner_task_id = ? AND released_at IS NULL ORDER BY acquired_at",
                (task_id,),
            ).fetchall()
            for claim in active_claims:
                connection.execute(
                    "UPDATE resource_claims SET released_at = ? WHERE claim_id = ?",
                    (now, claim["claim_id"]),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="resource.claim.released",
                    aggregate_type="resource",
                    aggregate_id=claim["resource_id"],
                    payload={
                        "claim_id": claim["claim_id"],
                        "owner_task_id": task_id,
                    },
                )

            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.cancelled",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "from": state.value,
                    "to": TaskState.CANCELLED.value,
                    "reason": "abandoned_before_execution",
                },
            )
            return {
                "task_id": task_id,
                "state": TaskState.CANCELLED.value,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.abandon.pending",
            target_id=task_id,
            payload={},
            effect=effect,
        )

    def request_task_cancellation(
        self,
        *,
        command_id: str,
        task_id: str,
    ) -> CommandReceipt:
        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            row = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if row is None:
                raise TaskNotFoundError(task_id)
            state = TaskState(row["state"])
            if state is not TaskState.RUNNING:
                raise InvalidTransitionError(
                    f"cannot request cancellation for {task_id}: task state is {state.value}"
                )
            incarnation_id = row["incarnation_id"]
            if not isinstance(incarnation_id, str) or not incarnation_id:
                raise RuntimeInvariantError(
                    f"running task {task_id} has no durable incarnation_id"
                )

            now = _utc_now()
            connection.execute(
                "UPDATE tasks SET state = ?, updated_at = ? WHERE task_id = ?",
                (TaskState.CANCELLING.value, now, task_id),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.cancellation.requested",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "from": state.value,
                    "to": TaskState.CANCELLING.value,
                    "incarnation_id": incarnation_id,
                },
            )
            return {
                "task_id": task_id,
                "state": TaskState.CANCELLING.value,
                "incarnation_id": incarnation_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.cancel.request",
            target_id=task_id,
            payload={},
            effect=effect,
        )

    def reconcile_stranded_task(
        self,
        *,
        command_id: str,
        task_id: str,
        incarnation_id: str,
        external_effect_quiescent: bool,
        reason: str,
    ) -> CommandReceipt:
        if external_effect_quiescent is not True:
            raise ValueError("external_effect_quiescent must be true")
        if not isinstance(incarnation_id, str) or not incarnation_id:
            raise ValueError("incarnation_id must be a non-empty string")
        normalized_reason = reason.strip()
        if not normalized_reason:
            raise ValueError("reason must be non-empty")

        payload = {
            "incarnation_id": incarnation_id,
            "external_effect_quiescent": True,
            "reason": normalized_reason,
        }

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task_row = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if task_row is None:
                raise TaskNotFoundError(task_id)

            state = TaskState(task_row["state"])
            if state not in {TaskState.RUNNING, TaskState.CANCELLING}:
                raise InvalidTransitionError(
                    f"cannot reconcile {task_id}: task state is {state.value}"
                )

            current_incarnation_id = task_row["incarnation_id"]
            if current_incarnation_id != incarnation_id:
                raise EvidenceError(
                    f"reconciliation execution {incarnation_id!r} does not match active "
                    f"execution {current_incarnation_id!r} for task {task_id}"
                )

            next_state = (
                TaskState.FAILED
                if state is TaskState.RUNNING
                else TaskState.CANCELLED
            )
            observation_id = f"obs_{uuid4().hex}"
            now = _utc_now()
            observation_value = {
                "external_effect_quiescent": True,
                "reason": normalized_reason,
            }
            connection.execute(
                "INSERT INTO observations("
                "observation_id, classification, source, kind, subject_id, incarnation_id, "
                "value_json, observed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    observation_id,
                    ObservationClass.REPORTED.value,
                    "operator",
                    "operator.external_effect_quiescent",
                    task_id,
                    incarnation_id,
                    _canonical_json(observation_value),
                    now,
                ),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="observation.recorded",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "observation_id": observation_id,
                    "classification": ObservationClass.REPORTED.value,
                    "source": "operator",
                    "kind": "operator.external_effect_quiescent",
                    "incarnation_id": incarnation_id,
                },
            )

            connection.execute(
                "UPDATE tasks SET state = ?, evidence_observation_id = ?, updated_at = ? "
                "WHERE task_id = ?",
                (next_state.value, observation_id, now, task_id),
            )

            active_claims = connection.execute(
                "SELECT claim_id, resource_id FROM resource_claims "
                "WHERE owner_task_id = ? AND released_at IS NULL ORDER BY acquired_at",
                (task_id,),
            ).fetchall()
            for claim in active_claims:
                connection.execute(
                    "UPDATE resource_claims SET released_at = ? WHERE claim_id = ?",
                    (now, claim["claim_id"]),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="resource.claim.released",
                    aggregate_type="resource",
                    aggregate_id=claim["resource_id"],
                    payload={
                        "claim_id": claim["claim_id"],
                        "owner_task_id": task_id,
                    },
                )

            self._release_task_liveliness_leases(
                connection,
                command_id=command_id,
                task_id=task_id,
                released_at=now,
            )

            terminal_event = (
                "task.failed"
                if next_state is TaskState.FAILED
                else "task.cancelled"
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type=terminal_event,
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "from": state.value,
                    "to": next_state.value,
                    "evidence_observation_id": observation_id,
                    "reason": "operator_reconciliation",
                },
            )
            return {
                "task_id": task_id,
                "state": next_state.value,
                "incarnation_id": incarnation_id,
                "evidence_observation_id": observation_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.reconcile.stranded",
            target_id=task_id,
            payload=payload,
            effect=effect,
        )

    def record_task_feedback(
        self,
        *,
        command_id: str,
        task_id: str,
        incarnation_id: str,
        message: str,
        payload: dict[str, Any],
    ) -> CommandReceipt:
        command_payload = {
            "incarnation_id": incarnation_id,
            "message": message,
            "payload": payload,
        }

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task_row = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if task_row is None:
                raise TaskNotFoundError(task_id)
            state = TaskState(task_row["state"])
            if state is not TaskState.RUNNING:
                raise InvalidTransitionError(
                    f"cannot record feedback for {task_id}: task state is {state.value}"
                )
            if task_row["incarnation_id"] != incarnation_id:
                raise EvidenceError(
                    f"feedback execution {incarnation_id} does not match active execution "
                    f"{task_row['incarnation_id']} for task {task_id}"
                )
            sequence = int(
                connection.execute(
                    "SELECT COALESCE(MAX(sequence), 0) + 1 FROM task_feedback WHERE task_id = ?",
                    (task_id,),
                ).fetchone()[0]
            )
            feedback_id = f"feedback_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO task_feedback(feedback_id, task_id, sequence, message, "
                "payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (feedback_id, task_id, sequence, message, _canonical_json(payload), now),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.feedback.recorded",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "feedback_id": feedback_id,
                    "sequence": sequence,
                    "message": message,
                    "incarnation_id": incarnation_id,
                },
            )
            return {
                "feedback_id": feedback_id,
                "task_id": task_id,
                "sequence": sequence,
                "incarnation_id": incarnation_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.feedback.record",
            target_id=task_id,
            payload=command_payload,
            effect=effect,
        )

    def succeed_task(
        self,
        *,
        command_id: str,
        task_id: str,
        evidence_observation_id: str,
    ) -> CommandReceipt:
        payload = {"evidence_observation_id": evidence_observation_id}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task_row = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if task_row is None:
                raise TaskNotFoundError(task_id)
            state = TaskState(task_row["state"])
            if state is not TaskState.RUNNING:
                raise InvalidTransitionError(
                    f"cannot succeed {task_id}: task state is {state.value}"
                )
            observation = connection.execute(
                "SELECT classification, source, kind, subject_id, incarnation_id, value_json "
                "FROM observations WHERE observation_id = ?",
                (evidence_observation_id,),
            ).fetchone()
            if observation is None:
                raise ObservationNotFoundError(evidence_observation_id)
            if (
                observation["classification"] != ObservationClass.OBSERVED.value
                or observation["source"] != "agent-adapter"
                or observation["subject_id"] != task_id
                or observation["incarnation_id"] != task_row["incarnation_id"]
                or observation["kind"] != "adapter.result"
            ):
                raise EvidenceError(
                    f"observation {evidence_observation_id} is not admissible completion evidence "
                    f"for task {task_id}"
                )

            result = json.loads(observation["value_json"])
            now = _utc_now()
            connection.execute(
                "UPDATE tasks SET state = ?, result_json = ?, evidence_observation_id = ?, "
                "updated_at = ? WHERE task_id = ?",
                (
                    TaskState.SUCCEEDED.value,
                    _canonical_json(result),
                    evidence_observation_id,
                    now,
                    task_id,
                ),
            )

            active_claims = connection.execute(
                "SELECT claim_id, resource_id FROM resource_claims "
                "WHERE owner_task_id = ? AND released_at IS NULL ORDER BY acquired_at",
                (task_id,),
            ).fetchall()
            for claim in active_claims:
                connection.execute(
                    "UPDATE resource_claims SET released_at = ? WHERE claim_id = ?",
                    (now, claim["claim_id"]),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="resource.claim.released",
                    aggregate_type="resource",
                    aggregate_id=claim["resource_id"],
                    payload={
                        "claim_id": claim["claim_id"],
                        "owner_task_id": task_id,
                    },
                )

            self._release_task_liveliness_leases(
                connection,
                command_id=command_id,
                task_id=task_id,
                released_at=now,
            )

            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.succeeded",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "from": state.value,
                    "to": TaskState.SUCCEEDED.value,
                    "evidence_observation_id": evidence_observation_id,
                },
            )
            return {
                "task_id": task_id,
                "state": TaskState.SUCCEEDED.value,
                "result": result,
                "evidence_observation_id": evidence_observation_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.succeed",
            target_id=task_id,
            payload=payload,
            effect=effect,
        )

    def cancel_task(
        self,
        *,
        command_id: str,
        task_id: str,
        evidence_observation_id: str,
    ) -> CommandReceipt:
        payload = {"evidence_observation_id": evidence_observation_id}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task_row = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if task_row is None:
                raise TaskNotFoundError(task_id)
            state = TaskState(task_row["state"])
            if state is not TaskState.CANCELLING:
                raise InvalidTransitionError(
                    f"cannot cancel {task_id}: task state is {state.value}"
                )

            observation = connection.execute(
                "SELECT classification, source, kind, subject_id, incarnation_id "
                "FROM observations WHERE observation_id = ?",
                (evidence_observation_id,),
            ).fetchone()
            if observation is None:
                raise ObservationNotFoundError(evidence_observation_id)
            if (
                observation["classification"] != ObservationClass.OBSERVED.value
                or observation["source"] != "agent-adapter"
                or observation["kind"] != "adapter.cancelled"
                or observation["subject_id"] != task_id
                or observation["incarnation_id"] != task_row["incarnation_id"]
            ):
                raise EvidenceError(
                    f"observation {evidence_observation_id} is not admissible cancellation "
                    f"evidence for task {task_id}"
                )

            now = _utc_now()
            connection.execute(
                "UPDATE tasks SET state = ?, evidence_observation_id = ?, updated_at = ? "
                "WHERE task_id = ?",
                (
                    TaskState.CANCELLED.value,
                    evidence_observation_id,
                    now,
                    task_id,
                ),
            )

            active_claims = connection.execute(
                "SELECT claim_id, resource_id FROM resource_claims "
                "WHERE owner_task_id = ? AND released_at IS NULL ORDER BY acquired_at",
                (task_id,),
            ).fetchall()
            for claim in active_claims:
                connection.execute(
                    "UPDATE resource_claims SET released_at = ? WHERE claim_id = ?",
                    (now, claim["claim_id"]),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="resource.claim.released",
                    aggregate_type="resource",
                    aggregate_id=claim["resource_id"],
                    payload={
                        "claim_id": claim["claim_id"],
                        "owner_task_id": task_id,
                    },
                )

            self._release_task_liveliness_leases(
                connection,
                command_id=command_id,
                task_id=task_id,
                released_at=now,
            )

            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.cancelled",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "from": state.value,
                    "to": TaskState.CANCELLED.value,
                    "evidence_observation_id": evidence_observation_id,
                },
            )
            return {
                "task_id": task_id,
                "state": TaskState.CANCELLED.value,
                "evidence_observation_id": evidence_observation_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.cancel",
            target_id=task_id,
            payload=payload,
            effect=effect,
        )

    def fail_task(
        self,
        *,
        command_id: str,
        task_id: str,
        evidence_observation_id: str,
    ) -> CommandReceipt:
        payload = {"evidence_observation_id": evidence_observation_id}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task_row = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if task_row is None:
                raise TaskNotFoundError(task_id)
            state = TaskState(task_row["state"])
            if state is not TaskState.RUNNING:
                raise InvalidTransitionError(
                    f"cannot fail {task_id}: task state is {state.value}"
                )

            observation = connection.execute(
                "SELECT classification, source, kind, subject_id, incarnation_id, value_json "
                "FROM observations WHERE observation_id = ?",
                (evidence_observation_id,),
            ).fetchone()
            if observation is None:
                raise ObservationNotFoundError(evidence_observation_id)
            value = json.loads(observation["value_json"])
            binding_matches = (
                observation["classification"] == ObservationClass.OBSERVED.value
                and observation["source"] == "agent-adapter"
                and observation["subject_id"] == task_id
                and observation["incarnation_id"] == task_row["incarnation_id"]
            )
            kind = observation["kind"]
            if kind == "adapter.lost":
                admissible = binding_matches and value.get("lost") is True
                failure_reason = "adapter_lost"
            elif kind == "adapter.start_rejected":
                reason = value.get("reason")
                admissible = (
                    binding_matches
                    and value.get("rejected") is True
                    and value.get("external_effect_started") is False
                    and isinstance(reason, str)
                    and bool(reason.strip())
                )
                failure_reason = "adapter_start_rejected"
            else:
                admissible = False
                failure_reason = "inadmissible"

            if not admissible:
                raise EvidenceError(
                    f"observation {evidence_observation_id} is not admissible failure evidence "
                    f"for task {task_id}"
                )

            now = _utc_now()
            connection.execute(
                "UPDATE tasks SET state = ?, evidence_observation_id = ?, updated_at = ? "
                "WHERE task_id = ?",
                (
                    TaskState.FAILED.value,
                    evidence_observation_id,
                    now,
                    task_id,
                ),
            )

            active_claims = connection.execute(
                "SELECT claim_id, resource_id FROM resource_claims "
                "WHERE owner_task_id = ? AND released_at IS NULL ORDER BY acquired_at",
                (task_id,),
            ).fetchall()
            for claim in active_claims:
                connection.execute(
                    "UPDATE resource_claims SET released_at = ? WHERE claim_id = ?",
                    (now, claim["claim_id"]),
                )
                self._append_event(
                    connection,
                    command_id=command_id,
                    event_type="resource.claim.released",
                    aggregate_type="resource",
                    aggregate_id=claim["resource_id"],
                    payload={
                        "claim_id": claim["claim_id"],
                        "owner_task_id": task_id,
                    },
                )

            self._release_task_liveliness_leases(
                connection,
                command_id=command_id,
                task_id=task_id,
                released_at=now,
            )

            self._append_event(
                connection,
                command_id=command_id,
                event_type="task.failed",
                aggregate_type="task",
                aggregate_id=task_id,
                payload={
                    "from": state.value,
                    "to": TaskState.FAILED.value,
                    "evidence_observation_id": evidence_observation_id,
                    "reason": failure_reason,
                },
            )
            return {
                "task_id": task_id,
                "state": TaskState.FAILED.value,
                "evidence_observation_id": evidence_observation_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="task.fail",
            target_id=task_id,
            payload=payload,
            effect=effect,
        )

    def list_goal_tasks(self, goal_id: str) -> list[ActionTask]:
        self.get_goal(goal_id)
        rows = self.__store.fetchall(
            "SELECT task_id FROM tasks WHERE goal_id = ? ORDER BY created_at, task_id",
            (goal_id,),
        )
        return [self.get_task(row["task_id"]) for row in rows]

    def get_task(self, task_id: str) -> ActionTask:
        row = self.__store.fetchone(
            "SELECT task_id, agent_id, goal_id, title, state, incarnation_id, result_json, "
            "evidence_observation_id, created_at, updated_at FROM tasks WHERE task_id = ?",
            (task_id,),
        )
        if row is None:
            raise TaskNotFoundError(task_id)
        try:
            state = TaskState(row["state"])
        except ValueError as error:
            raise RuntimeInvariantError(
                f"task {task_id} has unknown state {row['state']!r}"
            ) from error
        return ActionTask(
            task_id=row["task_id"],
            agent_id=row["agent_id"],
            title=row["title"],
            state=state,
            incarnation_id=row["incarnation_id"],
            result=json.loads(row["result_json"]) if row["result_json"] is not None else None,
            evidence_observation_id=row["evidence_observation_id"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            goal_id=row["goal_id"],
        )

    def list_tasks(self) -> list[ActionTask]:
        rows = self.__store.fetchall(
            "SELECT task_id FROM tasks ORDER BY created_at, task_id"
        )
        return [self.get_task(row["task_id"]) for row in rows]

    def list_task_feedback(self, task_id: str) -> list[TaskFeedback]:
        self.get_task(task_id)
        rows = self.__store.fetchall(
            "SELECT feedback_id, task_id, sequence, message, payload_json, created_at "
            "FROM task_feedback WHERE task_id = ? ORDER BY sequence",
            (task_id,),
        )
        return [
            TaskFeedback(
                feedback_id=row["feedback_id"],
                task_id=row["task_id"],
                sequence=int(row["sequence"]),
                message=row["message"],
                payload=json.loads(row["payload_json"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def get_task_evidence(self, task_id: str) -> Observation | None:
        task = self.get_task(task_id)
        if task.evidence_observation_id is None:
            return None

        evidence = self.get_observation(task.evidence_observation_id)
        if evidence.subject_id != task.task_id:
            raise RuntimeInvariantError(
                f"task {task_id} evidence {evidence.observation_id} belongs to "
                f"{evidence.subject_id}"
            )
        if evidence.incarnation_id != task.incarnation_id:
            raise RuntimeInvariantError(
                f"task {task_id} evidence {evidence.observation_id} incarnation "
                f"{evidence.incarnation_id!r} does not match task incarnation "
                f"{task.incarnation_id!r}"
            )
        return evidence

    # ------------------------------------------------------------------
    # Resources and exclusive claims
    # ------------------------------------------------------------------

    def list_known_worktrees(self) -> list[KnownWorktree]:
        rows = self.__store.fetchall(
            "SELECT resource.resource_id, resource.locator, resource.created_at, "
            "COALESCE(MAX(claim.acquired_at), resource.created_at) AS last_used_at, "
            "MAX(CASE WHEN claim.released_at IS NULL THEN claim.owner_task_id END) "
            "AS active_task_id "
            "FROM resources AS resource "
            "LEFT JOIN resource_claims AS claim "
            "ON claim.resource_id = resource.resource_id "
            "WHERE resource.kind = 'worktree' "
            "GROUP BY resource.resource_id, resource.locator, resource.created_at "
            "ORDER BY last_used_at DESC, resource.resource_id DESC"
        )

        known: list[KnownWorktree] = []
        for row in rows:
            normalized = _normalized_absolute_worktree_locator(row["locator"])
            if normalized is None:
                continue
            known.append(
                KnownWorktree(
                    resource_id=row["resource_id"],
                    locator=normalized,
                    created_at=row["created_at"],
                    last_used_at=row["last_used_at"],
                    active_task_id=row["active_task_id"],
                )
            )
        return known

    def create_resource(
        self,
        *,
        command_id: str,
        kind: str,
        locator: str,
    ) -> CommandReceipt:
        payload = {"kind": kind, "locator": locator}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            resource_id = f"resource_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO resources(resource_id, kind, locator, created_at) VALUES (?, ?, ?, ?)",
                (resource_id, kind, locator, now),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="resource.created",
                aggregate_type="resource",
                aggregate_id=resource_id,
                payload={"kind": kind, "locator": locator},
            )
            return {"resource_id": resource_id, "kind": kind, "locator": locator}

        return self._execute_command(
            command_id=command_id,
            kind="resource.create",
            target_id="resource:new",
            payload=payload,
            effect=effect,
        )

    def claim_resource(
        self,
        *,
        command_id: str,
        resource_id: str,
        owner_task_id: str,
    ) -> CommandReceipt:
        payload = {"owner_task_id": owner_task_id}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            resource = connection.execute(
                "SELECT resource_id, kind, locator FROM resources WHERE resource_id = ?",
                (resource_id,),
            ).fetchone()
            if resource is None:
                raise ResourceNotFoundError(resource_id)
            task_row = connection.execute(
                "SELECT state FROM tasks WHERE task_id = ?", (owner_task_id,)
            ).fetchone()
            if task_row is None:
                raise TaskNotFoundError(owner_task_id)
            task_state = TaskState(task_row["state"])
            if task_state is not TaskState.PENDING:
                raise InvalidTransitionError(
                    f"cannot claim resource for {owner_task_id}: task state is {task_state.value}; "
                    "resource ownership must be established before execution"
                )
            if resource["kind"] == "worktree":
                existing_worktree = connection.execute(
                    "SELECT claim.claim_id, claim.resource_id "
                    "FROM resource_claims AS claim "
                    "JOIN resources AS existing_resource "
                    "ON existing_resource.resource_id = claim.resource_id "
                    "WHERE claim.owner_task_id = ? AND claim.released_at IS NULL "
                    "AND existing_resource.kind = 'worktree' LIMIT 1",
                    (owner_task_id,),
                ).fetchone()
                if existing_worktree is not None:
                    raise ResourceConflictError(
                        f"task {owner_task_id} already has active worktree "
                        f"{existing_worktree['resource_id']}"
                    )

                requested_identity = _canonical_worktree_identity(resource["locator"])
                if requested_identity is None:
                    raise ResourceConflictError(
                        f"worktree locator {resource['locator']!r} must be absolute "
                        "for exclusive ownership"
                    )
                active_worktrees = connection.execute(
                    "SELECT claim.claim_id, claim.resource_id, claim.owner_task_id, "
                    "existing_resource.locator "
                    "FROM resource_claims AS claim "
                    "JOIN resources AS existing_resource "
                    "ON existing_resource.resource_id = claim.resource_id "
                    "WHERE claim.released_at IS NULL "
                    "AND existing_resource.kind = 'worktree' "
                    "AND existing_resource.resource_id != ?",
                    (resource_id,),
                ).fetchall()
                for active_worktree in active_worktrees:
                    active_identity = _canonical_worktree_identity(
                        active_worktree["locator"]
                    )
                    if active_identity is None:
                        raise ResourceConflictError(
                            f"active worktree {active_worktree['resource_id']} has relative "
                            "locator; physical ownership identity cannot be proven"
                        )
                    if active_identity == requested_identity:
                        raise ResourceConflictError(
                            f"physical worktree {resource['locator']!r} is already claimed "
                            f"by {active_worktree['owner_task_id']} via "
                            f"{active_worktree['resource_id']}"
                        )

            active = connection.execute(
                "SELECT claim_id, owner_task_id FROM resource_claims "
                "WHERE resource_id = ? AND released_at IS NULL",
                (resource_id,),
            ).fetchone()
            if active is not None:
                raise ResourceConflictError(
                    f"resource {resource_id} is already claimed by {active['owner_task_id']}"
                )
            generation = int(
                connection.execute(
                    "SELECT COALESCE(MAX(generation), 0) + 1 FROM resource_claims "
                    "WHERE resource_id = ?",
                    (resource_id,),
                ).fetchone()[0]
            )
            claim_id = f"claim_{uuid4().hex}"
            now = _utc_now()
            try:
                connection.execute(
                    "INSERT INTO resource_claims(claim_id, resource_id, owner_task_id, generation, "
                    "acquired_at, released_at) VALUES (?, ?, ?, ?, ?, NULL)",
                    (claim_id, resource_id, owner_task_id, generation, now),
                )
            except sqlite3.IntegrityError as error:
                raise ResourceConflictError(
                    f"resource {resource_id} acquired concurrently"
                ) from error
            self._append_event(
                connection,
                command_id=command_id,
                event_type="resource.claim.acquired",
                aggregate_type="resource",
                aggregate_id=resource_id,
                payload={
                    "claim_id": claim_id,
                    "owner_task_id": owner_task_id,
                    "generation": generation,
                },
            )
            return {
                "claim_id": claim_id,
                "resource_id": resource_id,
                "owner_task_id": owner_task_id,
                "generation": generation,
            }

        return self._execute_command(
            command_id=command_id,
            kind="resource.claim",
            target_id=resource_id,
            payload=payload,
            effect=effect,
        )

    def get_task_worktree_binding(self, task_id: str) -> ResourceBinding:
        task = self.__store.fetchone(
            "SELECT task_id FROM tasks WHERE task_id = ?",
            (task_id,),
        )
        if task is None:
            raise TaskNotFoundError(task_id)

        rows = self.__store.fetchall(
            "SELECT claim.claim_id, claim.resource_id, claim.owner_task_id, "
            "claim.generation, claim.acquired_at, resource.kind, resource.locator "
            "FROM resource_claims AS claim "
            "JOIN resources AS resource ON resource.resource_id = claim.resource_id "
            "WHERE claim.owner_task_id = ? AND claim.released_at IS NULL "
            "AND resource.kind = 'worktree' "
            "ORDER BY claim.acquired_at, claim.claim_id LIMIT 2",
            (task_id,),
        )
        if not rows:
            raise ResourceClaimRequiredError(
                f"task {task_id} has no active worktree resource claim"
            )
        if len(rows) != 1:
            raise RuntimeInvariantError(
                f"task {task_id} has multiple active worktree resource claims"
            )
        row = rows[0]
        return ResourceBinding(
            claim_id=row["claim_id"],
            resource_id=row["resource_id"],
            task_id=row["owner_task_id"],
            generation=int(row["generation"]),
            kind=row["kind"],
            locator=row["locator"],
            acquired_at=row["acquired_at"],
        )

    def get_resource_claim(self, claim_id: str) -> ResourceClaim:
        row = self.__store.fetchone(
            "SELECT claim_id, resource_id, owner_task_id, generation, acquired_at, released_at "
            "FROM resource_claims WHERE claim_id = ?",
            (claim_id,),
        )
        if row is None:
            raise ResourceNotFoundError(f"claim:{claim_id}")
        return self._expose_claim(row)

    def list_active_resource_claims(self, resource_id: str) -> list[ResourceClaim]:
        rows = self.__store.fetchall(
            "SELECT claim_id, resource_id, owner_task_id, generation, acquired_at, released_at "
            "FROM resource_claims WHERE resource_id = ? AND released_at IS NULL "
            "ORDER BY generation",
            (resource_id,),
        )
        return [self._expose_claim(row) for row in rows]

    @staticmethod
    def _expose_claim(row: sqlite3.Row) -> ResourceClaim:
        return ResourceClaim(
            claim_id=row["claim_id"],
            resource_id=row["resource_id"],
            owner_task_id=row["owner_task_id"],
            generation=int(row["generation"]),
            acquired_at=row["acquired_at"],
            released_at=row["released_at"],
        )

    # ------------------------------------------------------------------
    # Liveliness leases
    # ------------------------------------------------------------------

    def acquire_liveliness_lease(
        self,
        *,
        command_id: str,
        task_id: str,
        holder_id: str,
        ttl_seconds: float,
    ) -> CommandReceipt:
        if not isinstance(holder_id, str) or not holder_id.strip():
            raise ValueError("holder_id must be a non-empty string")
        payload = {"holder_id": holder_id, "ttl_seconds": ttl_seconds}

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if task is None:
                raise TaskNotFoundError(task_id)
            state = TaskState(task["state"])
            if state is not TaskState.RUNNING:
                raise InvalidTransitionError(
                    f"cannot acquire liveliness lease for {task_id}: "
                    f"task state is {state.value}"
                )
            incarnation_id = task["incarnation_id"]
            if not isinstance(incarnation_id, str) or not incarnation_id:
                raise RuntimeInvariantError(
                    f"running task {task_id} has no durable incarnation_id"
                )

            active = connection.execute(
                "SELECT lease_id FROM liveliness_leases "
                "WHERE task_id = ? AND released_at IS NULL",
                (task_id,),
            ).fetchone()
            if active is not None:
                raise LeaseConflictError(
                    f"task {task_id} already has active liveliness lease "
                    f"{active['lease_id']}"
                )

            lease_id = f"lease_{uuid4().hex}"
            now = _utc_now()
            expires_at = _lease_expiry(now, ttl_seconds)
            try:
                connection.execute(
                    "INSERT INTO liveliness_leases("
                    "lease_id, task_id, holder_id, incarnation_id, acquired_at, "
                    "renewed_at, expires_at, released_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, NULL)",
                    (
                        lease_id,
                        task_id,
                        holder_id,
                        incarnation_id,
                        now,
                        now,
                        expires_at,
                    ),
                )
            except sqlite3.IntegrityError as error:
                raise LeaseConflictError(
                    f"task {task_id} acquired a liveliness lease concurrently"
                ) from error

            self._append_event(
                connection,
                command_id=command_id,
                event_type="lease.acquired",
                aggregate_type="lease",
                aggregate_id=lease_id,
                payload={
                    "task_id": task_id,
                    "holder_id": holder_id,
                    "incarnation_id": incarnation_id,
                    "expires_at": expires_at,
                },
            )
            return {
                "lease_id": lease_id,
                "task_id": task_id,
                "holder_id": holder_id,
                "incarnation_id": incarnation_id,
                "expires_at": expires_at,
            }

        return self._execute_command(
            command_id=command_id,
            kind="lease.acquire",
            target_id=task_id,
            payload=payload,
            effect=effect,
        )

    def renew_liveliness_lease(
        self,
        *,
        command_id: str,
        lease_id: str,
        holder_id: str,
        incarnation_id: str,
        ttl_seconds: float,
    ) -> CommandReceipt:
        if not isinstance(holder_id, str) or not holder_id.strip():
            raise ValueError("holder_id must be a non-empty string")
        if not isinstance(incarnation_id, str) or not incarnation_id:
            raise ValueError("incarnation_id must be a non-empty string")
        payload = {
            "holder_id": holder_id,
            "incarnation_id": incarnation_id,
            "ttl_seconds": ttl_seconds,
        }

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            row = connection.execute(
                "SELECT lease.task_id, lease.holder_id, lease.incarnation_id, "
                "lease.expires_at, lease.released_at, task.state AS task_state, "
                "task.incarnation_id AS task_incarnation_id "
                "FROM liveliness_leases AS lease "
                "JOIN tasks AS task ON task.task_id = lease.task_id "
                "WHERE lease.lease_id = ?",
                (lease_id,),
            ).fetchone()
            if row is None:
                raise LeaseNotFoundError(lease_id)
            if row["released_at"] is not None:
                raise InvalidTransitionError(
                    f"cannot renew released liveliness lease {lease_id}"
                )
            if (
                row["holder_id"] != holder_id
                or row["incarnation_id"] != incarnation_id
                or row["task_incarnation_id"] != incarnation_id
            ):
                raise LeaseOwnershipError(
                    f"lease {lease_id} does not belong to holder/incarnation "
                    f"{holder_id}/{incarnation_id}"
                )

            task_state = TaskState(row["task_state"])
            if task_state not in {TaskState.RUNNING, TaskState.CANCELLING}:
                raise InvalidTransitionError(
                    f"cannot renew liveliness lease {lease_id}: "
                    f"task state is {task_state.value}"
                )

            now = _utc_now()
            if _lease_is_expired(expires_at=row["expires_at"], now=now):
                raise LeaseExpiredError(
                    f"liveliness lease {lease_id} expired at {row['expires_at']}"
                )
            expires_at = _lease_expiry(now, ttl_seconds)
            connection.execute(
                "UPDATE liveliness_leases SET renewed_at = ?, expires_at = ? "
                "WHERE lease_id = ?",
                (now, expires_at, lease_id),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="lease.renewed",
                aggregate_type="lease",
                aggregate_id=lease_id,
                payload={
                    "task_id": row["task_id"],
                    "holder_id": holder_id,
                    "incarnation_id": incarnation_id,
                    "expires_at": expires_at,
                },
            )
            return {
                "lease_id": lease_id,
                "task_id": row["task_id"],
                "holder_id": holder_id,
                "incarnation_id": incarnation_id,
                "expires_at": expires_at,
            }

        return self._execute_command(
            command_id=command_id,
            kind="lease.renew",
            target_id=lease_id,
            payload=payload,
            effect=effect,
        )

    def get_liveliness_lease(self, lease_id: str) -> LivelinessLease:
        row = self.__store.fetchone(
            "SELECT lease_id, task_id, holder_id, incarnation_id, acquired_at, "
            "renewed_at, expires_at, released_at "
            "FROM liveliness_leases WHERE lease_id = ?",
            (lease_id,),
        )
        if row is None:
            raise LeaseNotFoundError(lease_id)
        return LivelinessLease(
            lease_id=row["lease_id"],
            task_id=row["task_id"],
            holder_id=row["holder_id"],
            incarnation_id=row["incarnation_id"],
            acquired_at=row["acquired_at"],
            renewed_at=row["renewed_at"],
            expires_at=row["expires_at"],
            released_at=row["released_at"],
        )

    def is_liveliness_lease_expired(self, lease_id: str) -> bool:
        lease = self.get_liveliness_lease(lease_id)
        if lease.released_at is not None:
            return False
        return _lease_is_expired(expires_at=lease.expires_at, now=_utc_now())

    def _release_task_liveliness_leases(
        self,
        connection: sqlite3.Connection,
        *,
        command_id: str,
        task_id: str,
        released_at: str,
    ) -> None:
        rows = connection.execute(
            "SELECT lease_id, holder_id, incarnation_id FROM liveliness_leases "
            "WHERE task_id = ? AND released_at IS NULL",
            (task_id,),
        ).fetchall()
        for lease in rows:
            connection.execute(
                "UPDATE liveliness_leases SET released_at = ? WHERE lease_id = ?",
                (released_at, lease["lease_id"]),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="lease.released",
                aggregate_type="lease",
                aggregate_id=lease["lease_id"],
                payload={
                    "task_id": task_id,
                    "holder_id": lease["holder_id"],
                    "incarnation_id": lease["incarnation_id"],
                },
            )

    # ------------------------------------------------------------------
    # Observations
    # ------------------------------------------------------------------

    def report_observation(
        self,
        *,
        command_id: str,
        source: str,
        kind: str,
        subject_id: str,
        value: dict[str, Any],
    ) -> CommandReceipt:
        return self._record_observation(
            command_id=command_id,
            classification=ObservationClass.REPORTED,
            source=source,
            kind=kind,
            subject_id=subject_id,
            value=value,
            incarnation_id=None,
            required_state=None,
        )

    def _record_adapter_result(
        self,
        *,
        command_id: str,
        task_id: str,
        incarnation_id: str,
        value: dict[str, Any],
    ) -> CommandReceipt:
        return self._record_observation(
            command_id=command_id,
            classification=ObservationClass.OBSERVED,
            source="agent-adapter",
            kind="adapter.result",
            subject_id=task_id,
            value=value,
            incarnation_id=incarnation_id,
            required_state=TaskState.RUNNING,
        )

    def _record_adapter_cancellation(
        self,
        *,
        command_id: str,
        task_id: str,
        incarnation_id: str,
        value: dict[str, Any],
    ) -> CommandReceipt:
        return self._record_observation(
            command_id=command_id,
            classification=ObservationClass.OBSERVED,
            source="agent-adapter",
            kind="adapter.cancelled",
            subject_id=task_id,
            value=value,
            incarnation_id=incarnation_id,
            required_state=TaskState.CANCELLING,
        )

    def _record_adapter_start_rejection(
        self,
        *,
        command_id: str,
        task_id: str,
        incarnation_id: str,
        reason: str,
    ) -> CommandReceipt:
        normalized_reason = reason.strip()
        if not normalized_reason:
            raise ValueError("adapter start rejection reason must be non-empty")
        return self._record_observation(
            command_id=command_id,
            classification=ObservationClass.OBSERVED,
            source="agent-adapter",
            kind="adapter.start_rejected",
            subject_id=task_id,
            value={
                "rejected": True,
                "external_effect_started": False,
                "reason": normalized_reason,
            },
            incarnation_id=incarnation_id,
            required_state=TaskState.RUNNING,
        )

    def _record_adapter_loss(
        self,
        *,
        command_id: str,
        task_id: str,
        incarnation_id: str,
        lease_id: str,
    ) -> CommandReceipt:
        return self._record_observation(
            command_id=command_id,
            classification=ObservationClass.OBSERVED,
            source="agent-adapter",
            kind="adapter.lost",
            subject_id=task_id,
            value={"lost": True, "lease_id": lease_id},
            incarnation_id=incarnation_id,
            required_state=TaskState.RUNNING,
        )

    def _record_observation(
        self,
        *,
        command_id: str,
        classification: ObservationClass,
        source: str,
        kind: str,
        subject_id: str,
        value: dict[str, Any],
        incarnation_id: str | None,
        required_state: TaskState | None,
    ) -> CommandReceipt:
        payload = {
            "classification": classification.value,
            "source": source,
            "kind": kind,
            "subject_id": subject_id,
            "value": value,
            "incarnation_id": incarnation_id,
        }

        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            task = connection.execute(
                "SELECT state, incarnation_id FROM tasks WHERE task_id = ?",
                (subject_id,),
            ).fetchone()
            if task is None:
                raise TaskNotFoundError(subject_id)
            current_incarnation_id = task["incarnation_id"]
            bound_incarnation_id = incarnation_id
            if required_state is not None:
                actual_state = TaskState(task["state"])
                if actual_state is not required_state:
                    raise EvidenceError(
                        f"cannot record {kind} for {subject_id}: task state is "
                        f"{actual_state.value}; required={required_state.value}"
                    )
                if not bound_incarnation_id or current_incarnation_id != bound_incarnation_id:
                    raise EvidenceError(
                        f"{kind} execution {bound_incarnation_id!r} does not match active "
                        f"execution {current_incarnation_id!r} for task {subject_id}"
                    )
            elif bound_incarnation_id is None:
                bound_incarnation_id = current_incarnation_id

            observation_id = f"obs_{uuid4().hex}"
            now = _utc_now()
            connection.execute(
                "INSERT INTO observations("
                "observation_id, classification, source, kind, subject_id, incarnation_id, "
                "value_json, observed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    observation_id,
                    classification.value,
                    source,
                    kind,
                    subject_id,
                    bound_incarnation_id,
                    _canonical_json(value),
                    now,
                ),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type="observation.recorded",
                aggregate_type="task",
                aggregate_id=subject_id,
                payload={
                    "observation_id": observation_id,
                    "classification": classification.value,
                    "source": source,
                    "kind": kind,
                    "incarnation_id": bound_incarnation_id,
                },
            )
            return {
                "observation_id": observation_id,
                "classification": classification.value,
                "subject_id": subject_id,
                "kind": kind,
                "incarnation_id": bound_incarnation_id,
            }

        return self._execute_command(
            command_id=command_id,
            kind="observation.record",
            target_id=subject_id,
            payload=payload,
            effect=effect,
        )

    def get_observation(self, observation_id: str) -> Observation:
        row = self.__store.fetchone(
            "SELECT observation_id, classification, source, kind, subject_id, incarnation_id, "
            "value_json, observed_at FROM observations WHERE observation_id = ?",
            (observation_id,),
        )
        if row is None:
            raise ObservationNotFoundError(observation_id)
        try:
            classification = ObservationClass(row["classification"])
        except ValueError as error:
            raise RuntimeInvariantError(
                f"observation {observation_id} has unknown classification "
                f"{row['classification']!r}"
            ) from error
        return Observation(
            observation_id=row["observation_id"],
            classification=classification,
            source=row["source"],
            kind=row["kind"],
            subject_id=row["subject_id"],
            incarnation_id=row["incarnation_id"],
            value=json.loads(row["value_json"]),
            observed_at=row["observed_at"],
        )

    # ------------------------------------------------------------------
    # Event projection / command gate
    # ------------------------------------------------------------------

    def list_events(self, *, aggregate_id: str | None = None) -> list[Event]:
        if aggregate_id is None:
            rows = self.__store.fetchall(
                "SELECT event_id, event_type, aggregate_type, aggregate_id, command_id, "
                "causation_id, correlation_id, occurred_at, payload_json "
                "FROM events ORDER BY sequence"
            )
        else:
            rows = self.__store.fetchall(
                "SELECT event_id, event_type, aggregate_type, aggregate_id, command_id, "
                "causation_id, correlation_id, occurred_at, payload_json "
                "FROM events WHERE aggregate_id = ? ORDER BY sequence",
                (aggregate_id,),
            )
        return [
            Event(
                event_id=row["event_id"],
                event_type=row["event_type"],
                aggregate_type=row["aggregate_type"],
                aggregate_id=row["aggregate_id"],
                command_id=row["command_id"],
                causation_id=row["causation_id"],
                correlation_id=row["correlation_id"],
                occurred_at=row["occurred_at"],
                payload=json.loads(row["payload_json"]),
            )
            for row in rows
        ]

    def _transition_agent(
        self,
        *,
        command_id: str,
        agent_id: str,
        kind: str,
        allowed_from: set[AgentState],
        next_state: AgentState,
        event_type: str,
    ) -> CommandReceipt:
        def effect(connection: sqlite3.Connection) -> dict[str, Any]:
            row = connection.execute(
                "SELECT state FROM agents WHERE agent_id = ?", (agent_id,)
            ).fetchone()
            if row is None:
                raise AgentNotFoundError(agent_id)
            current = AgentState(row["state"])
            if current not in allowed_from:
                allowed = ", ".join(sorted(state.value for state in allowed_from))
                raise InvalidTransitionError(
                    f"cannot apply {kind} to {agent_id}: state={current.value}; allowed={allowed}"
                )
            now = _utc_now()
            connection.execute(
                "UPDATE agents SET state = ?, updated_at = ? WHERE agent_id = ?",
                (next_state.value, now, agent_id),
            )
            self._append_event(
                connection,
                command_id=command_id,
                event_type=event_type,
                aggregate_type="agent",
                aggregate_id=agent_id,
                payload={"from": current.value, "to": next_state.value},
            )
            return {"agent_id": agent_id, "state": next_state.value}

        return self._execute_command(
            command_id=command_id,
            kind=kind,
            target_id=agent_id,
            payload={},
            effect=effect,
        )

    def _execute_command(
        self,
        *,
        command_id: str,
        kind: str,
        target_id: str,
        payload: dict[str, Any],
        effect: CommandEffect,
    ) -> CommandReceipt:
        fingerprint = _payload_hash(payload)
        with self.__store.transaction() as connection:
            existing = connection.execute(
                "SELECT kind, target_id, payload_hash FROM commands WHERE command_id = ?",
                (command_id,),
            ).fetchone()
            if existing is not None:
                if (
                    existing["kind"] != kind
                    or existing["target_id"] != target_id
                    or existing["payload_hash"] != fingerprint
                ):
                    raise CommandConflictError(
                        f"command_id {command_id!r} was reused with different semantics"
                    )
                receipt = connection.execute(
                    "SELECT status, result_json FROM command_receipts WHERE command_id = ?",
                    (command_id,),
                ).fetchone()
                if receipt is None:
                    raise RuntimeInvariantError(
                        f"accepted command {command_id!r} has no durable receipt"
                    )
                return CommandReceipt(
                    command_id=command_id,
                    status=receipt["status"],
                    replayed=True,
                    result=json.loads(receipt["result_json"]),
                )

            issued_at = _utc_now()
            connection.execute(
                "INSERT INTO commands(command_id, kind, target_id, payload_hash, issued_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (command_id, kind, target_id, fingerprint, issued_at),
            )
            result = effect(connection)
            result_json = _canonical_json(result)
            connection.execute(
                "INSERT INTO command_receipts(command_id, status, result_json, completed_at) "
                "VALUES (?, ?, ?, ?)",
                (command_id, "succeeded", result_json, _utc_now()),
            )
            return CommandReceipt(
                command_id=command_id,
                status="succeeded",
                replayed=False,
                result=result,
            )

    def _append_event(
        self,
        connection: sqlite3.Connection,
        *,
        command_id: str,
        event_type: str,
        aggregate_type: str,
        aggregate_id: str,
        payload: dict[str, Any],
    ) -> None:
        connection.execute(
            "INSERT INTO events(event_id, event_type, aggregate_type, aggregate_id, command_id, "
            "causation_id, correlation_id, occurred_at, payload_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                f"evt_{uuid4().hex}",
                event_type,
                aggregate_type,
                aggregate_id,
                command_id,
                None,
                command_id,
                _utc_now(),
                _canonical_json(payload),
            ),
        )
