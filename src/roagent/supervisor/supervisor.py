"""Translate adapter output into authoritative Runtime Core commands."""

from __future__ import annotations

import asyncio

from roagent.runtime_core.errors import ExternalEffectUnknownError, RuntimeInvariantError
from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore

from .adapter import AdapterExecutionContext, AdapterStartRejected, AgentAdapter


class Supervisor:
    def __init__(
        self,
        *,
        runtime: RuntimeCore,
        adapter: AgentAdapter,
        lease_ttl_seconds: float = 30.0,
        lease_renew_interval_seconds: float = 10.0,
    ) -> None:
        if lease_ttl_seconds <= 0:
            raise ValueError("lease_ttl_seconds must be positive")
        if lease_renew_interval_seconds <= 0:
            raise ValueError("lease_renew_interval_seconds must be positive")
        if lease_renew_interval_seconds >= lease_ttl_seconds:
            raise ValueError(
                "lease_renew_interval_seconds must be smaller than lease_ttl_seconds"
            )
        self._runtime = runtime
        self._adapter = adapter
        self._lease_ttl_seconds = lease_ttl_seconds
        self._lease_renew_interval_seconds = lease_renew_interval_seconds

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
        context = AdapterExecutionContext(task=task, worktree=worktree)
        lease = self._runtime.acquire_liveliness_lease(
            command_id=f"supervisor:{task_id}:lease-acquire",
            task_id=task_id,
            holder_id="agent-adapter",
            ttl_seconds=self._lease_ttl_seconds,
        )
        lease_id = lease.result["lease_id"]
        if not isinstance(lease_id, str) or not lease_id:
            raise RuntimeInvariantError(
                f"task {task_id} lease receipt has no lease_id"
            )

        try:
            execution = await self._execute_with_liveliness(
                context=context,
                lease_id=lease_id,
                incarnation_id=incarnation_id,
            )
        except AdapterStartRejected as error:
            observed = self._runtime._record_adapter_start_rejection(
                command_id=(
                    f"supervisor:{task_id}:start-rejected-observation:{incarnation_id}"
                ),
                task_id=task_id,
                incarnation_id=incarnation_id,
                reason=error.reason,
            )
            self._runtime.fail_task(
                command_id=f"supervisor:{task_id}:fail-start-rejected:{incarnation_id}",
                task_id=task_id,
                evidence_observation_id=observed.result["observation_id"],
            )
            raise
        except TimeoutError:
            # Dispatch-time timeout remains UNKNOWN by contract. Do not probe here:
            # the external execution may still be alive and later reconciliation owns it.
            raise
        except Exception:
            current = self._runtime.get_task(task_id)
            if (
                current.state is TaskState.RUNNING
                and current.incarnation_id == incarnation_id
            ):
                try:
                    observation = await self._adapter.observe_task(current)
                except Exception:
                    observation = None

                if observation is not None and observation.lost:
                    latest = self._runtime.get_task(task_id)
                    if (
                        latest.state is TaskState.RUNNING
                        and latest.incarnation_id == incarnation_id
                    ):
                        observed = self._runtime._record_adapter_loss(
                            command_id=(
                                f"supervisor:{task_id}:loss-observation-after-error:"
                                f"{incarnation_id}"
                            ),
                            task_id=task_id,
                            incarnation_id=incarnation_id,
                            lease_id=lease_id,
                        )
                        self._runtime.fail_task(
                            command_id=(
                                f"supervisor:{task_id}:fail-after-observed-loss:"
                                f"{incarnation_id}"
                            ),
                            task_id=task_id,
                            evidence_observation_id=observed.result["observation_id"],
                        )
            raise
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

    async def _execute_with_liveliness(
        self,
        *,
        context: AdapterExecutionContext,
        lease_id: str,
        incarnation_id: str,
    ):
        execution_task = asyncio.create_task(self._adapter.start_task(context))
        renewal_index = 0

        while True:
            done, _ = await asyncio.wait(
                {execution_task},
                timeout=self._lease_renew_interval_seconds,
            )
            if done:
                return await execution_task

            try:
                observation = await self._adapter.observe_task(context.task)
            except Exception:
                continue
            if observation.lost or not observation.alive:
                continue

            renewal_index += 1
            try:
                self._runtime.renew_liveliness_lease(
                    command_id=(
                        f"supervisor:{context.task.task_id}:lease-renew:{renewal_index}"
                    ),
                    lease_id=lease_id,
                    holder_id="agent-adapter",
                    incarnation_id=incarnation_id,
                    ttl_seconds=self._lease_ttl_seconds,
                )
            except Exception:
                # Liveliness renewal must never create a second control path that
                # interrupts or retries the already-dispatched external effect.
                continue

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
