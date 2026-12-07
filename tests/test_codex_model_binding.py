"""Codex model binding persists through RoAgent SQLite recovery."""
import time

import pytest

from roagent.chat_credentials import ChatCredentials
from roagent.chat_store import ChatError, ChatRuntime


class CodexRecorder:
    models = []
    def generate(self, *, model, text, on_delta, **kwargs):
        self.models.append(model)
        on_delta("confirmed")
        return "confirmed"


def done(runtime, identity):
    for _ in range(120):
        row = runtime.get(identity)["turns"][-1]
        if row["status"] in {"completed", "failed", "unknown"}:
            return row
        time.sleep(.015)
    raise AssertionError("Codex Chat Turn did not settle")


def test_pinned_codex_model_and_history_survive_process_restart(tmp_path):
    provider = CodexRecorder()
    path = tmp_path / "chat.db"
    vault = ChatCredentials(tmp_path / "settings")
    runtime = ChatRuntime(path, vault, provider_factory=lambda _: provider)
    conv = runtime.create_conversation(
        provider="codex", worktree=str(tmp_path),
        model_provider="codex", model_id="gpt-5.6-luna",
    )
    runtime.send(conv["id"], request_id="codex-model-01", text="hello")
    assert done(runtime, conv["id"])["reply"] == "confirmed"
    assert provider.models == ["codex/gpt-5.6-luna"]
    runtime.close()
    recovered = ChatRuntime(path, vault, provider_factory=lambda _: provider)
    history = recovered.get(conv["id"])
    assert history["conversation"]["model_provider"] == "codex"
    assert history["conversation"]["model_id"] == "gpt-5.6-luna"
    assert history["turns"][0]["status"] == "completed"
    recovered.close()


def test_codex_cannot_bind_other_provider_model(tmp_path):
    runtime = ChatRuntime(tmp_path / "chat.db", ChatCredentials(tmp_path / "settings"))
    with pytest.raises(ChatError):
        runtime.create_conversation(
            provider="codex", worktree=str(tmp_path),
            model_provider="openai", model_id="gpt-5.6-luna",
        )
    with pytest.raises(ChatError):
        runtime.create_conversation(
            provider="codex", worktree=str(tmp_path),
            model_provider="codex", model_id="bad\ninjection",
        )
    runtime.close()
