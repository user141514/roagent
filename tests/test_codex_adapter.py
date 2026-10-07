from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from roagent.runtime_core.models import TaskState
from roagent.runtime_core.runtime import RuntimeCore
from roagent.supervisor.adapter import (
    AdapterExecution,
    AdapterExecutionContext,
    AdapterObservation,
)
from roagent.supervisor.codex_adapter import CodexExecAdapter, CodexProtocolError
from roagent.supervisor.supervisor import Supervisor


def _prepared_task(runtime: RuntimeCore, worktree: Path) -> tuple[str, str, str]:
    agent_id = runtime.create_agent(
        command_id="agent-create",
        name="worker",
    ).result["agent_id"]
    runtime.configure_agent(command_id="agent-configure", agent_id=agent_id)
    runtime.activate_agent(command_id="agent-activate", agent_id=agent_id)

    task_id = runtime.create_task(
        command_id="task-create",
        agent_id=agent_id,
        title="Implement the bounded task",
    ).result["task_id"]
    resource_id = runtime.create_resource(
        command_id="resource-create",
        kind="worktree",
        locator=str(worktree),
    ).result["resource_id"]
    claim_id = runtime.claim_resource(
        command_id="claim-create",
        resource_id=resource_id,
        owner_task_id=task_id,
    ).result["claim_id"]
    return task_id, resource_id, claim_id


class CapturingAdapter:
    def __init__(self) -> None:
        self.context: AdapterExecutionContext | None = None

    async def start_task(self, context: AdapterExecutionContext) -> AdapterExecution:
        self.context = context
        return AdapterExecution(feedback=(), result={"text": "done"})

    async def cancel_task(self, task):  # pragma: no cover - not used
        raise AssertionError("cancel_task should not be called")

    async def observe_task(self, task) -> AdapterObservation:  # pragma: no cover - not used
        raise AssertionError("observe_task should not be called")


def test_supervisor_passes_authoritative_worktree_binding_to_adapter(tmp_path):
    worktree = tmp_path / "task-worktree"
    worktree.mkdir()

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id, claim_id = _prepared_task(runtime, worktree)
        adapter = CapturingAdapter()

        asyncio.run(Supervisor(runtime=runtime, adapter=adapter).run_task(task_id))

        assert adapter.context is not None
        assert adapter.context.task.task_id == task_id
        assert adapter.context.task.state is TaskState.RUNNING
        assert adapter.context.task.incarnation_id is not None
        assert adapter.context.worktree.task_id == task_id
        assert adapter.context.worktree.resource_id == resource_id
        assert adapter.context.worktree.claim_id == claim_id
        assert adapter.context.worktree.kind == "worktree"
        assert adapter.context.worktree.locator == str(worktree)
        assert runtime.get_task(task_id).state is TaskState.SUCCEEDED


class FakeProcess:
    def __init__(self, *, stdout: bytes, stderr: bytes = b"", returncode: int = 0) -> None:
        self._stdout = stdout
        self._stderr = stderr
        self.returncode = returncode

    async def communicate(self) -> tuple[bytes, bytes]:
        return self._stdout, self._stderr


def _context(worktree: Path) -> AdapterExecutionContext:
    from roagent.runtime_core.models import ActionTask, ResourceBinding

    return AdapterExecutionContext(
        task=ActionTask(
            task_id="task_1",
            agent_id="agent_1",
            title="Reply exactly DONE",
            state=TaskState.RUNNING,
            incarnation_id="inc_1",
            result=None,
            evidence_observation_id=None,
            created_at="2026-10-06T00:00:00+00:00",
            updated_at="2026-10-06T00:00:00+00:00",
        ),
        worktree=ResourceBinding(
            claim_id="claim_1",
            resource_id="resource_1",
            task_id="task_1",
            generation=1,
            kind="worktree",
            locator=str(worktree),
            acquired_at="2026-10-06T00:00:00+00:00",
        ),
    )


def test_codex_exec_adapter_uses_bound_worktree_and_normalizes_jsonl(tmp_path, monkeypatch):
    worktree = tmp_path / "bound"
    worktree.mkdir()
    events = [
        {"type": "thread.started", "thread_id": "thread-provider-private"},
        {"type": "turn.started"},
        {
            "type": "item.completed",
            "item": {
                "id": "item_0",
                "type": "error",
                "message": "temporary reconnect",
            },
        },
        {"type": "error", "message": "Reconnecting..."},
        {
            "type": "item.completed",
            "item": {
                "id": "item_1",
                "type": "agent_message",
                "text": "intermediate note",
            },
        },
        {
            "type": "item.completed",
            "item": {
                "id": "item_2",
                "type": "agent_message",
                "text": "DONE",
            },
        },
        {
            "type": "turn.completed",
            "usage": {"input_tokens": 10, "output_tokens": 1},
        },
    ]
    stdout = ("\n".join(json.dumps(event) for event in events) + "\n").encode()
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []

    async def fake_create_subprocess_exec(*args, **kwargs):
        calls.append((args, kwargs))
        return FakeProcess(stdout=stdout)

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        fake_create_subprocess_exec,
    )

    execution = asyncio.run(
        CodexExecAdapter(codex_command="codex-test").start_task(_context(worktree))
    )

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert args == (
        "codex-test",
        "exec",
        "--json",
        "--ephemeral",
        "--sandbox",
        "workspace-write",
        "-C",
        str(worktree),
        "Reply exactly DONE",
    )
    assert kwargs["cwd"] == str(worktree)
    assert execution.result == {"text": "DONE"}
    assert [feedback.message for feedback in execution.feedback] == [
        "temporary reconnect",
        "Reconnecting...",
        "intermediate note",
    ]
    assert all("type" not in feedback.payload for feedback in execution.feedback)
    assert all("thread_id" not in feedback.payload for feedback in execution.feedback)


@pytest.mark.parametrize(
    "events",
    [
        [{"type": "turn.started"}, {"type": "turn.completed", "usage": {}}],
        [
            {
                "type": "item.completed",
                "item": {"type": "agent_message", "text": "DONE"},
            }
        ],
    ],
)
def test_codex_exec_adapter_requires_final_message_and_completed_turn(
    tmp_path,
    monkeypatch,
    events,
):
    worktree = tmp_path / "bound"
    worktree.mkdir()
    stdout = ("\n".join(json.dumps(event) for event in events) + "\n").encode()

    async def fake_create_subprocess_exec(*args, **kwargs):
        return FakeProcess(stdout=stdout)

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        fake_create_subprocess_exec,
    )

    adapter = CodexExecAdapter(codex_command="codex-test")
    context = _context(worktree)

    with pytest.raises(CodexProtocolError):
        asyncio.run(adapter.start_task(context))

    observed = asyncio.run(adapter.observe_task(context.task))
    assert observed.alive is False
    assert observed.lost is True


def test_supervisor_closes_terminal_codex_protocol_failure(tmp_path, monkeypatch):
    worktree = tmp_path / "terminal-protocol-failure"
    worktree.mkdir()
    stdout = (
        json.dumps({"type": "turn.started"})
        + "\n"
        + json.dumps({"type": "turn.completed", "usage": {}})
        + "\n"
    ).encode()

    async def fake_create_subprocess_exec(*args, **kwargs):
        del args, kwargs
        return FakeProcess(stdout=stdout)

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        fake_create_subprocess_exec,
    )

    with RuntimeCore(tmp_path / "runtime.sqlite3") as runtime:
        task_id, resource_id, claim_id = _prepared_task(runtime, worktree)
        adapter = CodexExecAdapter(codex_command="codex-test")

        with pytest.raises(CodexProtocolError):
            asyncio.run(Supervisor(runtime=runtime, adapter=adapter).run_task(task_id))

        failed = runtime.get_task(task_id)
        assert failed.state is TaskState.FAILED
        assert failed.evidence_observation_id is not None

        observation = runtime.get_observation(failed.evidence_observation_id)
        assert observation.kind == "adapter.lost"
        assert observation.value["lost"] is True
        assert observation.incarnation_id == failed.incarnation_id

        assert runtime.get_resource_claim(claim_id).released_at is not None
        assert runtime.list_active_resource_claims(resource_id) == []
