"""Translate adapter output into authoritative Runtime Core commands."""

from __future__ import annotations

from roagent.runtime_core.errors import ExternalEffectUnknownError, RuntimeInvariantError
from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore

from .adapter import AdapterExecutionContext, AgentAdapter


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

        if start.replayed:
            if task.state is TaskState.SUCCEEDED:
                return
            raise ExternalEffectUnknownError(
                f"task {task_id} already has execution {task.incarnation_id}; "
                "external effect may already have happened"
            )

        incarnation_id = start.result["incarnation_id"]
        if not isinstance(incarnation_id, str) or not incarnation_id:
            raise RuntimeInvariantError(f"task {task_id} start receipt has no incarnation_id")
        if task.incarnation_id != incarnation_id or task.state is not TaskState.RUNNING:
            raise RuntimeInvariantError(
                f"task {task_id} projection disagrees with start receipt execution {incarnation_id}"
            )

        worktree = self._runtime.get_task_worktree_binding(task_id)
        if worktree.task_id != task_id or worktree.kind != "worktree":
            raise RuntimeInvariantError(
                f"task {task_id} has invalid worktree execution binding"
            )
        execution = await self._adapter.start_task(
            AdapterExecutionContext(task=task, worktree=worktree)
        )
        for index, feedback in enumerate(execution.feedback, start=1):
            self._runtime.record_task_feedback(
                command_id=f"supervisor:{task_id}:feedback:{index}",
                task_id=task_id,
                incarnation_id=incarnation_id,
                message=feedback.message,
                payload=feedback.payload,
            )

        observed = self._runtime._record_adapter_result(
            command_id=f"supervisor:{task_id}:result-observation",
            task_id=task_id,
            incarnation_id=incarnation_id,
            value=execution.result,
        )
        self._runtime.succeed_task(
            command_id=f"supervisor:{task_id}:succeed",
            task_id=task_id,
            evidence_observation_id=observed.result["observation_id"],
        )

    async def cancel_task(self, task_id: str) -> None:
        request = self._runtime.request_task_cancellation(
            command_id=f"supervisor:{task_id}:cancel-request",
            task_id=task_id,
        )
        task = self._runtime.get_task(task_id)

        if request.replayed:
            if task.state is TaskState.CANCELLED:
                return
            raise ExternalEffectUnknownError(
                f"task {task_id} already has cancellation request for execution "
                f"{task.incarnation_id}; external cancel effect may already have happened"
            )

        incarnation_id = request.result["incarnation_id"]
        if not isinstance(incarnation_id, str) or not incarnation_id:
            raise RuntimeInvariantError(
                f"task {task_id} cancellation receipt has no incarnation_id"
            )
        if task.incarnation_id != incarnation_id or task.state is not TaskState.CANCELLING:
            raise RuntimeInvariantError(
                f"task {task_id} projection disagrees with cancellation receipt "
                f"execution {incarnation_id}"
            )

        cancellation = await self._adapter.cancel_task(task)
        observed = self._runtime._record_adapter_cancellation(
            command_id=f"supervisor:{task_id}:cancel-observation",
            task_id=task_id,
            incarnation_id=incarnation_id,
            value=cancellation.result,
        )
        self._runtime.cancel_task(
            command_id=f"supervisor:{task_id}:cancel-confirm",
            task_id=task_id,
            evidence_observation_id=observed.result["observation_id"],
        )

    async def reconcile_liveliness(self, task_id: str, lease_id: str) -> bool:
        lease = self._runtime.get_liveliness_lease(lease_id)
        if lease.task_id != task_id:
            raise RuntimeInvariantError(
                f"lease {lease_id} belongs to {lease.task_id}, not {task_id}"
            )

        task = self._runtime.get_task(task_id)
        if task.incarnation_id != lease.incarnation_id:
            raise RuntimeInvariantError(
                f"task {task_id} incarnation {task.incarnation_id!r} does not match "
                f"lease {lease_id} incarnation {lease.incarnation_id!r}"
            )
        if task.state is not TaskState.RUNNING:
            return False
        if not self._runtime.is_liveliness_lease_expired(lease_id):
            return False

        observation = await self._adapter.observe_task(task)
        if not observation.lost:
            return False

        incarnation_id = task.incarnation_id
        if not isinstance(incarnation_id, str) or not incarnation_id:
            raise RuntimeInvariantError(
                f"running task {task_id} has no durable incarnation_id"
            )

        observed = self._runtime._record_adapter_loss(
            command_id=f"supervisor:{task_id}:loss-observation:{lease_id}",
            task_id=task_id,
            incarnation_id=incarnation_id,
            lease_id=lease_id,
        )
        self._runtime.fail_task(
            command_id=f"supervisor:{task_id}:fail:{lease_id}",
            task_id=task_id,
            evidence_observation_id=observed.result["observation_id"],
        )
        return True
