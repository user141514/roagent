from __future__ import annotations

import time

import pytest

from roagent.chat_credentials import ChatCredentials
from roagent.chat_store import ChatError, ChatRuntime


def credentials(tmp_path):
    class Credentials(ChatCredentials):
        def get_settings(self):
            return {
                "model": "test-model", "base_url": "https://model.example/v1",
                "api_protocol": "chat_completions", "api_key_configured": True,
            }

        def api_key(self):
            return "never-store-this"
    return Credentials(tmp_path)


class Model:
    created = []

    def __init__(self, **kwargs):
        self.calls = 0
        self.kwargs = kwargs
        self.created.append(self)

    def close(self):
        pass

    def generate(self, **kw):
        self.calls += 1
        if self.calls == 1:
            assert all(t["name"] != "delegate" for t in kw["tools"])
            return {"role": "assistant", "stopReason": "toolUse", "content": [{
                "type": "toolCall", "id": "call1", "name": "read_workspace_file",
                "arguments": {"path": "note.txt"},
            }]}
        assert "confirmed" in kw["messages"][-1]["content"][0]["text"]
        kw["on_delta"]("confirmed")
        return {"role": "assistant", "stopReason": "stop",
                "content": [{"type": "text", "text": "confirmed"}]}


def test_api_native_runtime_binds_route_and_returns_actual_tool_result(tmp_path, monkeypatch):
    from roagent import api_chat_model
    monkeypatch.setattr(api_chat_model, "ApiChatModel", Model)
    Model.created.clear()
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "note.txt").write_text("confirmed")
    store = ChatRuntime(tmp_path / "chat.sqlite3", credentials(tmp_path))
    try:
        conv = store.create_conversation(
            provider="api_agent", worktree=str(workspace), create_request_id="create-api-001",
        )
        assert conv["model_id"] == "test-model" and conv["model_provider"] == "api"
        assert conv["api_base_url"] == "https://model.example/v1"
        params = {"request_id": "send-api-001", "text": "read note", "allow_delegation": False}
        turn = store.send(conv["id"], **params)
        again = store.send(conv["id"], **params)
        assert turn["id"] == again["id"]
        with pytest.raises(ChatError):
            store.send(conv["id"], **{**params, "allow_delegation": True})
        until = time.monotonic() + 3
        while time.monotonic() < until:
            snapshot = store.get(conv["id"])
            if snapshot["turns"][0]["status"] in ("completed", "failed", "unknown"):
                break
            time.sleep(.01)
        assert snapshot["turns"][0]["status"] == "completed", snapshot
        assert snapshot["turns"][0]["reply"] == "confirmed"
        assert Model.created[0].kwargs["api_key"] == "never-store-this"
        assert "never-store-this" not in str(store.events(conv["id"], 0))
        assert any(e["kind"] == "tool.completed" for e in snapshot["activity"])
    finally:
        store.close()


def test_api_conversation_refuses_implicit_route_change(tmp_path):
    cred = credentials(tmp_path)
    store = ChatRuntime(tmp_path / "chat.sqlite3", cred)
    try:
        conv = store.create_conversation(
            provider="api_agent", worktree=str(tmp_path), create_request_id="create-route-1",
        )
        cred.get_settings = lambda: {
            "model": "test-model", "base_url": "https://other.example/v1",
            "api_protocol": "chat_completions", "api_key_configured": True,
        }
        with pytest.raises(ChatError):
            store.create_conversation(
                provider="api_agent", worktree=str(tmp_path), create_request_id="create-route-1",
            )
        with pytest.raises(ChatError):
            store.send(conv["id"], request_id="route-change-1", text="do not redirect")
        assert store.get(conv["id"])["turns"] == []
    finally:
        store.close()
