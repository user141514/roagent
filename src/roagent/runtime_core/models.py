"""Durable domain models for the RoAgent runtime core."""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class AgentState(StrEnum):
    CREATED = "created"
    CONFIGURED = "configured"
    ACTIVE = "active"
    FINALIZED = "finalized"


class TaskState(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    CANCELLING = "cancelling"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ObservationClass(StrEnum):
    OBSERVED = "observed"
    REPORTED = "reported"
    INFERRED = "inferred"


class ChannelReliability(StrEnum):
    RELIABLE = "reliable"
    BEST_EFFORT = "best_effort"


class ChannelDurability(StrEnum):
    RETAINED = "retained"
    VOLATILE = "volatile"


class ChannelHistory(StrEnum):
    KEEP_LAST = "keep_last"
    KEEP_ALL = "keep_all"


@dataclass(frozen=True, slots=True)
class ChannelPolicy:
    reliability: ChannelReliability
    durability: ChannelDurability
    history: ChannelHistory
    depth: int
    ttl_seconds: float | None = None
    deadline_seconds: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reliability, ChannelReliability):
            raise ValueError("reliability must be a ChannelReliability")
        if not isinstance(self.durability, ChannelDurability):
            raise ValueError("durability must be a ChannelDurability")
        if not isinstance(self.history, ChannelHistory):
            raise ValueError("history must be a ChannelHistory")
        if isinstance(self.depth, bool) or not isinstance(self.depth, int) or self.depth <= 0:
            raise ValueError("depth must be a positive integer")
        for field_name in ("ttl_seconds", "deadline_seconds"):
            value = getattr(self, field_name)
            if value is None:
                continue
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
                or value <= 0
            ):
                raise ValueError(f"{field_name} must be a positive finite number or null")


@dataclass(frozen=True, slots=True)
class Goal:
    goal_id: str
    title: str
    acceptance_criteria: str
    created_at: str


@dataclass(frozen=True, slots=True)
class Artifact:
    artifact_id: str
    task_id: str
    name: str
    kind: str
    locator: str
    created_at: str


@dataclass(frozen=True, slots=True)
class ManagedAgent:
    agent_id: str
    name: str
    state: AgentState
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class ActionTask:
    task_id: str
    agent_id: str
    title: str
    state: TaskState
    incarnation_id: str | None
    result: dict[str, Any] | None
    evidence_observation_id: str | None
    created_at: str
    updated_at: str
    goal_id: str | None = None


@dataclass(frozen=True, slots=True)
class KnownWorktree:
    resource_id: str
    locator: str
    created_at: str
    last_used_at: str
    active_task_id: str | None


@dataclass(frozen=True, slots=True)
class ResourceClaim:
    claim_id: str
    resource_id: str
    owner_task_id: str
    generation: int
    acquired_at: str
    released_at: str | None


@dataclass(frozen=True, slots=True)
class ResourceBinding:
    claim_id: str
    resource_id: str
    task_id: str
    generation: int
    kind: str
    locator: str
    acquired_at: str


@dataclass(frozen=True, slots=True)
class Topic:
    topic_id: str
    name: str
    payload_schema: str
    policy: ChannelPolicy
    created_at: str


@dataclass(frozen=True, slots=True)
class TopicSubscription:
    subscription_id: str
    topic_id: str
    subscriber_agent_id: str
    created_at: str
    removed_at: str | None


@dataclass(frozen=True, slots=True)
class TopicMessage:
    message_id: str
    topic_id: str
    payload: dict[str, Any]
    published_at: str


@dataclass(frozen=True, slots=True)
class TopicDelivery:
    delivery_id: str
    message_id: str
    subscriber_agent_id: str
    created_at: str
    acknowledged_at: str | None


@dataclass(frozen=True, slots=True)
class TopicWakeup:
    topic_id: str
    message_id: str
    subscriber_agent_id: str
    delivery_id: str | None


@dataclass(frozen=True, slots=True)
class LivelinessLease:
    lease_id: str
    task_id: str
    holder_id: str
    incarnation_id: str
    acquired_at: str
    renewed_at: str
    expires_at: str
    released_at: str | None


@dataclass(frozen=True, slots=True)
class Observation:
    observation_id: str
    classification: ObservationClass
    source: str
    kind: str
    subject_id: str
    incarnation_id: str | None
    value: dict[str, Any]
    observed_at: str


@dataclass(frozen=True, slots=True)
class TaskFeedback:
    feedback_id: str
    task_id: str
    sequence: int
    message: str
    payload: dict[str, Any]
    created_at: str


@dataclass(frozen=True, slots=True)
class CommandReceipt:
    command_id: str
    status: str
    replayed: bool
    result: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Event:
    event_id: str
    event_type: str
    aggregate_type: str
    aggregate_id: str
    command_id: str
    causation_id: str | None
    correlation_id: str | None
    occurred_at: str
    payload: dict[str, Any]
