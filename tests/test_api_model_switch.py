"""Per-turn API model binding, never mutate old conversation or resend a turn."""
from __future__ import annotations

import time

import pytest

from roagent.chat_credentials import ChatCredentials
from roagent.chat_store import ChatError, ChatRuntime


class FakeNativeModel:
    calls: list[tuple[str, int]] = []

    def __init__(self, settings, api_key, cancel):
        assert api_key == "fake"
        self.settings = settings

    def close(self):
        pass

    def generate(self, *, model, on_delta, **_):
        self.calls.append((model, id(self)))
        on_delta(model)
        return {"role": "assistant", "stopReason": "stop",
                "content": [{"type": "text", "text": model}]}


def wait_turn(runtime, conversation, count=1):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        turns = runtime.get(conversation["id"])["turns"]
        if len(turns) == count and turns[-1]["status"] in ("completed", "failed", "unknown"):
            return turns[-1]
        time.sleep(.01)
    raise AssertionError("Missing terminal receipt")


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    from roagent import api_chat_model
    FakeNativeModel.calls.clear()
    creds = ChatCredentials(tmp_path / "settings")
    creds.update(
        base_url="https://api.openai.com/v1",
        model="gpt-5.5", api_protocol="responses", api_key="test-key-12345",
    )
    monkeypatch.setattr(creds, "api_snapshot", lambda: (creds.get_settings(), "fake"))
    monkeypatch.setattr(api_chat_model, "ApiChatModel", FakeNativeModel)
    instance = ChatRuntime(tmp_path / "chat.sqlite3", creds)
    yield instance, creds, tmp_path
    instance.close()


def test_switch_next_turn_without_recreating_conversation(runtime):
    chat, creds, tmp_path = runtime
    conv = chat.create_conversation(provider="api_agent", worktree=str(tmp_path))
    first = chat.send(conv["id"], text="first", request_id="turn-00001",
                      model_id="gpt-5.5")
    assert wait_turn(chat, conv)["status"] == "completed"
    second = chat.send(conv["id"], text="next", request_id="turn-00002",
                       model_id="gpt-5.6-terra")
    assert wait_turn(chat, conv, 2)["status"] == "completed"
    turns = chat.get(conv["id"])["turns"]
    assert [t["model_id"] for t in turns] == ["gpt-5.5", "gpt-5.6-terra"]
    assert [t["reply"] for t in turns] == ["api/gpt-5.5", "api/gpt-5.6-terra"]
    assert first["conversation_id"] == second["conversation_id"]
    assert len(FakeNativeModel.calls) == 2
    # The API default can change; prior conversation keeps its own route.
    creds.update(model="gpt-5.6-luna")
    chat.send(conv["id"], text="third", request_id="turn-00003",
              model_id="gpt-5.6-luna")
    assert wait_turn(chat, conv, 3)["status"] == "completed"
    assert chat.get(conv["id"])["conversation"]["model_id"] == "gpt-5.5"


def test_one_id_cannot_be_rebound_to_another_model(runtime):
    chat, _, tmp_path = runtime
    conv = chat.create_conversation(provider="api_agent", worktree=str(tmp_path))
    original = chat.send(conv["id"], text="hello", request_id="same-unique-001",
                         model_id="gpt-5.5")
    again = chat.send(conv["id"], text="hello", request_id="same-unique-001",
                      model_id="gpt-5.5")
    assert original["id"] == again["id"]
    with pytest.raises(ChatError, match="模型|重复"):
        chat.send(conv["id"], text="hello", request_id="same-unique-001",
                  model_id="gpt-5.6-terra")
    assert len(chat.get(conv["id"])["turns"]) == 1


@pytest.mark.parametrize("bad", [
    "", "../private", "key\nsecret", "gpt-5.5?auth", "a"*160,
])
def test_invalid_api_model_identifiers_fail_before_dispatch(runtime, bad):
    chat, _, tmp_path = runtime
    conv = chat.create_conversation(provider="api_agent", worktree=str(tmp_path))
    with pytest.raises(ChatError):
        chat.send(conv["id"], text="test", request_id="no-send-001", model_id=bad)
    assert chat.get(conv["id"])["turns"] == []


def test_non_api_provider_never_inherits_model_switch_authority(runtime):
    chat, _, tmp_path = runtime
    conv = chat.create_conversation(provider="codex", worktree=str(tmp_path),
                                    model_provider="codex", model_id="gpt-5.6-luna")
    with pytest.raises(ChatError):
        chat.send(conv["id"], text="test", request_id="no-switch-001",
                  model_id="gpt-5.5")
    assert not chat.get(conv["id"])["turns"]


def test_http_send_binds_explicit_next_turn_model_without_provider_fallback(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from roagent import local_terminal
    from roagent.api import create_app

    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-test-only-do-not-send")
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda _: str(tmp_path))
    with TestClient(
        create_app(tmp_path / "runtime.sqlite3"),
        client=("127.0.0.1", 8025),
    ) as client:
        ticket = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": ticket}
        conversation = client.post("/studio/chat/conversations", headers=headers, json={
            "provider": "api_agent", "worktree": str(tmp_path),
            "request_id": "model-create-001",
        })
        assert conversation.status_code == 200
        conv = conversation.json()
        calls = []

        def accept_send(identity, **kwargs):
            calls.append((identity, kwargs))
            return {
                "id": "turn_http_test", "conversation_id": identity,
                "request_id": kwargs["request_id"], "text": kwargs["text"],
                "reply": "", "status": "queued", "error_code": None,
                "model_id": kwargs["model_id"],
                "created_at": "2026-10-17T00:00:00Z",
                "updated_at": "2026-10-17T00:00:00Z",
            }

        monkeypatch.setattr(client.app.state.chat_runtime, "send", accept_send)
        path = "/studio/chat/conversations/" + conv["id"] + "/turns"
        request = {
            "request_id": "model-turn-001", "text": "Inspect current disk",
            "model_id": "gpt-5.6-terra", "execution_scope": "local_storage",
        }
        result = client.post(path, headers=headers, json=request)
        assert result.status_code == 200
        assert result.json()["model_id"] == "gpt-5.6-terra"
        assert len(calls) == 1 and calls[0][0] == conv["id"]
        assert calls[0][1]["model_id"] == "gpt-5.6-terra"
        # Unauthorized callers must never alter model or send a request.
        assert client.post(path, json=request).status_code == 403
        assert len(calls) == 1


def test_changed_api_host_or_protocol_still_fences_old_conversation(runtime):
    chat, creds, tmp_path = runtime
    conv = chat.create_conversation(provider="api_agent", worktree=str(tmp_path))
    creds.update(base_url="https://other.example/v1")
    with pytest.raises(ChatError):
        chat.send(conv["id"], text="hello", request_id="route-guard-001",
                  model_id="gpt-5.5")
    assert chat.get(conv["id"])["turns"] == []
