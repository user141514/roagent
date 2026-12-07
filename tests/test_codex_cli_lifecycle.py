"""Codex CLI App Server stop/terminal/identity tests. No paid model calls."""
import json
import queue
import threading
import time

import pytest

from roagent import chat_providers
from roagent.chat_providers import CodexChatProvider, ProviderCancelled, ProviderError


class FakeCodex:
    instances = []
    behavior = "interrupt"

    def __init__(self, args, **kwargs):
        assert args[1:3] == ["app-server", "--listen"]
        self.q = queue.Queue()
        self.closed = False
        self.started = threading.Event()
        self.commands = []
        self.stdin = self
        self.stdout = self
        self.instances.append(self)

    def write(self, line):
        if not line.strip():
            return
        req = json.loads(line)
        method, rid = req.get("method"), req.get("id")
        if method == "initialized":
            return
        self.commands.append(method)
        if method == "initialize":
            if self.behavior == "slow_initialize":
                threading.Timer(.35, lambda: self.q.put({"id": rid, "result": {}})).start()
            else:
                self.q.put({"id": rid, "result": {}})
        elif method == "thread/start":
            assert req["params"]["model"] == "gpt-5.6-luna"
            assert req["params"]["sandbox"] == "read-only"
            assert req["params"]["approvalPolicy"] == "never"
            assert req["params"]["ephemeral"] is True
            self.q.put({"id": rid, "result": {
                "model": "gpt-5.6-luna", "thread": {"id": "thread-fake"},
                "sandbox": {"type": "readOnly", "networkAccess": False},
                "approvalPolicy": "never",
            }})
        elif method == "turn/start":
            self.q.put({"id": rid, "result": {"turn": {"id": "turn-fake"}}})
            self.started.set()
            if self.behavior in ("completed", "reconcile", "mismatch", "slow_initialize"):
                self.q.put({"method": "item/agentMessage/delta",
                            "params": {"threadId": "other", "turnId": "turn-fake",
                                       "delta": "NOT_FROM_THIS_THREAD"}})
                self.q.put({"method": "item/agentMessage/delta",
                            "params": {"threadId": "thread-fake", "turnId": "turn-fake",
                                       "delta": ("DO" if self.behavior == "reconcile"
                                                 else "WRONG" if self.behavior == "mismatch"
                                                 else "DONE")}})
                if self.behavior in ("reconcile", "mismatch"):
                    self.q.put({"method": "item/completed", "params": {
                        "threadId": "thread-fake", "turnId": "turn-fake",
                        "item": {"type": "agentMessage", "text": "DONE"},
                    }})
                self._terminal("completed")
            elif self.behavior == "noise":
                self.q.put("this-is-an-invalid-rpc-line\n")
                self.q.put({"method": "item/agentMessage/delta",
                            "params": {"threadId": "thread-fake", "turnId": "turn-fake",
                                       "delta": "RECOVERED"}})
                self._terminal("completed")
            elif self.behavior == "paced":
                def stream_slowly():
                    for chunk in ("A", "B", "C", "D"):
                        time.sleep(.09)
                        self.q.put({"method": "item/agentMessage/delta",
                                    "params": {"threadId": "thread-fake", "turnId": "turn-fake",
                                               "delta": chunk}})
                    self._terminal("completed")
                threading.Thread(target=stream_slowly, daemon=True).start()
            elif self.behavior in (
                "read_completed", "read_in_progress", "read_wrong_turn",
                "read_completed_no_text", "read_completed_conflict", "read_failed",
            ):
                self.q.put({"method": "item/agentMessage/delta",
                            "params": {"threadId": "thread-fake", "turnId": "turn-fake",
                                       "delta": "DO"}})
            elif self.behavior == "never_end":
                self.q.put({"method": "item/agentMessage/delta",
                            "params": {"threadId": "thread-fake", "turnId": "turn-fake",
                                       "delta": "PARTIAL"}})
            elif self.behavior == "failed":
                self._terminal("failed", "private secret never display")
        elif method == "thread/read":
            assert req["params"] == {"threadId": "thread-fake", "includeTurns": True}
            if self.behavior == "read_failed":
                self.q.put({"id": rid, "error": {"code": -32600}})
            else:
                status = "inProgress" if self.behavior == "read_in_progress" else "completed"
                if self.behavior == "read_wrong_turn":
                    turn_id = "another-turn"
                else:
                    turn_id = "turn-fake"
                if self.behavior == "read_completed_no_text":
                    items = []
                elif self.behavior == "read_completed_conflict":
                    items = [{"type": "agentMessage", "text": "WRONG"}]
                else:
                    items = [{"type": "agentMessage", "text": "DONE"}]
                self.q.put({"id": rid, "result": {
                    "thread": {"id": "thread-fake",
                               "turns": [{"id": turn_id, "status": status,
                                          "items": items}]},
                }})
        elif method == "turn/interrupt":
            assert req["params"] == {"threadId": "thread-fake", "turnId": "turn-fake"}
            self.q.put({"id": rid, "result": {}})
            if self.behavior == "interrupt":
                self._terminal("interrupted")
        else:
            raise AssertionError(method)

    def _terminal(self, status, message=""):
        self.q.put({"method": "turn/completed",
                    "params": {"threadId": "thread-fake", "turn": {
                        "id": "turn-fake", "status": status,
                        "error": {"message": message} if message else None,
                    }}})

    def flush(self):
        pass

    def __iter__(self):
        while True:
            value = self.q.get(timeout=5)
            if value is None:
                return
            yield value if isinstance(value, str) else json.dumps(value) + "\n"

    def poll(self):
        return 0 if self.closed else None

    def terminate(self):
        self.closed = True
        self.q.put(None)

    def wait(self, timeout=None):
        return 0

    def kill(self):
        self.terminate()

    def close(self):
        pass


@pytest.fixture()
def wire(monkeypatch, tmp_path):
    FakeCodex.instances.clear()
    FakeCodex.behavior = "interrupt"
    monkeypatch.setattr(chat_providers, "_codex_executable",
                        lambda: str(tmp_path / "codex.exe"))
    monkeypatch.setattr(chat_providers.subprocess, "Popen", FakeCodex)
    return FakeCodex


def run(worker, tmp_path, chunks):
    return worker.generate(
        worktree=str(tmp_path), model="codex/gpt-5.6-luna",
        text="test", history=[], thread_id=None,
        on_delta=chunks.append, on_thread=lambda _: None,
    )


def test_stop_requires_owned_codex_turn_terminal(wire, tmp_path):
    worker = CodexChatProvider()
    outcomes = []
    def run_thread():
        try:
            outcomes.append(run(worker, tmp_path, []))
        except Exception as e:
            outcomes.append(e)
    thread = threading.Thread(target=run_thread)
    thread.start()
    try:
        until = time.monotonic() + 3
        while time.monotonic() < until and (
                not wire.instances or not wire.instances[0].started.is_set()):
            time.sleep(.01)
        assert wire.instances[0].started.is_set()
        worker.cancel()
        thread.join(4)
        assert not thread.is_alive()
        assert len(outcomes) == 1 and isinstance(outcomes[0], ProviderCancelled)
        assert wire.instances[0].commands.count("turn/interrupt") == 1
        assert wire.instances[0].closed
    finally:
        worker.close()
        thread.join(1)


def test_codex_stream_filters_other_thread(wire, tmp_path):
    wire.behavior = "completed"
    output = []
    assert run(CodexChatProvider(), tmp_path, output) == "DONE"
    assert output == ["DONE"]
    assert wire.instances[0].closed


def test_codex_reconciles_final_item_after_partial_stream(wire, tmp_path):
    wire.behavior = "reconcile"
    chunks = []
    assert run(CodexChatProvider(), tmp_path, chunks) == "DONE"
    assert chunks == ["DO", "NE"]


def test_codex_does_not_complete_on_conflicting_final_item(wire, tmp_path):
    from roagent.chat_providers import ProviderOutcomeUnknown
    wire.behavior = "mismatch"
    with pytest.raises(ProviderOutcomeUnknown):
        run(CodexChatProvider(), tmp_path, [])


def test_invalid_rpc_line_does_not_drop_later_terminal_confirmation(wire, tmp_path):
    wire.behavior = "noise"
    worker = CodexChatProvider()
    output = []
    result = []
    finished = threading.Event()

    def process():
        try:
            result.append(run(worker, tmp_path, output))
        except Exception as error:
            result.append(error)
        finally:
            finished.set()

    thread = threading.Thread(target=process, daemon=True)
    thread.start()
    try:
        assert finished.wait(2.0), "Reader abandoned the following valid RPC terminal frame"
        assert result == ["RECOVERED"]
        assert output == ["RECOVERED"]
    finally:
        worker.close()
        thread.join(.3)


def test_codex_paced_long_turn_uses_idle_not_fixed_short_deadline(wire, tmp_path):
    wire.behavior = "paced"
    worker = CodexChatProvider(turn_idle_seconds=.18, turn_max_seconds=2.0)
    output = []
    assert run(worker, tmp_path, output) == "ABCD"
    assert output == ["A", "B", "C", "D"]


def test_codex_slow_initialize_waits_for_authoritative_rpc_reply(wire, tmp_path):
    wire.behavior = "slow_initialize"
    output = []
    assert run(CodexChatProvider(), tmp_path, output) == "DONE"
    assert output == ["DONE"]
    assert wire.instances[0].commands.count("turn/start") == 1


def test_codex_no_terminal_progress_expires_bounded_without_resend(wire, tmp_path):
    from roagent.chat_providers import ProviderOutcomeUnknown

    wire.behavior = "never_end"
    worker = CodexChatProvider(turn_idle_seconds=.25, turn_max_seconds=1.0)
    before = time.monotonic()
    with pytest.raises(ProviderOutcomeUnknown):
        run(worker, tmp_path, [])
    assert time.monotonic() - before < 2.0
    assert wire.instances[0].commands.count("turn/start") == 1
    assert wire.instances[0].closed


def test_codex_restores_completed_turn_by_read_only_status_without_resend(wire, tmp_path):
    wire.behavior = "read_completed"
    worker = CodexChatProvider(
        turn_idle_seconds=.65, turn_max_seconds=2,
        status_probe_seconds=.10,
    )
    output = []
    assert run(worker, tmp_path, output) == "DONE"
    assert output == ["DO", "NE"]
    assert wire.instances[0].commands.count("turn/start") == 1
    assert wire.instances[0].commands.count("thread/read") >= 1


@pytest.mark.parametrize("behavior", [
    "read_in_progress", "read_wrong_turn", "read_completed_no_text",
    "read_completed_conflict", "read_failed",
])
def test_unconfirmed_thread_read_never_forces_success_or_resend(wire, tmp_path, behavior):
    from roagent.chat_providers import ProviderOutcomeUnknown

    wire.behavior = behavior
    worker = CodexChatProvider(
        turn_idle_seconds=.45, turn_max_seconds=1.4,
        status_probe_seconds=.08,
    )
    output = []
    with pytest.raises(ProviderOutcomeUnknown):
        run(worker, tmp_path, output)
    assert output == ["DO"]
    assert wire.instances[0].commands.count("turn/start") == 1
    assert wire.instances[0].commands.count("thread/read") >= 1


def test_codex_failure_does_not_expose_upstream_secret(wire, tmp_path):
    wire.behavior = "failed"
    with pytest.raises(ProviderError) as caught:
        run(CodexChatProvider(), tmp_path, [])
    assert caught.value.code == "provider_failed"
    assert "secret" not in str(caught.value).lower()
    assert wire.instances[0].closed
