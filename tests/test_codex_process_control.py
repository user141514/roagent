from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

import pytest

from roagent.runtime_core.models import ActionTask, ResourceBinding, TaskState
from roagent.supervisor import codex_adapter
from roagent.supervisor.adapter import AdapterExecutionContext, AdapterStartRejected
from roagent.supervisor.codex_adapter import (
    CodexExecAdapter,
    CodexExecutionError,
    CodexProcessUnknownError,
)


def _context(worktree: Path) -> AdapterExecutionContext:
    return AdapterExecutionContext(
        task=ActionTask(
            task_id="task_process",
            agent_id="agent_process",
            title="perform bounded work",
            state=TaskState.RUNNING,
            incarnation_id="inc_process",
            result=None,
            evidence_observation_id=None,
            created_at="2026-10-06T00:00:00+00:00",
            updated_at="2026-10-06T00:00:00+00:00",
        ),
        worktree=ResourceBinding(
            claim_id="claim_process",
            resource_id="resource_process",
            task_id="task_process",
            generation=1,
            kind="worktree",
            locator=str(worktree),
            acquired_at="2026-10-06T00:00:00+00:00",
        ),
    )


class ControllableProcess:
    def __init__(self) -> None:
        self.returncode: int | None = None
        self.terminate_calls = 0
        self._done = asyncio.Event()

    async def communicate(self) -> tuple[bytes, bytes]:
        await self._done.wait()
        if self.returncode == 0:
            stdout = (
                b'{"type":"thread.started","thread_id":"provider-private"}\n'
                b'{"type":"turn.started"}\n'
                b'{"type":"item.completed","item":{"type":"agent_message","text":"DONE"}}\n'
                b'{"type":"turn.completed","usage":{}}\n'
            )
            return stdout, b""
        return b"", b"terminated"

    def terminate(self) -> None:
        self.terminate_calls += 1
        self.returncode = 15
        self._done.set()

    async def wait(self) -> int:
        await self._done.wait()
        assert self.returncode is not None
        return self.returncode

    def finish_success(self) -> None:
        self.returncode = 0
        self._done.set()

    def fail(self, code: int = 9) -> None:
        self.returncode = code
        self._done.set()


def test_default_command_prefers_codex_wrapper_over_exe_shim(monkeypatch):
    calls: list[str] = []

    def fake_which(name: str) -> str | None:
        calls.append(name)
        if name == "codex":
            return r"C:\safe\codex.CMD"
        if name == "codex.exe":
            return r"C:\bad\ExplorerCliLaunchers\codex.exe"
        return None

    monkeypatch.setattr(codex_adapter.shutil, "which", fake_which)

    assert codex_adapter._default_codex_command() == r"C:\safe\codex.CMD"
    assert calls == ["codex"]


def test_missing_worktree_is_proven_predispatch_rejection(tmp_path, monkeypatch):
    missing = tmp_path / "missing-worktree"
    context = _context(missing)
    adapter = CodexExecAdapter(codex_command="codex-test")

    async def should_not_spawn(*args, **kwargs):
        del args, kwargs
        raise AssertionError("subprocess creation must not be attempted")

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        should_not_spawn,
    )

    with pytest.raises(AdapterStartRejected, match="bound worktree does not exist"):
        asyncio.run(adapter.start_task(context))


@pytest.mark.parametrize(
    ("worktree_change", "message"),
    [
        ({"task_id": "task_other"}, "task/worktree identities do not match"),
        ({"kind": "not-worktree"}, "unsupported execution resource kind"),
    ],
)
def test_invalid_execution_binding_is_proven_predispatch_rejection(
    tmp_path,
    monkeypatch,
    worktree_change,
    message,
):
    worktree = tmp_path / "bound-preflight"
    worktree.mkdir()
    context = _context(worktree)
    context = replace(
        context,
        worktree=replace(context.worktree, **worktree_change),
    )
    adapter = CodexExecAdapter(codex_command="codex-test")

    async def should_not_spawn(*args, **kwargs):
        del args, kwargs
        raise AssertionError("subprocess creation must not be attempted")

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        should_not_spawn,
    )

    with pytest.raises(AdapterStartRejected, match=message):
        asyncio.run(adapter.start_task(context))


def test_duplicate_process_identity_is_not_predispatch_rejection(
    tmp_path,
    monkeypatch,
):
    worktree = tmp_path / "bound-duplicate"
    worktree.mkdir()
    process = ControllableProcess()

    async def fake_create_subprocess_exec(*args, **kwargs):
        del args, kwargs
        return process

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        fake_create_subprocess_exec,
    )
    adapter = CodexExecAdapter(
        codex_command="codex-test",
        cancel_timeout_seconds=0.2,
    )
    context = _context(worktree)

    async def scenario() -> None:
        first = asyncio.create_task(adapter.start_task(context))
        await asyncio.sleep(0)

        with pytest.raises(CodexExecutionError) as captured:
            await adapter.start_task(context)
        assert not isinstance(captured.value, AdapterStartRejected)

        await adapter.cancel_task(context.task)
        with pytest.raises(CodexExecutionError):
            await first

    asyncio.run(scenario())


def test_execution_timeout_keeps_process_registered_for_reconciliation(
    tmp_path,
    monkeypatch,
):
    worktree = tmp_path / "bound-timeout"
    worktree.mkdir()
    process = ControllableProcess()

    async def fake_create_subprocess_exec(*args, **kwargs):
        return process

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        fake_create_subprocess_exec,
    )
    adapter = CodexExecAdapter(
        codex_command="codex-test",
        execution_timeout_seconds=0.01,
        cancel_timeout_seconds=0.2,
    )
    context = _context(worktree)

    async def scenario() -> None:
        with pytest.raises(TimeoutError, match="Codex task task_process"):
            await adapter.start_task(context)

        observed = await adapter.observe_task(context.task)
        assert observed.alive is True
        assert observed.lost is False

        cancelled = await adapter.cancel_task(context.task)
        assert cancelled.result == {"cancelled": True}
        assert process.terminate_calls == 1

    asyncio.run(scenario())


def test_codex_process_registry_proves_alive_and_conservative_cancel(
    tmp_path,
    monkeypatch,
):
    worktree = tmp_path / "bound"
    worktree.mkdir()
    process = ControllableProcess()

    async def fake_create_subprocess_exec(*args, **kwargs):
        return process

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        fake_create_subprocess_exec,
    )
    adapter = CodexExecAdapter(
        codex_command="codex-test",
        cancel_timeout_seconds=0.2,
    )
    context = _context(worktree)

    async def scenario() -> None:
        execution = asyncio.create_task(adapter.start_task(context))
        await asyncio.sleep(0)

        observed = await adapter.observe_task(context.task)
        assert observed.alive is True
        assert observed.lost is False

        cancelled = await adapter.cancel_task(context.task)
        assert cancelled.result == {"cancelled": True}
        assert process.terminate_calls == 1

        with pytest.raises(CodexExecutionError):
            await execution

        after = await adapter.observe_task(context.task)
        assert after.alive is False
        assert after.lost is False

    asyncio.run(scenario())


def test_missing_process_registry_entry_is_unknown_not_lost(tmp_path):
    worktree = tmp_path / "bound"
    worktree.mkdir()
    context = _context(worktree)
    adapter = CodexExecAdapter(codex_command="codex-test")

    observed = asyncio.run(adapter.observe_task(context.task))
    assert observed.alive is False
    assert observed.lost is False

    with pytest.raises(CodexProcessUnknownError):
        asyncio.run(adapter.cancel_task(context.task))


def test_unexpected_process_exit_is_explicit_loss(tmp_path, monkeypatch):
    worktree = tmp_path / "bound"
    worktree.mkdir()
    process = ControllableProcess()

    async def fake_create_subprocess_exec(*args, **kwargs):
        return process

    monkeypatch.setattr(
        "roagent.supervisor.codex_adapter.asyncio.create_subprocess_exec",
        fake_create_subprocess_exec,
    )
    adapter = CodexExecAdapter(codex_command="codex-test")
    context = _context(worktree)

    async def scenario() -> None:
        execution = asyncio.create_task(adapter.start_task(context))
        await asyncio.sleep(0)
        process.fail(9)

        with pytest.raises(CodexExecutionError):
            await execution

        observed = await adapter.observe_task(context.task)
        assert observed.alive is False
        assert observed.lost is True

    asyncio.run(scenario())
