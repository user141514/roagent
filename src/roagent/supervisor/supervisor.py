"""Translate adapter output into authoritative Runtime Core commands."""

from __future__ import annotations

from roagent.runtime_core.models import ObservationClass, TaskState
from roagent.runtime_core.runtime import RuntimeCore

from .adapter import AgentAdapter


class Supervisor:
    def __init__(self, *, runtime: RuntimeCore, adapter: AgentAdapter) -> None:
        self._runtime = runtime
        self._adapter = adapter

    async def run_task(self, task_id: str) -> None:
        start = self._runtime.start_task(
            command_id=f"supervisor:{task_id}:start",
            task_id=task_id,
        )
        task = self._runtime.get_task(task_id)
        if start.replayed and task.state is TaskState.SUCCEEDED:
            return

        execution = await self._adapter.start_task(task)
        for index, feedback in enumerate(execution.feedback, start=1):
            self._runtime.record_task_feedback(
                command_id=f"supervisor:{task_id}:feedback:{index}",
                task_id=task_id,
                message=feedback.message,
                payload=feedback.payload,
            )

        observed = self._runtime.record_observation(
            command_id=f"supervisor:{task_id}:result-observation",
            classification=ObservationClass.OBSERVED,
            source="agent-adapter",
            kind="adapter.result",
            subject_id=task_id,
            value=execution.result,
        )
        self._runtime.succeed_task(
            command_id=f"supervisor:{task_id}:succeed",
            task_id=task_id,
            result=execution.result,
            evidence_observation_id=observed.result["observation_id"],
        )
