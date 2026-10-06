"""Deterministic fake adapter for runtime-kernel verification."""

from __future__ import annotations

from typing import Any

from roagent.runtime_core.models import ActionTask

from .adapter import (
    AdapterCancellation,
    AdapterExecution,
    AdapterExecutionContext,
    AdapterFeedback,
    AdapterObservation,
)


class FakeAgentAdapter:
    def __init__(
        self,
        *,
        feedback: list[tuple[str, dict[str, Any]]],
        result: dict[str, Any],
        cancel_result: dict[str, Any] | None = None,
    ) -> None:
        self._feedback = tuple(
            AdapterFeedback(message=message, payload=payload) for message, payload in feedback
        )
        self._result = dict(result)
        self._cancel_result = dict(cancel_result or {"cancelled": True})
        self._lost = False

    def disappear(self) -> None:
        self._lost = True

    async def start_task(self, context: AdapterExecutionContext) -> AdapterExecution:
        return AdapterExecution(feedback=self._feedback, result=dict(self._result))

    async def cancel_task(self, task: ActionTask) -> AdapterCancellation:
        return AdapterCancellation(result=dict(self._cancel_result))

    async def observe_task(self, task: ActionTask) -> AdapterObservation:
        return AdapterObservation(lost=self._lost, alive=not self._lost)
