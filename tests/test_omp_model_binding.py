"""Per-conversation OMP model identity and legacy Chat SQLite upgrade tests."""
from __future__ import annotations

import sqlite3
import time

import pytest

from roagent.chat_credentials import ChatCredentials
from roagent.chat_store import ChatError, ChatRuntime


class ModelProbeProvider:
    def __init__(self, observed):
        self.observed = observed

    def generate(self, *, model, text, on_delta, on_thread, **_):
        self.observed.append((model, text))
        on_delta("ok")
        return "ok"


def _await_completion(runtime, conv_id):
    for _ in range(100):
        turn = runtime.get(conv_id)["turns"][-1]
        if turn["status"] in {"completed", "failed", "unknown"}:
            return turn
        time.sleep(.02)
    raise AssertionError("Turn never completed")


def test_omp_model_identity_survives_restart_and_is_passed_to_provider(tmp_path):
    seen = []
    path = tmp_path / "chat.db"
    credentials = ChatCredentials(tmp_path / "secrets")
    manager = ChatRuntime(
        path, credentials, provider_factory=lambda _: ModelProbeProvider(seen),
    )
    conv = manager.create_conversation(
        provider="omp_cli", worktree=str(tmp_path),
        model_provider="openai-codex", model_id="gpt-5.6-terra",
    )
    assert conv["model_provider"] == "openai-codex"
    assert conv["model_id"] == "gpt-5.6-terra"
    manager.send(conv["id"], request_id="model-bound-1", text="Hello")
    assert _await_completion(manager, conv["id"])["status"] == "completed"
    assert seen == [("openai-codex/gpt-5.6-terra", "Hello")]
    reopened = ChatRuntime(path, credentials)
    assert reopened.get(conv["id"])["conversation"]["model_id"] == "gpt-5.6-terra"
    assert reopened.conversations()[0]["model_provider"] == "openai-codex"
    manager.close()
    reopened.close()


def test_existing_chat_sqlite_is_upgraded_without_discarding_conversations(tmp_path):
    path = tmp_path / "pre-omp.db"
    with sqlite3.connect(path) as db:
        db.execute("""CREATE TABLE chat_conversations (
            id TEXT PRIMARY KEY, provider TEXT NOT NULL, worktree TEXT NOT NULL,
            title TEXT NOT NULL, provider_thread TEXT,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL
        )""")
        db.execute("""INSERT INTO chat_conversations
            (id, provider, worktree, title, provider_thread, created_at, updated_at)
            VALUES ('legacy', 'openai_api', 'C:/repo', 'prior title', NULL, 'before', 'before')
        """)
    manager = ChatRuntime(path, ChatCredentials(tmp_path / "secrets"))
    legacy = manager.get("legacy")["conversation"]
    assert legacy["title"] == "prior title"
    assert legacy["model_provider"] is None
    assert legacy["model_id"] is None
    manager.close()


def test_omp_model_pair_required_and_api_route_cannot_claim_omp_model(tmp_path):
    manager = ChatRuntime(
        tmp_path / "chat.db", ChatCredentials(tmp_path / "secrets"),
    )
    with pytest.raises(ChatError):
        manager.create_conversation(
            provider="omp_cli", worktree=str(tmp_path),
            model_provider="openai-codex",
        )
    with pytest.raises(ChatError):
        manager.create_conversation(
            provider="openai_api", worktree=str(tmp_path),
            model_provider="openai-codex", model_id="gpt-5.6-terra",
        )
    with pytest.raises(ChatError):
        manager.create_conversation(
            provider="omp_cli", worktree=str(tmp_path),
            model_provider="openai-codex", model_id="bad\nmodel",
        )
    manager.close()
