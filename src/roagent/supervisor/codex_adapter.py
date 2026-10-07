"""Codex CLI adapter for one Task execution bound to a Runtime Core worktree."""

from __future__ import annotations

import asyncio
import json
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from roagent.runtime_core.models import ActionTask

from .adapter import (
    AdapterCancellation,
    AdapterExecution,
    AdapterExecutionContext,
    AdapterFeedback,
    AdapterObservation,
    AdapterStartRejected,
)


class CodexExecutionError(RuntimeError):
    """Codex could not be started or exited without a successful machine result."""


class CodexProtocolError(RuntimeError):
    """Codex JSONL output did not contain one complete, usable turn."""


class CodexProcessUnknownError(RuntimeError):
    """This adapter process cannot prove the Task's subprocess identity."""


@dataclass(slots=True)
class _ProcessRecord:
    process: Any
    cancel_requested: bool = False
    lost: bool = False


def _default_codex_command() -> str:
    return shutil.which("codex") or "codex"


def _process_key(task: ActionTask) -> tuple[str, str]:
    incarnation_id = task.incarnation_id
    if not isinstance(incarnation_id, str) or not incarnation_id:
        raise CodexExecutionError(
            f"task {task.task_id} has no durable incarnation_id"
        )
    return task.task_id, incarnation_id


def _parse_jsonl(stdout: str) -> AdapterExecution:
    messages: list[str] = []
    warnings: list[str] = []
    turn_completed = False

    for line_number, raw_line in enumerate(stdout.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as error:
            raise CodexProtocolError(
                f"invalid Codex JSONL at line {line_number}"
            ) from error
        if not isinstance(event, dict):
            raise CodexProtocolError(
                f"Codex JSONL line {line_number} is not an object"
            )

        event_type = event.get("type")
        if event_type == "error":
            message = event.get("message")
            if isinstance(message, str) and message.strip():
                warnings.append(message.strip())
            continue

        if event_type == "item.completed":
            item = event.get("item")
            if not isinstance(item, dict):
                continue
            item_type = item.get("type")
            if item_type == "error":
                message = item.get("message")
                if isinstance(message, str) and message.strip():
                    warnings.append(message.strip())
            elif item_type == "agent_message":
                text = item.get("text")
                if isinstance(text, str) and text.strip():
                    messages.append(text.strip())
            continue

        if event_type == "turn.completed":
            turn_completed = True

    if not turn_completed:
        raise CodexProtocolError("Codex JSONL ended without turn.completed")
    if not messages:
        raise CodexProtocolError("Codex JSONL completed without an agent_message")

    feedback = [
        AdapterFeedback(message=message, payload={"severity": "warning"})
        for message in warnings
    ]
    feedback.extend(
        AdapterFeedback(message=message, payload={})
        for message in messages[:-1]
    )
    return AdapterExecution(
        feedback=tuple(feedback),
        result={"text": messages[-1]},
    )


class CodexExecAdapter:
    """Execute Codex in the authoritative worktree and track its live subprocess."""

    def __init__(
        self,
        *,
        codex_command: str | None = None,
        execution_timeout_seconds: float = 1800.0,
        cancel_timeout_seconds: float = 10.0,
    ) -> None:
        if execution_timeout_seconds <= 0:
            raise ValueError("execution_timeout_seconds must be positive")
        if cancel_timeout_seconds <= 0:
            raise ValueError("cancel_timeout_seconds must be positive")
        self._codex_command = codex_command or _default_codex_command()
        self._execution_timeout_seconds = execution_timeout_seconds
        self._cancel_timeout_seconds = cancel_timeout_seconds
        self._processes: dict[tuple[str, str], _ProcessRecord] = {}

    async def start_task(
        self,
        context: AdapterExecutionContext,
    ) -> AdapterExecution:
        if context.worktree.task_id != context.task.task_id:
            raise AdapterStartRejected(
                "execution context task/worktree identities do not match"
            )
        if context.worktree.kind != "worktree":
            raise AdapterStartRejected(
                f"unsupported execution resource kind: {context.worktree.kind}"
            )

        key = _process_key(context.task)
        if key in self._processes:
            raise CodexExecutionError(
                f"task {context.task.task_id} already has a Codex process record"
            )

        worktree = Path(context.worktree.locator)
        if not worktree.is_dir():
            raise AdapterStartRejected(
                f"bound worktree does not exist: {worktree}"
            )

        args = (
            self._codex_command,
            "exec",
            "--json",
            "--ephemeral",
            "--sandbox",
            "workspace-write",
            "-C",
            str(worktree),
            context.task.title,
        )
        process = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(worktree),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        record = _ProcessRecord(process=process)
        self._processes[key] = record

        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                process.communicate(),
                timeout=self._execution_timeout_seconds,
            )
        except TimeoutError as error:
            raise TimeoutError(
                f"timed out waiting for Codex task {context.task.task_id}; "
                "subprocess remains registered for reconciliation"
            ) from error

        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace").strip()
        returncode = process.returncode
        if returncode is None:
            returncode = await process.wait()

        if returncode != 0:
            if not record.cancel_requested:
                record.lost = True
            detail = stderr or stdout[-2000:] or "no process output"
            raise CodexExecutionError(
                f"codex exec exited with status {returncode}: {detail[:2000]}"
            )

        try:
            return _parse_jsonl(stdout)
        except CodexProtocolError:
            if not record.cancel_requested:
                record.lost = True
            raise

    async def cancel_task(self, task: ActionTask) -> AdapterCancellation:
        key = _process_key(task)
        record = self._processes.get(key)
        if record is None:
            raise CodexProcessUnknownError(
                f"no Codex process record for task {task.task_id}/{key[1]}"
            )

        process = record.process
        if process.returncode is not None:
            raise CodexProcessUnknownError(
                f"Codex process for task {task.task_id} already exited"
            )

        record.cancel_requested = True
        try:
            process.terminate()
        except ProcessLookupError as error:
            raise CodexProcessUnknownError(
                f"Codex process for task {task.task_id} disappeared before termination"
            ) from error

        try:
            await asyncio.wait_for(
                process.wait(),
                timeout=self._cancel_timeout_seconds,
            )
        except TimeoutError as error:
            raise TimeoutError(
                f"timed out waiting for Codex task {task.task_id} to cancel"
            ) from error

        return AdapterCancellation(result={"cancelled": True})

    async def observe_task(self, task: ActionTask) -> AdapterObservation:
        key = _process_key(task)
        record = self._processes.get(key)
        if record is None:
            return AdapterObservation(lost=False, alive=False)

        returncode = record.process.returncode
        if returncode is None:
            return AdapterObservation(lost=False, alive=True)
        if record.cancel_requested:
            return AdapterObservation(lost=False, alive=False)
        if record.lost or returncode != 0:
            return AdapterObservation(lost=True, alive=False)
        return AdapterObservation(lost=False, alive=False)
