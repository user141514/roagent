"""Durable domain models for the RoAgent runtime core."""

from __future__ import annotations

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
