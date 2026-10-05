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


@dataclass(frozen=True, slots=True)
class ManagedAgent:
    agent_id: str
    name: str
    state: AgentState
    created_at: str
    updated_at: str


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
