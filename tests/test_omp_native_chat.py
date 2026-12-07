"""Native OMP-backed Chat contract. Synthetic RPC; no model calls or OAuth writes."""
from __future__ import annotations

import threading
import time

import pytest

from roagent import omp_rpc
from roagent.chat_providers import ProviderCancelled, ProviderError, ProviderOutcomeUnknown


class FakeNativeSession:
    instances = []
    behavior = "success"

    def __init__(self, *, cwd=None, session_dir=None):
        assert session_dir is not None
        self.cwd, self.session_dir = cwd, session_dir
        self.calls = []
        self.queue = []
        self.closed = False
        self.__class__.instances.append(self)

    def request(self, command, *, timeout=22, **kwargs):
        self.calls.append((command, kwargs))
        if command == "open_session":
            assert kwargs["sessionDir"] == self.session_dir
            assert kwargs["provider"] == "openai-codex"
            assert kwargs["modelId"] == "gpt-5.6-luna"
            return {
                "cancelled": False, "resumed": False, "sessionId": "native-session",
                "sessionFile": self.session_dir + "/session.jsonl",
            }
        if command == "get_state":
            return {
                "model": {"provider": "openai-codex", "id": "gpt-5.6-luna"},
                "sessionId": "native-session",
                "sessionFile": self.session_dir + "/session.jsonl",
            }
        if command == "set_auto_retry":
            assert kwargs["enabled"] is False
            return {}
        if command == "get_last_assistant_text":
            return {"text": "HELLO" if self.behavior != "mismatch" else "OTHER"}
        raise AssertionError(command)

    def send(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if command == "prompt":
            assert kwargs["message"] == "Actual new message"
            self.queue = [
                {"type": "response", "id": "id-1", "command": "prompt", "success": True,
                 "data": {"agentInvoked": True}},
                {"type": "message_update",
                 "assistantMessageEvent": {"type": "text_delta", "delta": "HEL"}},
                {"type": "message_update",
                 "assistantMessageEvent": {"type": "text_delta", "delta": "LO"}},
            ]
            if self.behavior == "ack_without_data":
                # Actual OMP 18.8.9 emits success=True without a data payload
                # when the prompt is admitted. It must not be treated as refusal.
                self.queue[0] = {
                    "type": "response", "id": "id-1",
                    "command": "prompt", "success": True,
                }
            elif self.behavior == "ack_without_agent_field":
                self.queue[0]["data"] = {}
            elif self.behavior == "ack_agent_not_invoked":
                self.queue[0]["data"] = {"agentInvoked": False}
            elif self.behavior == "ack_refused":
                self.queue[0] = {
                    "type": "response", "id": "id-1",
                    "command": "prompt", "success": False,
                }
            if self.behavior == "no_current_text":
                self.queue = [self.queue[0]]
            elif self.behavior == "final_message_only":
                self.queue = [self.queue[0], {
                    "type": "message_end",
                    "message": {
                        "role": "assistant",
                        "content": [{"type": "text", "text": "HELLO"}],
                    },
                }]
            if self.behavior in (
                "success", "mismatch", "no_current_text", "final_message_only",
                "unsettled_then_settle", "unsettled_no_settle",
                "ack_without_data", "ack_without_agent_field",
                "ack_agent_not_invoked", "ack_refused",
            ):
                self.queue.append({
                    "type": "prompt_result", "id": "id-1", "agentInvoked": True,
                    "status": "completed",
                    "sessionSettled": self.behavior not in (
                        "unsettled_then_settle", "unsettled_no_settle",
                    ),
                })
                if self.behavior == "unsettled_then_settle":
                    self.queue.append({"type": "session_settled"})
            elif self.behavior == "other":
                self.queue.append({
                    "type": "prompt_result", "id": "stale-id", "agentInvoked": True,
                    "status": "completed", "sessionSettled": True,
                })
            elif self.behavior in ("error", "error_auth", "error_rate", "error_network"):
                code = {"error_auth": 401, "error_rate": 429, "error_network": 503}.get(
                    self.behavior
                )
                self.queue.append({
                    "type": "prompt_result", "id": "id-1", "agentInvoked": True,
                    "status": "error",
                    "error": {"message": "secret upstream", "httpStatus": code},
                })
            elif self.behavior == "wait_for_abort":
                self.queue.clear()
            return "id-1"
        if command == "abort":
            self.queue.append({
                "type": "prompt_result", "id": "id-1", "agentInvoked": True,
                "status": "aborted", "sessionSettled": True,
            })
            return "abort-id"
        raise AssertionError(command)

    def next(self, timeout):
        if self.queue:
            return self.queue.pop(0)
        time.sleep(min(timeout, .015))
        raise omp_rpc.OmpRpcError("OMP RPC 响应超时")

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def setup_fake(monkeypatch):
    FakeNativeSession.instances.clear()
    FakeNativeSession.behavior = "success"
    monkeypatch.setattr(omp_rpc, "OmpRpcSession", FakeNativeSession)


def run(worker, tmp_path, chunks):
    return worker.generate(
        worktree=str(tmp_path), model="openai-codex/gpt-5.6-luna",
        text="Actual new message", history=[
            {"role": "user", "content": "old turn"},
            {"role": "assistant", "content": "old reply"},
        ], thread_id=str(tmp_path / "native-sessions" / "chat-1"),
        on_delta=chunks.append, on_thread=lambda _: None,
    )


@pytest.mark.parametrize("behavior", [
    "ack_without_data", "ack_without_agent_field",
])
def test_native_omp_accepts_successful_ack_without_agent_invoked_field(
    tmp_path, behavior,
):
    from roagent.omp_native_chat import OmpNativeChatProvider

    FakeNativeSession.behavior = behavior
    chunks = []
    assert run(OmpNativeChatProvider(), tmp_path, chunks) == "HELLO"
    assert chunks == ["HEL", "LO"]
    assert [method for method, _ in FakeNativeSession.instances[0].calls].count(
        "prompt"
    ) == 1


@pytest.mark.parametrize("behavior", ["ack_agent_not_invoked", "ack_refused"])
def test_native_omp_does_not_override_explicit_model_rejection(tmp_path, behavior):
    from roagent.omp_native_chat import OmpNativeChatProvider

    FakeNativeSession.behavior = behavior
    with pytest.raises(ProviderError) as error:
        run(OmpNativeChatProvider(), tmp_path, [])
    assert error.value.code == "provider_failed"


def test_native_omp_completed_prompt_uses_correlated_result_and_omp_session(tmp_path):
    from roagent.omp_native_chat import OmpNativeChatProvider
    chunks = []
    assert run(OmpNativeChatProvider(), tmp_path, chunks) == "HELLO"
    assert chunks == ["HEL", "LO"]
    rpc = FakeNativeSession.instances[0]
    assert rpc.closed
    assert [command for command, _ in rpc.calls] == [
        "open_session", "get_state", "set_auto_retry", "prompt", "get_last_assistant_text",
    ]
    assert "old turn" not in str(rpc.calls)


@pytest.mark.parametrize("behavior,exc", [
    ("other", ProviderOutcomeUnknown),
    ("mismatch", ProviderOutcomeUnknown),
    ("error", ProviderError),
])
def test_native_omp_does_not_accept_stale_or_conflicting_completion(
    tmp_path, behavior, exc,
):
    from roagent.omp_native_chat import OmpNativeChatProvider
    FakeNativeSession.behavior = behavior
    with pytest.raises(exc):
        run(OmpNativeChatProvider(idle_seconds=.2, max_seconds=.5), tmp_path, [])
    rpc = FakeNativeSession.instances[0]
    assert rpc.closed
    assert [cmd for cmd, _ in rpc.calls].count("prompt") == 1


@pytest.mark.parametrize("behavior,expected_code", [
    ("error_auth", "authentication_failed"),
    ("error_rate", "rate_limited"),
    ("error_network", "network_unavailable"),
])
def test_native_omp_structured_http_error_maps_to_safe_user_code(
    tmp_path, behavior, expected_code,
):
    from roagent.omp_native_chat import OmpNativeChatProvider

    FakeNativeSession.behavior = behavior
    with pytest.raises(ProviderError) as error:
        run(OmpNativeChatProvider(), tmp_path, [])
    assert error.value.code == expected_code
    assert "secret upstream" not in str(error.value)


def test_native_omp_cannot_reuse_old_assistant_text_for_empty_new_turn(tmp_path):
    from roagent.omp_native_chat import OmpNativeChatProvider

    FakeNativeSession.behavior = "no_current_text"
    with pytest.raises(ProviderOutcomeUnknown):
        run(OmpNativeChatProvider(idle_seconds=.2, max_seconds=.5), tmp_path, [])


def test_native_omp_reconciles_final_message_with_no_stream_delta(tmp_path):
    from roagent.omp_native_chat import OmpNativeChatProvider

    FakeNativeSession.behavior = "final_message_only"
    chunks = []
    assert run(OmpNativeChatProvider(), tmp_path, chunks) == "HELLO"
    assert chunks == ["HELLO"]


def test_native_omp_waits_for_background_work_session_settlement(tmp_path):
    from roagent.omp_native_chat import OmpNativeChatProvider

    FakeNativeSession.behavior = "unsettled_then_settle"
    assert run(OmpNativeChatProvider(), tmp_path, []) == "HELLO"


def test_native_omp_never_claims_done_if_session_not_settled(tmp_path):
    from roagent.omp_native_chat import OmpNativeChatProvider

    FakeNativeSession.behavior = "unsettled_no_settle"
    with pytest.raises(ProviderOutcomeUnknown):
        run(OmpNativeChatProvider(idle_seconds=.2, max_seconds=.5), tmp_path, [])


def test_native_omp_conversation_reopens_same_omp_owned_session(tmp_path):
    from roagent.chat_credentials import ChatCredentials
    from roagent.chat_store import ChatRuntime

    runtime = ChatRuntime(
        tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "settings"),
    )
    try:
        conv = runtime.create_conversation(
            provider="omp_native", worktree=str(tmp_path),
            model_provider="openai-codex", model_id="gpt-5.6-luna",
        )
        assert conv["provider_thread"].startswith(str(tmp_path))
        assert conv["provider_thread"].endswith(conv["id"])
        for i in (1, 2):
            runtime.send(
                conv["id"], request_id=f"native-send-{i:05d}",
                text="Actual new message",
            )
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                turns = runtime.get(conv["id"])["turns"]
                if len(turns) == i and turns[-1]["status"] == "completed":
                    break
                time.sleep(.01)
            else:
                raise AssertionError("OMP Chat turn failed to complete")
        assert len(FakeNativeSession.instances) == 2
        assert all(
            item.session_dir == conv["provider_thread"]
            for item in FakeNativeSession.instances
        )
        assert [turn["reply"] for turn in runtime.get(conv["id"])["turns"]] == [
            "HELLO", "HELLO",
        ]
        assert all(
            [cmd for cmd, _ in rpc.calls].count("prompt") == 1
            for rpc in FakeNativeSession.instances
        )
    finally:
        runtime.close()


def test_native_omp_rejects_rebound_session_file_before_launch(tmp_path):
    import sqlite3

    from roagent.chat_credentials import ChatCredentials
    from roagent.chat_store import ChatRuntime

    runtime = ChatRuntime(tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "settings"))
    try:
        conv = runtime.create_conversation(
            provider="omp_native", worktree=str(tmp_path),
            model_provider="openai-codex", model_id="gpt-5.6-luna",
        )
        with sqlite3.connect(tmp_path / "chat.sqlite3") as db:
            db.execute(
                "UPDATE chat_conversations SET provider_thread=? WHERE id=?",
                (str(tmp_path / "outside-user-session"), conv["id"]),
            )
        runtime.send(
            conv["id"], request_id="native-boundary-0001",
            text="Actual new message",
        )
        until = time.monotonic() + 2
        while time.monotonic() < until:
            status = runtime.get(conv["id"])["turns"][-1]["status"]
            if status in {"unknown", "failed", "completed"}:
                break
            time.sleep(.01)
        assert status == "failed"
        assert FakeNativeSession.instances == []
    finally:
        runtime.close()


def test_http_opt_in_creates_omp_native_conversation_idempotently(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from roagent import local_terminal
    from roagent.api import create_app

    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda _: str(tmp_path))
    with TestClient(
        create_app(tmp_path / "runtime.sqlite3"),
        client=("127.0.0.1", 8134),
    ) as client:
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        capabilities = client.get("/studio/chat/config", headers=headers)
        assert capabilities.status_code == 200
        assert capabilities.json()["omp_native_protocol_version"] == 2
        payload = {
            "provider": "omp_native", "worktree": str(tmp_path),
            "model_provider": "openai-codex", "model_id": "gpt-5.6-luna",
            "request_id": "native-create-0001",
        }
        first = client.post("/studio/chat/conversations", headers=headers, json=payload)
        assert first.status_code == 200
        body = first.json()
        assert body["provider"] == "omp_native"
        assert "omp-native-sessions" in body["provider_thread"]
        assert body["provider_thread"].endswith(body["id"])
        same = client.post("/studio/chat/conversations", headers=headers, json=payload)
        assert same.status_code == 200
        assert same.json()["id"] == body["id"]
        rejected = client.post(
            "/studio/chat/conversations", headers=headers,
            json={**payload, "model_id": "different-model"},
        )
        assert rejected.status_code == 409
        missing = client.post(
            "/studio/chat/conversations", headers=headers,
            json={**payload, "request_id": "native-no-model-0002",
                  "model_provider": None, "model_id": None},
        )
        assert missing.status_code == 409


def test_native_omp_abort_requires_matching_prompt_result(tmp_path):
    from roagent.omp_native_chat import OmpNativeChatProvider
    FakeNativeSession.behavior = "wait_for_abort"
    worker = OmpNativeChatProvider(idle_seconds=.5, max_seconds=2)
    outcome = []
    finished = threading.Event()

    def call():
        try:
            outcome.append(run(worker, tmp_path, []))
        except Exception as error:
            outcome.append(error)
        finally:
            finished.set()

    thread = threading.Thread(target=call, daemon=True)
    thread.start()
    try:
        until = time.monotonic() + 1
        while time.monotonic() < until and (
            not FakeNativeSession.instances or
            "prompt" not in [cmd for cmd, _ in FakeNativeSession.instances[0].calls]
        ):
            time.sleep(.01)
        assert FakeNativeSession.instances
        worker.cancel()
        assert finished.wait(2.0)
        assert len(outcome) == 1 and isinstance(outcome[0], ProviderCancelled)
        assert [cmd for cmd, _ in FakeNativeSession.instances[0].calls].count("abort") == 1
    finally:
        worker.close()
        thread.join(.2)
