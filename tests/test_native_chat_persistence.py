from __future__ import annotations

import time

import pytest

from roagent.chat_credentials import ChatCredentials
from roagent.chat_store import ChatError, ChatRuntime


def test_native_conversation_scope_idempotency_stream_cursor_and_tool_receipt(tmp_path):
    from test_native_chat_loop import ToolThenAnswer
    runtime = ChatRuntime(tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "private"),
                          native_model_factory=ToolThenAnswer)
    (tmp_path / "sample.txt").write_text("1234")
    # Keep the scanned workspace separate from the receipt database.
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "a.txt").write_text("1234")
    try:
        conv = runtime.create_conversation(provider="native_agent", worktree=str(workspace),
                                           model_provider="test", model_id="model")
        first = runtime.send(conv["id"], request_id="native-tool-test-0001", text="检查目录")
        again = runtime.send(conv["id"], request_id="native-tool-test-0001", text="检查目录")
        assert first["id"] == again["id"]
        end = time.monotonic() + 3
        while time.monotonic() < end:
            snapshot = runtime.get(conv["id"])
            if snapshot["turns"][0]["status"] in {"completed", "failed", "unknown"}:
                break
            time.sleep(.01)
        assert snapshot["turns"][0]["status"] == "completed", snapshot
        assert snapshot["event_cursor"] > 0
        assert any(e["kind"] == "tool.completed" for e in snapshot["activity"])
        assert runtime.events(conv["id"], snapshot["event_cursor"]) == []
        all_events = runtime.events(conv["id"], 0)
        completed = next(e for e in all_events if e["kind"] == "tool.completed")
        assert completed["data"]["result"]["logical_bytes"] == 4
        assert all_events[-1]["kind"] == "completed"
        with pytest.raises(ChatError):
            runtime.send(conv["id"], request_id="native-tool-test-0001", text="检查目录",
                         execution_scope="local_storage")
    finally:
        runtime.close()
    reopened = ChatRuntime(tmp_path / "chat.sqlite3", ChatCredentials(tmp_path / "private"))
    try:
        after = reopened.get(conv["id"])
        assert after["turns"][0]["reply"] == snapshot["turns"][0]["reply"]
        assert after["event_cursor"] == snapshot["event_cursor"]
    finally:
        reopened.close()
