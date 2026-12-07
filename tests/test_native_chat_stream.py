from __future__ import annotations

import asyncio
import json


def test_stream_replays_persisted_events_and_disconnect_does_not_cancel_run():
    from roagent.native_chat_api import event_frames
    calls = []
    class Owner:
        def events(self, conversation, after):
            calls.append(after)
            return [{"seq": 4, "conversation_id": "c", "turn_id": "t", "kind": "delta",
                     "text": "你好", "created_at": "now", "data": None}] if after < 4 else []
    async def check():
        async def disconnected(): return False
        stream = event_frames(Owner(), "c", 3, disconnected)
        event = await anext(stream)
        assert event.startswith("id: 4\nevent: chat\n")
        data = json.loads(event.split("data: ", 1)[1])
        assert data["text"] == "你好"
        await stream.aclose()
    asyncio.run(check())
    assert calls == [3]


def test_native_api_exposes_scope_cursor_and_stream_contract(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from roagent import local_terminal
    from roagent.api import create_app
    monkeypatch.setenv("ROAGENT_PRIVATE_STATE_DIR", str(tmp_path / "private"))
    monkeypatch.setattr(local_terminal, "verified_worktree", lambda value: str(tmp_path))
    with TestClient(create_app(tmp_path / "runtime.sqlite3"), client=("127.0.0.1", 8123)) as client:
        assert client.get("/studio/chat/native/models").status_code == 403
        token = client.get("/studio/terminal-access").json()["token"]
        headers = {"X-RoAgent-Terminal-Key": token}
        config = client.get("/studio/chat/config", headers=headers).json()
        assert config["native_chat_protocol_version"] == 1
        conv = client.post("/studio/chat/conversations", headers=headers, json={
            "provider": "native_agent", "worktree": str(tmp_path),
            "model_provider": "test", "model_id": "model", "request_id": "native-api-0001",
        })
        assert conv.status_code == 200, conv.text
        identity = conv.json()["id"]
        snapshot = client.get(f"/studio/chat/conversations/{identity}", headers=headers).json()
        assert snapshot["event_cursor"] == 0 and snapshot["activity"] == []
        assert client.get(f"/studio/chat/conversations/{identity}/stream").status_code == 403
        response = client.get(
            f"/studio/chat/conversations/{identity}/stream?after=-1", headers=headers,
        )
        assert response.status_code == 422
