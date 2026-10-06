"""Agent-adapter contract used by the Supervisor."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from roagent.runtime_core.models import ActionTask


@dataclass(frozen=True, slots=True)
class AdapterFeedback:
    message: str
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AdapterExecution:
    feedback: tuple[AdapterFeedback, ...]
    result: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AdapterCancellation:
    result: dict[str, Any]


class AgentAdapter(Protocol):
    async def start_task(self, task: ActionTask) -> AdapterExecution:
        """Execute one task and return adapter-observed feedback/result."""

    async def cancel_task(self, task: ActionTask) -> AdapterCancellation:
        """Request cancellation of one active task execution."""
