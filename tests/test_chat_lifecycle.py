"""Chat turn lifecycle: exact ownership, cancellation, shutdown and late results.

No paid model calls, credential changes or production database writes.
"""
from __future__ import annotations

import threading
import time

import pytest
from fastapi.testclient import TestClient

from roagent import omp_rpc
from roagent.api import create_app
from roagent.chat_credentials import ChatCredentials
from roagent.chat_providers import ProviderCancelled, ProviderOutcomeUnknown
from roagent.chat_store import ChatError, ChatRuntime


class ControlledProvider:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.released = threading.Event()
        self.cancelled = threading.Event()
        self.closed = threading.Event()

    def generate(self, *, on_delta, **_):
        self.started.set()
        assert self.released.wait(4), "test controller did not release provider"
        if self.cancelled.is_set():
            raise ProviderCancelled()
        on_delta("late completed output")
        return "late completed output"

    def cancel(self):
        self.cancelled.set()
        self.released.set()

    def close(self):
        self.closed.set()
        self.released.set()


def _wait(runtime, conversation, expected=None):
    for _ in range(250):
        last = runtime.get(conversation)["turns"][-1]
        if expected and last["status"] == expected:
            return last
        if not expected and last["status"] in {"cancelled", "failed", "completed", "unknown"}:
            return last
        time.sleep(.012)
    raise AssertionError(f"Turn did not reach {expected or 'terminal'} state")


def _create(tmp_path, provider_factory):
    return ChatRuntime(
        tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "secrets"),
        provider_factory=provider_factory,
    )


def test_explicit_omp_stop_is_idempotent_and_never_claims_success(tmp_path):
    provider = ControlledProvider()
    runtime = _create(tmp_path, lambda _: provider)
    conversation = runtime.create_conversation(
        provider="omp_cli", worktree=str(tmp_path),
        model_provider="deepseek", model_id="deepseek-flash",
    )
    submitted = runtime.send(conversation["id"], request_id="stop-test-0001", text="stop")
    assert provider.started.wait(2)
    pending = runtime.stop(conversation["id"], submitted["id"])
    assert pending["status"] in {"cancelling", "cancelled"}
    replay = runtime.stop(conversation["id"], submitted["id"])
    assert replay["status"] in {"cancelling", "cancelled"}
    settled = _wait(runtime, conversation["id"], "cancelled")
    assert settled["error_code"] == "user_cancelled"
    events = runtime.events(conversation["id"], 0)
    assert sum(event["kind"] == "cancelling" for event in events) == 1
    assert sum(event["kind"] == "cancelled" for event in events) == 1
    assert not any(event["kind"] == "completed" for event in events)
    runtime.close()


def test_one_conversation_cannot_stop_another_turn(tmp_path):
    provider = ControlledProvider()
    runtime = _create(tmp_path, lambda _: provider)
    one = runtime.create_conversation(provider="omp_cli", worktree=str(tmp_path))
    two = runtime.create_conversation(provider="omp_cli", worktree=str(tmp_path))
    sent = runtime.send(one["id"], request_id="stop-cross-0001", text="one")
    assert provider.started.wait(2)
    with pytest.raises(ChatError):
        runtime.stop(two["id"], sent["id"])
    assert runtime.stop(one["id"], sent["id"])["status"] in {"cancelling", "cancelled"}
    assert _wait(runtime, one["id"])["status"] == "cancelled"
    runtime.close()


def test_close_fences_late_thread_and_terminates_only_owned_provider(tmp_path):
    provider = ControlledProvider()
    runtime = _create(tmp_path, lambda _: provider)
    conversation = runtime.create_conversation(provider="omp_cli", worktree=str(tmp_path))
    runtime.send(conversation["id"], request_id="shutdown-0001", text="quit")
    assert provider.started.wait(2)
    runtime.close()
    assert provider.closed.is_set()
    assert _wait(runtime, conversation["id"])["status"] == "unknown"
    events = runtime.events(conversation["id"], 0)
    assert sum(e["kind"] == "unknown" for e in events) == 1
    assert not any(e["kind"] == "completed" for e in events)
    with pytest.raises(ChatError):
        runtime.send(conversation["id"], request_id="shutdown-0002", text="not allowed")


def test_stop_during_provider_registration_is_not_lost(tmp_path):
    gate = threading.Event()
    entering = threading.Event()
    provider = ControlledProvider()

    def factory(_):
        entering.set()
        assert gate.wait(3)
        return provider

    runtime = _create(tmp_path, factory)
    conversation = runtime.create_conversation(provider="omp_cli", worktree=str(tmp_path))
    sent = runtime.send(conversation["id"], request_id="registration-0001", text="stop")
    assert entering.wait(2)
    stopped = runtime.stop(conversation["id"], sent["id"])
    assert stopped["status"] in {"cancelling", "cancelled"}
    gate.set()
    assert _wait(runtime, conversation["id"])["status"] == "cancelled"
    assert provider.cancelled.is_set()
    runtime.close()


def test_local_stop_route_rejects_remote_or_cross_site_and_does_not_write_tasks(
    tmp_path, monkeypatch,
):
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    controlled = ControlledProvider()
    from roagent import local_terminal
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda _: str(tmp_path))
    app = create_app(tmp_path / "runtime.sqlite3", chat_provider_factory=lambda _: controlled)
    with TestClient(app, client=("127.0.0.1", 8234)) as client:
        runtime_events = client.get("/events").json()
        assert client.post("/studio/chat/conversations/a/turns/b/stop").status_code == 403
        access = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": access}
        create = client.post("/studio/chat/conversations", headers=headers,
                             json={"provider":"omp_cli", "worktree":str(tmp_path)})
        assert create.status_code == 200
        conversation = create.json()["id"]
        send = client.post(f"/studio/chat/conversations/{conversation}/turns",
                           headers=headers,json={"request_id":"stop-api-0001","text":"one"})
        assert send.status_code == 200
        turn = send.json()["id"]
        assert controlled.started.wait(2)
        route = f"/studio/chat/conversations/{conversation}/turns/{turn}/stop"
        assert client.post(route, headers={**headers,
                           "Origin":"https://malicious.example"}).status_code == 403
        response = client.post(route, headers=headers)
        assert response.status_code == 200
        assert response.json()["status"] in {"cancelling","cancelled"}
        assert _wait(client.app.state.chat_runtime,conversation)["status"] == "cancelled"
        assert client.get("/events").json() == runtime_events


def test_confirmed_completion_wins_race_against_stop_request(tmp_path):
    class CompletedProvider(ControlledProvider):
        def generate(self, *, on_delta, **_):
            self.started.set()
            assert self.released.wait(3)
            # The model's completion was already authoritative when stop arrived.
            on_delta("completed")
            return "completed"

    provider = CompletedProvider()
    runtime = _create(tmp_path, lambda _: provider)
    conv = runtime.create_conversation(provider="omp_cli", worktree=str(tmp_path))
    sent = runtime.send(conv["id"], request_id="race-completed-001", text="done")
    assert provider.started.wait(2)
    assert runtime.stop(conv["id"], sent["id"])["status"] in ("cancelling", "completed")
    last = _wait(runtime, conv["id"])
    assert last["status"] == "completed"
    assert last["reply"] == "completed"
    assert not any(item["kind"] == "cancelled" for item in runtime.events(conv["id"], 0))
    runtime.close()


def test_omp_abort_ack_without_terminal_does_not_count_as_cancelled(monkeypatch, tmp_path):
    class AckOnlyRpc:
        instances = []

        def __init__(self, *, cwd=None):
            self.queue = []
            self.mutex = threading.Lock()
            self.started = threading.Event()
            self.closed = False
            self.abort_count = 0
            self.instances.append(self)

        def request(self, name, **data):
            if name == "set_model":
                return {"provider": data["provider"], "id": data["modelId"]}
            if name == "get_state":
                return {"model": {"provider": "deepseek", "id": "deepseek-flash"}}
            if name == "set_auto_retry":
                return {}
            raise AssertionError(name)

        def send(self, name, **_):
            if name == "prompt":
                self.started.set()
                with self.mutex:
                    self.queue.append({"type": "response", "id": "prompt-1", "success": True})
                return "prompt-1"
            if name == "abort":
                self.abort_count += 1
                with self.mutex:
                    self.queue.append({"type": "response", "id": "abort-1", "success": True})
                return "abort-1"
            raise AssertionError(name)

        def next(self, timeout):
            with self.mutex:
                if self.queue:
                    return self.queue.pop(0)
            if self.abort_count:
                # The abort write was acknowledged but no terminal evidence.
                raise omp_rpc.OmpRpcError("OMP RPC 连接中断")
            time.sleep(min(.03, timeout))
            raise omp_rpc.OmpRpcError("OMP RPC 响应超时")

        def close(self):
            self.closed = True

    monkeypatch.setattr(omp_rpc, "OmpRpcSession", AckOnlyRpc)
    provider = omp_rpc.OmpChatProvider()
    errors = []

    def run():
        try:
            provider.generate(
                worktree=str(tmp_path), model="deepseek/deepseek-flash",
                text="stop?", history=[], thread_id=None,
                on_delta=lambda _: None, on_thread=lambda _: None,
            )
        except Exception as exc:
            errors.append(exc)

    worker = threading.Thread(target=run)
    worker.start()
    try:
        for _ in range(150):
            if AckOnlyRpc.instances and AckOnlyRpc.instances[0].started.is_set():
                break
            time.sleep(.01)
        assert AckOnlyRpc.instances[0].started.is_set()
        provider.cancel()
        worker.join(4)
        assert not worker.is_alive()
        assert len(errors) == 1
        assert isinstance(errors[0], ProviderOutcomeUnknown)
        assert AckOnlyRpc.instances[0].abort_count == 1
        assert AckOnlyRpc.instances[0].closed
    finally:
        provider.close()
        worker.join(2)


def test_omp_process_abort_requires_terminal_abort_not_command_ack(monkeypatch, tmp_path):
    class FakeAbortRpc:
        instances = []
        def __init__(self, *, cwd=None):
            self.inbox = []
            self.mutex = threading.Lock()
            self.started = threading.Event()
            self.closed = False
            self.abort_count = 0
            self.instances.append(self)

        def request(self, method, **fields):
            if method == "set_model":
                return {"provider":fields["provider"],"id":fields["modelId"]}
            if method == "get_state":
                return {"model":{"provider":"deepseek","id":"deepseek-flash"}}
            if method == "set_auto_retry":
                assert fields["enabled"] is False
                return {}
            raise AssertionError(method)

        def send(self, method, **fields):
            if method == "prompt":
                self.started.set()
                with self.mutex:
                    self.inbox.append({"type":"response","id":"prompt-1",
                                       "success":True,"command":"prompt"})
                return "prompt-1"
            if method == "abort":
                self.abort_count += 1
                with self.mutex:
                    self.inbox.extend([
                        {"type":"response","id":"abort-1","success":True,"command":"abort"},
                        {"type":"agent_end","messages":[{"role":"assistant",
                                                          "stopReason":"aborted"}]},
                    ])
                return "abort-1"
            raise AssertionError(method)

        def next(self, timeout):
            deadline=time.monotonic()+timeout
            while time.monotonic()<deadline:
                with self.mutex:
                    if self.inbox:
                        return self.inbox.pop(0)
                time.sleep(.01)
            raise omp_rpc.OmpRpcError("OMP RPC 响应超时")

        def close(self):
            self.closed = True

    monkeypatch.setattr(omp_rpc, "OmpRpcSession", FakeAbortRpc)
    provider = omp_rpc.OmpChatProvider()
    terminal = []

    def run():
        try:
            provider.generate(
                worktree=str(tmp_path), model="deepseek/deepseek-flash",
                text="test", history=[], thread_id=None,
                on_delta=lambda _: None, on_thread=lambda _: None,
            )
        except Exception as exc:
            terminal.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    try:
        for _ in range(200):
            if FakeAbortRpc.instances and FakeAbortRpc.instances[0].started.is_set():
                break
            time.sleep(.01)
        assert FakeAbortRpc.instances[0].started.is_set()
        provider.cancel()
        thread.join(timeout=4)
        assert not thread.is_alive()
        assert len(terminal) == 1
        assert isinstance(terminal[0], ProviderCancelled)
        assert FakeAbortRpc.instances[0].abort_count == 1
        assert FakeAbortRpc.instances[0].closed
    finally:
        provider.close()
        thread.join(timeout=2)
