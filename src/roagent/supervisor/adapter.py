"""Agent-adapter contract used by the Supervisor."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from roagent.runtime_core.models import ActionTask, ResourceBinding


class AdapterStartRejected(RuntimeError):
    """The adapter proved that no external start effect was dispatched."""

    def __init__(self, reason: str) -> None:
        normalized = reason.strip()
        if not normalized:
            raise ValueError("AdapterStartRejected reason must be non-empty")
        self.reason = normalized
        super().__init__(normalized)


@dataclass(frozen=True, slots=True)
class AdapterFeedback:
    message: str
    payload: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AdapterExecutionContext:
    task: ActionTask
    worktree: ResourceBinding


@dataclass(frozen=True, slots=True)
class AdapterExecution:
    feedback: tuple[AdapterFeedback, ...]
    result: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AdapterCancellation:
    result: dict[str, Any]


@dataclass(frozen=True, slots=True)
class AdapterObservation:
    lost: bool
    alive: bool = False


class AgentAdapter(Protocol):
    async def start_task(self, context: AdapterExecutionContext) -> AdapterExecution:
        """Execute one task inside the authoritative Runtime Core worktree binding."""

    async def cancel_task(self, task: ActionTask) -> AdapterCancellation:
        """Request cancellation of one active task execution."""

    async def observe_task(self, task: ActionTask) -> AdapterObservation:
        """Observe whether the active task execution has been lost."""
