from __future__ import annotations

import os
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from roagent.api import create_app
from roagent.chat_credentials import ChatCredentials, CredentialError
from roagent.chat_store import ChatError, ChatRuntime


class FakeProvider:
    def generate(self, *, worktree, model, text, history, thread_id,
                 on_delta, on_thread):
        del worktree, model, thread_id
        on_thread("thread:test:" + str(len(history)))
        on_delta("真")
        time.sleep(.02)
        on_delta("实回复")
        return "真实回复"


def wait_turn(runtime: ChatRuntime, identifier: str, timeout=3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        last = runtime.get(identifier)["turns"][-1]
        if last["status"] in ("completed", "failed", "unknown"):
            return last
        time.sleep(.03)
    raise AssertionError("Test turn never reached terminal status")


def test_private_api_key_dpapi_roundtrip_and_no_raw_secret(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    vault = ChatCredentials(tmp_path / "user-config")
    state = vault.update(model="gpt-5.6")
    assert state["api_key_configured"] is False
    if os.name == "nt":
        test_key = "sk-demo-fake-key-for-secret-roundtrip-ONLY"
        view = vault.update(api_key=test_key)
        assert view["api_key_configured"] is True
        assert view["api_key_source"] == "windows_dpapi"
        assert test_key.encode("utf8") not in vault.key_file.read_bytes()
        assert vault.api_key() == test_key
        monkeypatch.setenv("OPENAI_API_KEY", "sk-ambient-do-not-use")
        assert vault.get_settings()["api_key_source"] == "windows_dpapi"
        assert vault.api_key() == test_key
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        assert test_key not in str(view)
        vault.update(clear_key=True)
        assert vault.api_key() is None
    else:
        with pytest.raises(CredentialError):
            vault.update(api_key="dummy-secret-do-not-save")
    with pytest.raises(CredentialError):
        vault.update(model="model with unsafe chars \n")


def test_chat_durable_idempotent_streaming_and_history(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    credentials = ChatCredentials(tmp_path / "secrets")
    db = tmp_path / "chat.sqlite3"
    instance = ChatRuntime(db, credentials, provider_factory=lambda name: FakeProvider())
    a = instance.create_conversation(provider="codex", worktree=str(tmp_path))
    first = instance.send(a["id"], request_id="request_00001", text="你好")
    assert first["status"] == "queued"
    duplicate = instance.send(a["id"], request_id="request_00001", text="你好")
    assert first["id"] == duplicate["id"]
    with pytest.raises(ChatError):
        instance.send(a["id"], request_id="request_00001", text="changed text")
    last = wait_turn(instance, a["id"])
    assert last["status"] == "completed"
    assert last["reply"] == "真实回复"
    events = instance.events(a["id"], 0)
    assert any(event["kind"] == "delta" for event in events)
    assert [e["seq"] for e in events] == sorted(e["seq"] for e in events)
    assert instance.events(a["id"], events[-1]["seq"]) == []
    second = instance.send(a["id"], request_id="request_00002", text="第二轮")
    assert second["id"] != first["id"]
    assert wait_turn(instance, a["id"])["status"] == "completed"
    new_instance = ChatRuntime(db, credentials, provider_factory=lambda name: FakeProvider())
    assert len(new_instance.get(a["id"])["turns"]) == 2
    assert new_instance.get(a["id"])["turns"][0]["reply"] == "真实回复"
    instance.close()
    new_instance.close()


def test_crash_marks_uncertain_turn_unknown_without_resend(tmp_path):
    credentials = ChatCredentials(tmp_path / "secrets")
    db = tmp_path / "chat.sqlite3"
    runtime = ChatRuntime(db, credentials, provider_factory=lambda name: FakeProvider())
    conv = runtime.create_conversation(provider="codex", worktree=str(tmp_path))
    with sqlite3.connect(db) as conn:
        conn.execute(
            """INSERT INTO chat_turns
            (id,conversation_id,request_id,text,reply,status,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?)""",
            ("turn:orphan", conv["id"], "request:orphan", "question", "",
             "running", "now", "now"),
        )
    recovered = ChatRuntime(db, credentials, provider_factory=lambda name: FakeProvider())
    assert recovered.get(conv["id"])["turns"][0]["status"] == "unknown"
    assert any(e["kind"] == "unknown" for e in recovered.events(conv["id"], 0))


def test_api_history_has_fixed_budget_for_predictable_spend(tmp_path):
    from roagent.chat_store import MAX_HISTORY_CHARS

    credentials = ChatCredentials(tmp_path / "secrets")
    db = tmp_path / "history.sqlite3"
    runtime = ChatRuntime(db, credentials, provider_factory=lambda _: FakeProvider())
    conv = runtime.create_conversation(provider="openai_api", worktree=str(tmp_path))
    with sqlite3.connect(db) as conn:
        for idx in range(9):
            conn.execute(
                """INSERT INTO chat_turns
                   (id,conversation_id,request_id,text,reply,status,created_at,updated_at)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (
                    f"history-{idx}", conv["id"], f"req-{idx}", "u" * 6000,
                    "a" * 40000, "completed", str(idx), str(idx),
                ),
            )
    with runtime._db() as handle:
        history = runtime._history(handle, conv["id"], "new-turn")
    assert 0 < len(history) <= 24
    assert sum(len(item["content"]) for item in history) <= MAX_HISTORY_CHARS
    assert len(history[0]["content"]) <= 4000
    assert len(history[1]["content"]) <= 8000


def test_two_conversations_have_independent_turn_ids(tmp_path):
    runtime = ChatRuntime(
        tmp_path / "chat.sqlite3",
        ChatCredentials(tmp_path / "secrets"),
        provider_factory=lambda name: FakeProvider(),
    )
    one = runtime.create_conversation(provider="codex", worktree=str(tmp_path))
    two = runtime.create_conversation(provider="openai_api", worktree=str(tmp_path))
    runtime.send(one["id"], request_id="request-same-key", text="one")
    runtime.send(two["id"], request_id="request-same-key", text="two")
    assert wait_turn(runtime, one["id"])["reply"] == "真实回复"
    assert wait_turn(runtime, two["id"])["reply"] == "真实回复"


def test_api_auth_config_no_key_in_json_and_real_chat_events(tmp_path, monkeypatch):
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "credentials"))
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    from roagent import api, local_terminal
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda path: str(tmp_path))
    monkeypatch.setattr(api, "codex_installed", lambda: True)
    app = create_app(tmp_path / "runtime.sqlite3",
                     chat_provider_factory=lambda name: FakeProvider())
    with TestClient(app, client=("127.0.0.1", 8134)) as client:
        before = client.get("/events").json()
        assert client.get("/studio/chat/config").status_code == 403
        token = client.get("/studio/terminal-access").json()["token"]
        header = {"X-RoAgent-Terminal-Key": token}
        config = client.get("/studio/chat/config", headers=header).json()
        assert config["codex_installed"] is True
        assert "api_key" not in config
        patch = client.patch("/studio/chat/config", headers=header,
                             json={"model": "gpt-5.6"})
        assert patch.status_code == 200
        assert "api_key" not in patch.json()
        assert client.patch(
            "/studio/chat/config",
            headers={**header, "Origin": "http://evil.example"},
            json={"model": "gpt-5.6"},
        ).status_code == 403
        created = client.post(
            "/studio/chat/conversations",
            headers=header, json={"provider": "codex", "worktree": str(tmp_path)},
        )
        assert created.status_code == 200
        identifier = created.json()["id"]
        turned = client.post(
            f"/studio/chat/conversations/{identifier}/turns",
            headers=header, json={"request_id": "request-test-123", "text": "hello"},
        )
        assert turned.status_code == 200
        duplicate = client.post(
            f"/studio/chat/conversations/{identifier}/turns",
            headers=header, json={"request_id": "request-test-123", "text": "hello"},
        )
        assert duplicate.json()["id"] == turned.json()["id"]
        for _ in range(50):
            last = client.get(
                f"/studio/chat/conversations/{identifier}", headers=header,
            ).json()["turns"][-1]
            if last["status"] == "completed":
                break
            time.sleep(.05)
        assert last["status"] == "completed"
        assert last["reply"] == "真实回复"
        events = client.get(
            f"/studio/chat/conversations/{identifier}/events?after=0",
            headers=header,
        ).json()
        assert any(e["kind"] == "delta" for e in events)
        assert client.get("/events").json() == before
