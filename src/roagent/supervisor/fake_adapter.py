"""Deterministic fake adapter for runtime-kernel verification."""

from __future__ import annotations

from typing import Any

from roagent.runtime_core.models import ActionTask

from .adapter import AdapterExecution, AdapterFeedback


class FakeAgentAdapter:
    def __init__(
        self,
        *,
        feedback: list[tuple[str, dict[str, Any]]],
        result: dict[str, Any],
    ) -> None:
        self._feedback = tuple(
            AdapterFeedback(message=message, payload=payload) for message, payload in feedback
        )
        self._result = dict(result)

    async def start_task(self, task: ActionTask) -> AdapterExecution:
        return AdapterExecution(feedback=self._feedback, result=dict(self._result))
