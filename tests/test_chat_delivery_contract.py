"""Chat send invariants: creation idempotency and complete provider output.

All tests use disposable SQLite and fake providers; no account or network calls.
"""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from roagent.api import create_app
from roagent.chat_credentials import ChatCredentials
from roagent.chat_store import ChatError, ChatRuntime


class PartialStream:
    def __init__(self, result: str, delta: str):
        self.result = result
        self.delta = delta
        self.calls = 0

    def generate(self, *, on_delta, **kwargs):
        self.calls += 1
        if self.delta:
            on_delta(self.delta)
        return self.result


def _await_turn(runtime, conv_id):
    for _ in range(180):
        turns = runtime.get(conv_id)["turns"]
        if turns and turns[-1]["status"] in ("completed", "unknown", "failed"):
            return turns[-1]
        time.sleep(.012)
    raise AssertionError("Turn did not reach terminal state")


def test_new_conversation_post_retry_has_one_durable_identity(tmp_path):
    runtime = ChatRuntime(tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "settings"))
    try:
        first = runtime.create_conversation(
            provider="codex", worktree=str(tmp_path),
            model_provider="codex", model_id="gpt-5.6-luna",
            create_request_id="create-network-lost-0001",
        )
        replay = runtime.create_conversation(
            provider="codex", worktree=str(tmp_path),
            model_provider="codex", model_id="gpt-5.6-luna",
            create_request_id="create-network-lost-0001",
        )
        assert first["id"] == replay["id"]
        assert len(runtime.conversations()) == 1
        with pytest.raises(ChatError):
            runtime.create_conversation(
                provider="openai_api", worktree=str(tmp_path),
                create_request_id="create-network-lost-0001",
            )
        with pytest.raises(ChatError):
            runtime.create_conversation(
                provider="codex", worktree=str(tmp_path),
                model_provider="codex", model_id="gpt-6-sol",
                create_request_id="create-network-lost-0001",
            )
    finally:
        runtime.close()


def test_http_conversation_create_lost_ack_retry_reuses_server_record(tmp_path, monkeypatch):
    from roagent import local_terminal

    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda _: str(tmp_path))
    with TestClient(
        create_app(tmp_path / "runtime.sqlite3"), client=("127.0.0.1", 8134),
    ) as client:
        ticket = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": ticket}
        payload = {
            "provider": "codex", "worktree": str(tmp_path),
            "model_provider": "codex", "model_id": "gpt-5.6-luna",
            "request_id": "create-http-lost-ack-0001",
        }
        first = client.post("/studio/chat/conversations", headers=headers, json=payload)
        assert first.status_code == 200
        second = client.post("/studio/chat/conversations", headers=headers, json=payload)
        assert second.status_code == 200
        assert second.json()["id"] == first.json()["id"]
        assert len(client.get("/studio/chat/conversations", headers=headers).json()) == 1
        conflicting = client.post("/studio/chat/conversations", headers=headers, json={
            **payload, "model_id": "gpt-6-sol",
        })
        assert conflicting.status_code == 409


def test_complete_provider_result_fills_missing_final_text_suffix(tmp_path):
    provider = PartialStream("Hello complete", "Hello")
    path = tmp_path / "chat.sqlite3"
    runtime = ChatRuntime(
        path, ChatCredentials(tmp_path / "settings"), provider_factory=lambda _: provider,
    )
    conv = runtime.create_conversation(provider="openai_api", worktree=str(tmp_path))
    accepted = runtime.send(conv["id"], request_id="send-network-ack-lost-0001", text="Hello?")
    replay = runtime.send(conv["id"], request_id="send-network-ack-lost-0001", text="Hello?")
    assert accepted["id"] == replay["id"]
    final = _await_turn(runtime, conv["id"])
    assert final["status"] == "completed"
    assert final["reply"] == "Hello complete"
    assert provider.calls == 1
    runtime.close()


def test_conflicting_stream_and_final_result_never_claim_completion(tmp_path):
    provider = PartialStream("actual complete", "wrong stream")
    runtime = ChatRuntime(
        tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "settings"),
        provider_factory=lambda _: provider,
    )
    conv = runtime.create_conversation(provider="openai_api", worktree=str(tmp_path))
    runtime.send(conv["id"], request_id="bad-stream-0001", text="test")
    final = _await_turn(runtime, conv["id"])
    assert final["status"] == "unknown"
    assert final["error_code"] == "outcome_unknown"
    assert "completed" not in [row["kind"] for row in runtime.events(conv["id"], 0)]
    runtime.close()


@pytest.mark.parametrize("result,expected_code", [
    ("", "empty_output"),
    (None, "empty_output"),
])
def test_no_reply_cannot_set_success(tmp_path, result, expected_code):
    provider = PartialStream(result, "")
    runtime = ChatRuntime(
        tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "settings"),
        provider_factory=lambda _: provider,
    )
    conv = runtime.create_conversation(provider="openai_api", worktree=str(tmp_path))
    runtime.send(conv["id"], request_id="empty-result-0001", text="test")
    final = _await_turn(runtime, conv["id"])
    assert final["status"] == "failed"
    assert final["error_code"] == expected_code
    runtime.close()
