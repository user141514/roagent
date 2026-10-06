"""Codex CLI adapter for one-shot Task start/result execution."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

from .adapter import AdapterExecution, AdapterExecutionContext, AdapterFeedback


class CodexExecutionError(RuntimeError):
    """Codex could not be started or exited without a successful machine result."""


class CodexProtocolError(RuntimeError):
    """Codex JSONL output did not contain one complete, usable turn."""


def _default_codex_command() -> str:
    if os.name == "nt":
        executable = shutil.which("codex.exe")
        if executable:
            return executable
    return shutil.which("codex") or "codex"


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
    """Execute one ActionTask with Codex exec JSONL in its bound worktree."""

    def __init__(self, *, codex_command: str | None = None) -> None:
        self._codex_command = codex_command or _default_codex_command()

    async def start_task(
        self,
        context: AdapterExecutionContext,
    ) -> AdapterExecution:
        if context.worktree.task_id != context.task.task_id:
            raise CodexExecutionError(
                "execution context task/worktree identities do not match"
            )
        if context.worktree.kind != "worktree":
            raise CodexExecutionError(
                f"unsupported execution resource kind: {context.worktree.kind}"
            )

        worktree = Path(context.worktree.locator)
        if not worktree.is_dir():
            raise CodexExecutionError(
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
        stdout_bytes, stderr_bytes = await process.communicate()
        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace").strip()

        if process.returncode != 0:
            detail = stderr or stdout[-2000:] or "no process output"
            raise CodexExecutionError(
                f"codex exec exited with status {process.returncode}: {detail[:2000]}"
            )

        return _parse_jsonl(stdout)
